#!/usr/bin/env python3
"""x-migrate - move X (Twitter) follows and bookmarks between accounts.

Drives the user's already-logged-in Chrome over the Chrome DevTools Protocol.
No second browser, no re-login: both accounts keep their real session.

    xm.py profiles                       list Chrome profiles + signed-in account
    xm.py export following  --out F.json [--account @handle]
    xm.py export bookmarks  --out F.csv  [--account @handle]
    xm.py import follow     --file F.json [--account @handle] [--delay 60] [--limit N]
    xm.py import bookmark   --file F.csv  [--account @handle] [--limit N]
    xm.py report --following F.json --bookmarks F.csv [--out report.md]
    xm.py verify --following F.json --bookmarks F.csv [--sample 12]

Both import commands are resumable: progress is written after every action to
~/.x-migrate/progress/, and re-running the same command continues.
"""
import argparse
import csv
import io
import json
import os
import random
import re
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cdp

HERE = os.path.dirname(os.path.abspath(__file__))
BRIDGE_SCRIPT = os.path.join(HERE, "cdp-bridge.mjs")
STATE_DIR = os.path.join(os.path.expanduser("~"), ".x-migrate")
PROGRESS_DIR = os.path.join(STATE_DIR, "progress")


# --------------------------------------------------------------------------
# infrastructure
# --------------------------------------------------------------------------

class RateLimited(Exception):
    def __init__(self, snippet=""):
        super().__init__("rate limited" + (f": {snippet}" if snippet else ""))
        self.snippet = snippet


def ensure_bridge(wait=240):
    """Start the CDP bridge if needed, and wait until Chrome approved it.

    Chrome pops an approval dialog for every new debugging connection. The
    bridge keeps one connection alive, so this wait happens once per session.
    """
    if not cdp.bridge_alive():
        print("[xm] starting CDP bridge...", flush=True)
        subprocess.Popen(["node", BRIDGE_SCRIPT], stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL,
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        for _ in range(30):
            time.sleep(1)
            if cdp.bridge_alive():
                break
        else:
            raise SystemExit("[xm] could not start the CDP bridge. Run: node " + BRIDGE_SCRIPT)
    deadline = time.time() + wait
    announced = False
    while time.time() < deadline:
        if cdp.bridge_connected():
            return
        if not announced:
            print("[xm] waiting for Chrome to allow the debugging connection - "
                  "click 'Allow' in the Chrome prompt if one is showing.", flush=True)
            announced = True
        time.sleep(3)
    raise SystemExit("[xm] no connection to Chrome after %ds. Open "
                     "chrome://inspect/#remote-debugging in Chrome, tick 'Allow remote "
                     "debugging for this browser instance', then retry." % wait)


def contexts():
    """Map browserContextId -> page targets."""
    out = {}
    for t in cdp.targets():
        out.setdefault(t["browserContextId"], []).append(t)
    return out


ACCOUNT_PROBE = """(() => {
  const b = document.querySelector('[data-testid="SideNav_AccountSwitcher_Button"]');
  const link = document.querySelector('[data-testid="AppTabBar_Profile"]');
  return {name: b ? (b.innerText||'').replace(/\\s+/g,' ').trim() : null,
          href: link ? link.getAttribute('href') : null,
          url: location.href, title: document.title};
})()"""


def account_of(target_id):
    """Read the signed-in X account from an open x.com tab.

    The session is reused, not re-created: probing must not detach a tab that
    another job is currently driving.
    """
    try:
        cdp.attach(target_id, fresh=False)
        info = cdp.evaluate(target_id, ACCOUNT_PROBE, timeout=20)
    except Exception:
        return None
    if not info:
        return None
    name = info.get("name") or ""
    handle = None
    if "@" in name:
        handle = name.split("@")[-1].strip()
    if handle and info.get("href"):
        handle = info["href"].lstrip("/")
    return {"handle": handle, "display": name, "url": info.get("url")}


def list_profiles():
    result = []
    for ctx, tabs in contexts().items():
        entry = {"context": ctx, "account": None, "x_tabs": 0, "default": False}
        for t in tabs:
            if "x.com" in t["url"] or "twitter.com" in t["url"]:
                entry["x_tabs"] += 1
                if entry["account"] is None:
                    entry["account"] = account_of(t["targetId"])
        result.append(entry)
    return result


def resolve_context(account=None, context=None, need_x_tab=True):
    """Find the Chrome profile (browserContextId) to work in.

    `account` is an @handle; `context` is a raw browserContextId.
    Without either, the profile with an x.com tab and a signed-in account wins.
    """
    profiles = list_profiles()
    if context:
        if not any(p["context"] == context for p in profiles):
            raise SystemExit(f"[xm] no such browser context: {context}")
        return context
    if account:
        handle = account.lstrip("@").lower()
        for p in profiles:
            acct = p["account"]
            if acct and acct.get("handle") and acct["handle"].lower() == handle:
                return p["context"]
        raise SystemExit(f"[xm] no Chrome profile is signed in as @{handle}. "
                         "Run `xm.py profiles` to see what is available.")
    for p in profiles:
        if p["account"] and p["account"].get("handle"):
            return p["context"]
    raise SystemExit("[xm] could not find a signed-in X profile. "
                     "Open x.com in Chrome first, then run `xm.py profiles`.")


def work_tab(context_id, url="about:blank"):
    """A tab to work in inside the given profile.

    Chrome only allows Target.createTarget in the profile it treats as default;
    for the others we reuse an existing tab (and restore it afterwards).

    A created tab is verified to have landed in the requested profile: Chrome
    sometimes puts it in the default profile instead, and running the import
    in the wrong account is worse than not running it at all.

    Returns (targetId, created, original_url). `created` tabs are ours and get
    closed afterwards; a borrowed tab keeps the user's page and is restored to
    `original_url` when the job ends.
    """
    try:
        tab = cdp.new_tab(context_id, url)
        for t in cdp.targets():
            if t["targetId"] == tab:
                if t.get("browserContextId") == context_id:
                    return tab, True, None
                # Wrong profile - drop it and fall back to reusing a tab.
                try:
                    cdp.close_tab(tab)
                except Exception:
                    pass
                break
    except Exception:
        pass
    tabs = contexts().get(context_id, [])
    for t in tabs:
        if "x.com" in t["url"] or "twitter.com" in t["url"]:
            return t["targetId"], False, t["url"]
    # No tab of this profile to reuse, and Chrome would not create one here.
    # Never fall back to the default profile: that is a different account.
    raise SystemExit("[xm] cannot get a tab into that Chrome profile. Open an "
                     "x.com tab in it and try again.")


def finish_tab(tab, created, original_url):
    """Leave the browser as we found it: close our tab, restore the user's."""
    try:
        if created:
            cdp.close_tab(tab)
        elif original_url:
            cdp.navigate(tab, original_url)
    except Exception:
        pass


def prepare_tab(ctx, url="about:blank"):
    """A tab to drive: attached, in front (so its renderer is not frozen)."""
    tab, created, original = work_tab(ctx)
    cdp.attach(tab)
    cdp.wake(tab)
    return tab, created, original


def save_json(path, data):
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    with io.open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
    print(f"[xm] wrote {path}")


def save_csv(path, rows, fields):
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    with io.open(path, "w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        for r in rows:
            writer.writerow(r)
    print(f"[xm] wrote {path}")


def progress_path(name):
    """Progress file name (inside ~/.x-migrate/progress) or an absolute path."""
    path = name if os.path.isabs(name) else os.path.join(PROGRESS_DIR, name)
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    return path


def load_progress(name):
    path = progress_path(name)
    if os.path.exists(path):
        with io.open(path, encoding="utf-8") as fh:
            return json.load(fh)
    return {}


def save_progress(name, data):
    path = progress_path(name)
    tmp = path + ".tmp"
    with io.open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def human_delay(base=None):
    """Delay between actions. `base` is the typical gap in seconds."""
    if base:
        return random.uniform(base * 0.8, base * 1.2)
    return random.uniform(4.5, 11.0) if random.random() < 0.85 else random.uniform(12.0, 20.0)


# --------------------------------------------------------------------------
# export: capture X's own GraphQL responses
# --------------------------------------------------------------------------

HOOK = r"""
(() => {
  // Scripts added with Page.addScriptToEvaluateOnNewDocument stay registered on
  // the tab for its whole life - a fresh CDP session does not remove them. So a
  // tab that an earlier, buggy export touched keeps running that old hook, and
  // it wins the `__xmHooked` guard before this one can install. Version the
  // hook and take over instead of bailing out; bump VER whenever the payload
  // handling changes.
  const VER = 3;
  if ((window.__xmHookVer || 0) >= VER) return;
  window.__xmHookVer = VER;
  window.__xmHooked = true;
  window.__xmUsers = {};    // username -> record, insertion order = capture order
  window.__xmTweets = {};   // tweet id -> record
  window.__xmUrls = [];     // GraphQL operation names seen
  window.__xmEntries = 0;

  function addUser(user, restId) {
    if (!user || !user.core || typeof user.core.screen_name !== 'string') return;
    const core = user.core;
    const sn = core.screen_name;
    if (window.__xmUsers[sn]) return;
    // The Following timeline returns snake_case `user_results` and keeps the
    // counts outside `core` - see references/setup.md for the captured shape.
    const rel = user.relationship_counts || {};
    const ver = user.verification || {};
    const priv = user.privacy || {};
    window.__xmUsers[sn] = {
      username: sn,
      name: core.name || '',
      id: user.rest_id || core.rest_id || restId || '',
      followers: core.followers_count || rel.followers || 0,
      verified: !!core.verified || !!user.is_blue_verified || !!ver.verified,
      protected: !!core.protected || !!priv.protected,
    };
  }

  function addTweet(tweet) {
    if (!tweet || !tweet.rest_id) return;
    const id = tweet.rest_id;
    if (window.__xmTweets[id]) return;
    const legacy = tweet.legacy || {};
    const core = tweet.core || {};
    const pickAuthor = (holder) => {
      if (!holder) return '';
      const r = holder.result || holder;
      const c = r.core || {};
      const l = r.legacy || {};
      return c.screen_name || l.screen_name || '';
    };
    let author = pickAuthor(core.user_results || core.userResults);
    if (!author) author = pickAuthor(tweet.user_results || tweet.user);
    window.__xmTweets[id] = {
      id: id,
      text: legacy.full_text || '',
      created_at: legacy.created_at || '',
      author: author,
    };
  }

  // Every timeline entry carries its payload under content.itemContent:
  //   userResults.result  -> a followed account
  //   tweet_results.result -> a tweet
  // Reading the timeline entries (instead of scraping the DOM, or grabbing
  // every node with a `core`) is what keeps the export free of accounts the
  // source merely follows *mentions* of.
  function harvestItem(item) {
    if (!item || typeof item !== 'object') return;
    // X's timeline payloads use snake_case; older shapes used camelCase.
    const ur = item.user_results || item.userResults;
    if (ur && ur.result) addUser(ur.result, ur.result.rest_id);
    const tr = item.tweet_results || item.tweetResults;
    if (tr && tr.result) addTweet(tr.result);
  }

  function harvestEntry(entry) {
    window.__xmEntries++;
    const content = entry && entry.content && entry.content.itemContent;
    if (content) harvestItem(content);
  }

  function walk(node, fn) {
    if (!node || typeof node !== 'object') return;
    if (Array.isArray(node)) { for (const x of node) walk(x, fn); return; }
    fn(node);
    for (const k of Object.keys(node)) walk(node[k], fn);
  }

  function handle(url, text) {
    let data;
    try { data = JSON.parse(text); } catch (e) { return; }
    // The GraphQL url ends with the operation name:
    //   /i/api/graphql/<queryId>/BookmarksTimeline
    const parts = (url.split('/graphql/')[1] || '').split('?')[0].split('/');
    const name = parts[parts.length - 1] || '';
    if (name && window.__xmUrls.indexOf(name) === -1) window.__xmUrls.push(name);

    // Primary path: the timeline instruction structure.
    walk(data, (node) => {
      if (Array.isArray(node.instructions)) {
        for (const ins of node.instructions) {
          for (const entry of ins.entries || []) harvestEntry(entry);
        }
      }
    });
    // Fallback: any itemContent anywhere in the response, in case X reshapes
    // the container. Keeps the same order-preserving traversal.
    if (!window.__xmEntries) {
      walk(data, (node) => { if (node.itemContent) harvestItem(node.itemContent); });
    }
  }

  const origFetch = window.fetch;
  window.fetch = async function (...args) {
    const res = await origFetch.apply(this, args);
    try {
      const u = typeof args[0] === 'string' ? args[0] : (args[0] && args[0].url) || '';
      if (u.indexOf('/graphql/') !== -1) {
        const clone = res.clone();
        clone.text().then((t) => handle(u, t)).catch(() => {});
      }
    } catch (e) { /* ignore */ }
    return res;
  };

  const origOpen = XMLHttpRequest.prototype.open;
  const origSend = XMLHttpRequest.prototype.send;
  XMLHttpRequest.prototype.open = function (method, url, ...rest) {
    this.__xmUrl = String(url);
    return origOpen.call(this, method, url, ...rest);
  };
  XMLHttpRequest.prototype.send = function (...args) {
    if (this.__xmUrl && this.__xmUrl.indexOf('/graphql/') !== -1) {
      this.addEventListener('load', function () {
        try { handle(this.__xmUrl, this.responseText); } catch (e) { /* ignore */ }
      });
    }
    return origSend.apply(this, args);
  };
})();
"""

SCROLL = """
(() => {
  const col = document.querySelector('[data-testid="primaryColumn"]');
  if (col) col.scrollIntoView(false);
  window.scrollBy(0, 3000);
  return {y: window.scrollY, h: document.body.scrollHeight};
})()
"""

DUMP = """(() => ({
  users: Object.values(window.__xmUsers || {}),
  tweets: Object.values(window.__xmTweets || {}),
  endpoints: window.__xmUrls || [],
  entries: window.__xmEntries || 0,
  path: location.pathname,
}))()"""


def scroll_and_collect(tab, rounds=40, idle_rounds=10, wait=2.6):
    """Scroll the page until the captured set stops growing."""
    last = -1
    idle = 0
    for i in range(rounds):
        try:
            cdp.evaluate(tab, SCROLL, timeout=20)
        except Exception:
            pass
        time.sleep(wait)
        try:
            count = cdp.evaluate(tab, "Object.keys(window.__xmUsers||{}).length + Object.keys(window.__xmTweets||{}).length")
        except Exception:
            continue
        print(f"[xm]   scroll {i + 1}: {count} records", flush=True)
        if count == last:
            idle += 1
            if idle >= idle_rounds:
                break
        else:
            idle = 0
        last = count


def cmd_profiles(args):
    ensure_bridge()
    for p in list_profiles():
        acct = p["account"]
        who = f"@{acct['handle']} ({acct['display']})" if acct and acct.get("handle") else "not signed in"
        print(f"{p['context']}  x-tabs={p['x_tabs']}  {who}")
        for t in contexts().get(p["context"], []):
            if "x.com" in t["url"] or "twitter.com" in t["url"]:
                print(f"      {t['targetId'][:8]}  {t['url'][:70]}")


def cmd_export_following(args):
    ensure_bridge()
    ctx = resolve_context(args.account, args.context)
    handle = args.handle or _handle_of(ctx)
    if not handle:
        raise SystemExit("[xm] could not determine the source handle; pass --handle")
    url = f"https://x.com/{handle}/following"

    tab, created, original = prepare_tab(ctx)
    cdp.enable_page(tab)
    cdp.add_init_script(tab, HOOK)
    print(f"[xm] opening {url}", flush=True)
    cdp.navigate(tab, url)
    time.sleep(8)

    hooked = cdp.evaluate(tab, "!!window.__xmHooked")
    if not hooked:
        finish_tab(tab, created, original)
        raise SystemExit("[xm] the capture hook did not install; aborting")
    scroll_and_collect(tab)

    data = cdp.evaluate(tab, DUMP)
    users = [u for u in data["users"] if u.get("username") and u["username"].lower() != handle.lower()]
    # Insertion order is capture order, which is the order X serves the
    # timeline: newest follow first. Do not re-sort - the order is the data.
    for i, u in enumerate(users, 1):
        u["order"] = i
    payload = {
        "format": "x-migrate-following",
        "version": 1,
        "source": handle,
        "exportedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "count": len(users),
        "users": users,
        "endpoints": data.get("endpoints", []),
        "entries": data.get("entries", 0),
    }
    save_json(args.out, payload)
    print(f"[xm] {len(users)} accounts captured (endpoints: {data.get('endpoints')})")
    if not users:
        print("[xm] WARNING: nothing captured. The GraphQL shape may have changed - "
              "check the endpoints listed above before trusting this file.")
    finish_tab(tab, created, original)


def cmd_export_bookmarks(args):
    ensure_bridge()
    ctx = resolve_context(args.account, args.context)
    handle = args.handle or _handle_of(ctx)
    url = "https://x.com/i/bookmarks"

    tab, created, original = prepare_tab(ctx)
    cdp.enable_page(tab)
    cdp.add_init_script(tab, HOOK)
    print(f"[xm] opening {url}", flush=True)
    cdp.navigate(tab, url)
    time.sleep(8)

    hooked = cdp.evaluate(tab, "!!window.__xmHooked")
    if not hooked:
        finish_tab(tab, created, original)
        raise SystemExit("[xm] the capture hook did not install; aborting")
    scroll_and_collect(tab)

    data = cdp.evaluate(tab, DUMP)
    tweets = list(data["tweets"].values())
    rows = []
    for i, t in enumerate(tweets, 1):
        author = t.get("author") or ""
        if author:
            url = f"https://x.com/{author}/status/{t['id']}"
        else:
            # Without the author the permalink cannot be built; the importer
            # needs a /<user>/status/<id> URL to work.
            url = f"https://x.com/i/status/{t['id']}"
        rows.append({
            "saved_order": i,
            "id": t["id"],
            "url": url,
            "created": t.get("created_at", ""),
            "author_username": author,
            "author_name": "",
            "text": (t.get("text") or "").replace("\r\n", " ").replace("\n", " "),
        })
    fields = ["saved_order", "id", "url", "created", "author_username", "author_name", "text"]
    save_csv(args.out, rows, fields)
    print(f"[xm] {len(rows)} bookmarks captured (endpoints: {data.get('endpoints')})")
    missing_author = sum(1 for r in rows if not r["author_username"])
    if missing_author:
        print(f"[xm] WARNING: {missing_author} rows have no author - those URLs may not resolve.")
    if not rows:
        print("[xm] WARNING: nothing captured. The GraphQL shape may have changed - "
              "check the endpoints listed above before trusting this file.")
    finish_tab(tab, created, original)


def _handle_of(ctx):
    for p in list_profiles():
        if p["context"] == ctx and p["account"]:
            return p["account"].get("handle")
    return None


# --------------------------------------------------------------------------
# import: follow + bookmark in the destination account
# --------------------------------------------------------------------------

FOLLOW_JS = r"""
(() => {
  const u = %s;
  const doClick = %s;
  const FOLLOW_TEXTS = ['Follow', 'Following', 'Follow back'];

  let btn = null, label = null;
  for (const b of document.querySelectorAll('button[aria-label]')) {
    const a = b.getAttribute('aria-label') || '';
    if (/^(Following|Follow back|Unfollow|Follow) @/.test(a) && a.endsWith('@' + u)) {
      btn = b; label = a; break;
    }
  }
  if (!btn) {
    // Some profiles render the follow button without an aria-label.
    let node = document.querySelector('[data-testid="UserName"]');
    for (let i = 0; i < 5 && node && !btn; i++, node = node.parentElement) {
      const cands = Array.from(node.querySelectorAll('button')).filter((b) => {
        if (b.getAttribute('aria-label')) return false;
        return FOLLOW_TEXTS.indexOf((b.innerText || '').trim()) !== -1;
      });
      if (cands.length) {
        btn = cands[0];
        label = ((btn.innerText || '').trim()) + ' @' + u;
      }
    }
  }

  const body = (document.body ? document.body.innerText : '');
  const alerts = Array.from(document.querySelectorAll('[role="alert"]')).map((n) => n.innerText).join(' ');
  const hay = body + ' ' + alerts;
  const out = {
    label: label, found: !!btn, path: location.pathname,
    missing: !document.querySelector('[data-testid="UserName"]'),
    gone: /This account doesn.t exist|account suspended|User suspended/i.test(body),
    // X's rate-limit toast disappears after a few seconds, so it must be read
    // while it is on screen, not after the action settles.
    rate: /rate limit|following too many people|try again later|maximum number/i.test(hay),
    snippet: (alerts || '').slice(0, 140),
  };
  if (doClick && btn && label === 'Follow @' + u) {
    try { btn.scrollIntoView({ block: 'center' }); } catch (e) {}
    btn.click();
    out.clicked = true;
  }
  return out;
})()
"""

# One pattern, two runtimes. The page text is matched inside the browser and
# the same rule is asserted by tests/test_cli_offline.py - keeping them in one
# place stops the two from drifting, and that drift is how a live bookmark
# ended up filed as "deleted".
#
# Escaping note: this is a raw string, so the pattern reaches the browser
# with one backslash before the dot - a literal dot, which is what X's
# "Hmm...this page" contains. It used to carry two backslashes here, which
# the browser read as a literal backslash, so that branch never matched
# anything and a deleted tweet could slip through.
BOOKMARK_GONE_RE = (
    r"This Post was deleted|This post is gone|This post is from a suspended account"
    r"|limits who can view their posts|You.re unable to view this post"
    r"|Hmm\.this page|page doesn.t exist"
)
# The same rule, compiled for the offline tests, so there is still one source.
BOOKMARK_GONE_RE_SEARCH = re.compile(BOOKMARK_GONE_RE)
BOOKMARK_JS = r"""
(() => {
  const doClick = %s;
  const b = document.querySelector('button[data-testid="bookmark"], button[data-testid="removeBookmark"]');
  const body = (document.body ? document.body.innerText : '');
  const alerts = Array.from(document.querySelectorAll('[role="alert"]')).map((n) => n.innerText).join(' ');
  const hay = body + ' ' + alerts;
  const goneRe = new RegExp(%s);
  const why = (body.match(goneRe) || [])[0] || '';
  const out = {
    state: b ? b.getAttribute('data-testid') : null,
    gone: !!why,
    why: why,
    rate: /rate limit|too many requests|try again later/i.test(hay),
    snippet: (alerts || '').slice(0, 140),
  };
  if (doClick && b && out.state === 'bookmark') {
    try { b.scrollIntoView({ block: 'center' }); } catch (e) {}
    b.click();
    out.clicked = true;
  }
  return out;
})()
"""


def read_following_file(path):
    """Accept our own JSON, a Twitter Mark JSON/CSV export, or a plain list."""
    text = io.open(path, encoding="utf-8-sig").read()
    if text.lstrip().startswith(("[", "{")):
        data = json.loads(text)
        users = data["users"] if isinstance(data, dict) else data
        out = []
        for u in users:
            if isinstance(u, str):
                u = {"username": u}
            elif isinstance(u, dict):
                u = dict(u)
                if not (u.get("username") or "").strip():
                    # Other exporters spell the handle differently. Normalise it
                    # to "username" here, or the importer hits a KeyError on a
                    # file that looks perfectly reasonable.
                    for key in ("screen_name", "screenName", "handle", "user_name"):
                        val = u.get(key)
                        if isinstance(val, str) and val.strip():
                            u["username"] = val.strip().lstrip("@")
                            break
            out.append(u)
        return [u for u in out if _is_you_follow(u)]
    # CSV (Twitter Mark's following export)
    out = []
    for r in csv.DictReader(io.StringIO(text)):
        name = (r.get("username") or "").strip().lstrip("@")
        if not name or not _is_you_follow(r):
            continue
        out.append({"username": name, "name": (r.get("name") or "").strip()})
    return out


def _is_you_follow(rec):
    """Twitter Mark exports mix in accounts you do not follow.

    Keep a row only when it says explicitly that you follow the account;
    records without any such field (our own format) are kept as they are.
    """
    for key in ("youFollow", "you_follow"):
        if key in rec:
            v = rec[key]
            if isinstance(v, str):
                return v.strip().lower() == "true"
            return bool(v)
    rel = rec.get("relationship")
    if isinstance(rel, dict):
        # Some exporters put the flags in an object. A relationship blob with
        # no explicit flag says nothing, so the record is kept - treating it
        # as "not following" silently drops real accounts from the import.
        for key in ("following", "you_follow", "youFollow"):
            if key in rel:
                v = rel[key]
                if isinstance(v, str):
                    return v.strip().lower() == "true"
                return bool(v)
        return True
    if rel:
        return str(rel).strip().lower() == "you_follow"
    return True


def read_bookmark_file(path):
    with io.open(path, encoding="utf-8-sig") as fh:
        rows = list(csv.DictReader(fh))
    out = []
    for r in rows:
        tid = (r.get("id") or "").strip()
        url = (r.get("url") or "").strip()
        if not tid and url:
            m = re.search(r"/status/(\d+)", url)
            tid = m.group(1) if m else ""
        if not tid:
            continue
        out.append({"id": tid, "url": url})
    return out


def cmd_import_follow(args):
    users = read_following_file(args.file)
    progress = load_progress(args.progress or "follow_progress.json")
    settled = ("followed", "already_following", "requested", "unavailable")
    # Filter by progress BEFORE --limit: a resumed list starts with the accounts
    # the last run already followed, so slicing the raw file caps the run at
    # accounts that are already done and it never reaches the pending tail.
    todo = [u for u in users if progress.get(u["username"], {}).get("status") not in settled]
    if args.limit:
        todo = todo[:args.limit]
    print(f"[xm] {len(users)} accounts in file, {len(todo)} pending this run")
    if args.dry_run:
        print(f"[xm] dry run - nothing was clicked. First 10: "
              + ", ".join("@" + u["username"] for u in todo[:10]))
        return
    ensure_bridge()
    ctx = resolve_context(args.account, args.context)

    tab, created, original = prepare_tab(ctx)
    for i, u in enumerate(todo, 1):
        username = u["username"]
        started = time.time()
        try:
            cdp.wake(tab)
            cdp.navigate(tab, f"https://x.com/{username}")
        except Exception as exc:
            print(f"[xm] navigate failed @{username}: {exc}", flush=True)
            continue

        st = {}
        for _ in range(15):
            time.sleep(1.4)
            try:
                st = cdp.evaluate(tab, FOLLOW_JS % (json.dumps(username), "false"))
            except Exception:
                continue
            if st.get("label") or st.get("gone") or st.get("rate"):
                break

        label = st.get("label")
        status = "error"
        if st.get("rate"):
            status = "rate_limited"
        elif st.get("gone"):
            status = "unavailable"
        elif label in (f"Following @{username}", f"Unfollow @{username}"):
            status = "already_following"
        elif label == f"Follow back @{username}":
            status = "requested"
        elif label == f"Follow @{username}":
            clicked = False
            try:
                clicked = cdp.evaluate(tab, FOLLOW_JS % (json.dumps(username), "true")).get("clicked")
            except Exception:
                pass
            if not clicked:
                status = "error"
            else:
                # The click fires the mutation; the button label flips when X
                # answers. On a busy account that took ~20s, so a 14s window
                # reported "error" for follows that had in fact gone through -
                # they then sat in the ledger as pending and the next run had to
                # re-visit them. Wait long enough to see the real outcome.
                confirmed = None
                for _ in range(24):
                    time.sleep(1.5)
                    try:
                        after = cdp.evaluate(tab, FOLLOW_JS % (json.dumps(username), "false"))
                    except Exception:
                        continue
                    if after.get("rate"):
                        raise RateLimited(after.get("snippet", ""))
                    confirmed = after.get("label")
                    if confirmed and confirmed != f"Follow @{username}":
                        break
                if confirmed in (None, f"Follow @{username}"):
                    # The button often refuses to flip in place even though the
                    # click landed - three follows in a row were logged as
                    # errors and were in fact done. A fresh load renders the
                    # server state, so settle it that way before giving up.
                    try:
                        cdp.navigate(tab, f"https://x.com/{username}")
                        for _ in range(10):
                            time.sleep(1.5)
                            again = cdp.evaluate(tab, FOLLOW_JS % (json.dumps(username), "false"))
                            if again.get("rate"):
                                raise RateLimited(again.get("snippet", ""))
                            if again.get("label"):
                                confirmed = again.get("label")
                                break
                    except RateLimited:
                        raise
                    except Exception:
                        pass
                if confirmed in (f"Following @{username}", f"Unfollow @{username}"):
                    status = "followed"
                elif confirmed == f"Follow back @{username}":
                    status = "requested"
                else:
                    status = "error"
        else:
            # "The header never rendered" is not evidence of a dead account: a
            # cold tab once took 7.5s to paint and got filed as unavailable,
            # which is permanent and silently drops a real follow. Only the
            # response text marks an account gone; anything else stays retryable.
            status = "error"

        progress[username] = {"status": status, "at": time.strftime("%Y-%m-%d %H:%M:%S")}
        save_progress(args.progress or "follow_progress.json", progress)
        print(f"[xm] {i}/{len(todo)} @{username:20} -> {status} ({time.time() - started:.1f}s)", flush=True)

        if status == "rate_limited":
            finish_tab(tab, created, original)
            raise RateLimited(st.get("snippet", ""))

        # Follows are the action X throttles: default to a slow pace.
        time.sleep(human_delay(args.delay or 60))

    done = sum(1 for v in progress.values() if v["status"] in settled)
    print(f"[xm] done: {done}/{len(users)} handled")
    finish_tab(tab, created, original)


def cmd_import_bookmark(args):
    rows = read_bookmark_file(args.file)
    rows.sort(key=lambda r: int(r["id"]) if str(r["id"]).isdigit() else 0)
    progress = load_progress(args.progress or "bookmark_progress.json")
    settled = ("bookmarked", "already_bookmarked", "gone")
    # Same ordering rule as the follow importer: progress filter first, cap second.
    todo = [r for r in rows if progress.get(r["id"], {}).get("status") not in settled]
    if args.limit:
        todo = todo[:args.limit]
    print(f"[xm] {len(rows)} bookmarks in file, {len(todo)} pending this run")
    if args.dry_run:
        print(f"[xm] dry run - nothing was bookmarked. First 5: "
              + ", ".join(r["url"] for r in todo[:5]))
        return
    ensure_bridge()
    ctx = resolve_context(args.account, args.context)

    tab, created, original = prepare_tab(ctx)
    for i, r in enumerate(todo, 1):
        started = time.time()
        status = "error"
        try:
            cdp.wake(tab)
            cdp.navigate(tab, r["url"])
        except Exception as exc:
            print(f"[xm] navigate failed {r['id']}: {exc}", flush=True)
            continue

        st = {}
        for _ in range(14):
            time.sleep(1.2)
            try:
                st = cdp.evaluate(tab, BOOKMARK_JS % ("false", json.dumps(BOOKMARK_GONE_RE)))
            except Exception:
                continue
            if st.get("state") or st.get("gone") or st.get("rate"):
                break

        if st.get("rate"):
            status = "rate_limited"
        elif st.get("gone"):
            status = "gone"
        elif st.get("state") == "removeBookmark":
            status = "already_bookmarked"
        elif st.get("state") == "bookmark":
            clicked = False
            try:
                clicked = cdp.evaluate(tab, BOOKMARK_JS % ("true", json.dumps(BOOKMARK_GONE_RE))).get("clicked")
            except Exception:
                pass
            if not clicked:
                status = "error"
            else:
                for _ in range(14):
                    time.sleep(1.0)
                    try:
                        after = cdp.evaluate(tab, BOOKMARK_JS % ("false", json.dumps(BOOKMARK_GONE_RE)))
                    except Exception:
                        continue
                    if after.get("rate"):
                        raise RateLimited(after.get("snippet", ""))
                    if after.get("state") == "removeBookmark":
                        status = "bookmarked"
                        break
                else:
                    # The same false negative the follow importer had: on a run
                    # of this migration 18 bookmarks were logged as errors and
                    # every one of them had in fact been saved. The icon lags
                    # behind the write, so settle it with a fresh load.
                    try:
                        cdp.navigate(tab, r["url"])
                        for _ in range(10):
                            time.sleep(1.0)
                            again = cdp.evaluate(tab, BOOKMARK_JS % ("false", json.dumps(BOOKMARK_GONE_RE)))
                            if again.get("rate"):
                                raise RateLimited(again.get("snippet", ""))
                            if again.get("state"):
                                if again.get("state") == "removeBookmark":
                                    status = "bookmarked"
                                break
                    except RateLimited:
                        raise
                    except Exception:
                        pass
        else:
            # Same rule as follows: no bookmark button after the poll timeout is
            # an unloaded page, not proof the tweet is gone. Calling it "gone"
            # retires the item for good; "error" gets another look next run.
            status = "error"

        progress[r["id"]] = {"status": status, "at": time.strftime("%Y-%m-%d %H:%M:%S"),
                             "url": r["url"]}
        if status == "gone" and st.get("why"):
            # Keep X's own sentence - "from a suspended account" and "limits who
            # can view their posts" are both unbookmarkable, and the report
            # should say which rather than just "gone".
            progress[r["id"]]["why"] = st["why"]
        save_progress(args.progress or "bookmark_progress.json", progress)
        print(f"[xm] {i}/{len(todo)} {r['id']} -> {status} ({time.time() - started:.1f}s)", flush=True)

        if status == "rate_limited":
            finish_tab(tab, created, original)
            raise RateLimited(st.get("snippet", ""))

        time.sleep(human_delay(args.delay))

    counts = {}
    for v in progress.values():
        counts[v["status"]] = counts.get(v["status"], 0) + 1
    print(f"[xm] done: {json.dumps(counts, ensure_ascii=False)}")
    finish_tab(tab, created, original)


# --------------------------------------------------------------------------
# verify: independent re-read of the destination account
# --------------------------------------------------------------------------

VERIFY_FOLLOW = """(() => {
  const u = %s;
  for (const b of document.querySelectorAll('button[aria-label]')) {
    const a = b.getAttribute('aria-label') || '';
    if (/^(Following|Follow back|Unfollow|Follow) @/.test(a) && a.endsWith('@' + u)) return {label: a};
  }
  let node = document.querySelector('[data-testid="UserName"]');
  for (let i = 0; i < 5 && node; i++, node = node.parentElement) {
    const cands = Array.from(node.querySelectorAll('button')).filter((b) => {
      if (b.getAttribute('aria-label')) return false;
      return ['Follow', 'Following', 'Follow back'].indexOf((b.innerText || '').trim()) !== -1;
    });
    if (cands.length) return {label: (cands[0].innerText || '').trim() + ' @' + u};
  }
  return {label: null};
})()"""

VERIFY_BOOKMARK = """(() => {
  const b = document.querySelector('button[data-testid="bookmark"], button[data-testid="removeBookmark"]');
  return {state: b ? b.getAttribute('data-testid') : null};
})()"""


def cmd_verify(args):
    ensure_bridge()
    ctx = resolve_context(args.account, args.context)
    users = read_following_file(args.following) if args.following else []
    rows = read_bookmark_file(args.bookmarks) if args.bookmarks else []
    sample = random.sample(rows, min(args.sample, len(rows))) if rows else []

    tab, created, original = prepare_tab(ctx)

    counts = {}
    bad = []
    for i, u in enumerate(users, 1):
        name = u["username"]
        try:
            cdp.wake(tab)
            cdp.navigate(tab, f"https://x.com/{name}")
            label = None
            for _ in range(14):
                time.sleep(1.4)
                try:
                    label = cdp.evaluate(tab, VERIFY_FOLLOW % json.dumps(name)).get("label")
                except Exception:
                    continue
                if label:
                    break
            # "Unfollow @user".split("@")[0] keeps the trailing space, and an
            # untrimmed key made every account look like "not following".
            key = (label or "none").split("@")[0].strip()
            counts[key] = counts.get(key, 0) + 1
            if key not in ("Following", "Unfollow"):
                bad.append((name, label))
            print(f"[xm] follow {i}/{len(users)} @{name:20} {key}", flush=True)
        except Exception as exc:
            print(f"[xm] follow {i}/{len(users)} @{name:20} ERR {str(exc)[:60]}", flush=True)

    bm = {}
    for i, r in enumerate(sample, 1):
        try:
            cdp.navigate(tab, r["url"])
            state = None
            for _ in range(12):
                time.sleep(1.2)
                try:
                    state = cdp.evaluate(tab, VERIFY_BOOKMARK).get("state")
                except Exception:
                    continue
                if state:
                    break
            bm[state or "none"] = bm.get(state or "none", 0) + 1
            print(f"[xm] bookmark {i}/{len(sample)} {r['id']} -> {state}", flush=True)
        except Exception as exc:
            print(f"[xm] bookmark {i}/{len(sample)} ERR {str(exc)[:60]}", flush=True)

    print(f"\n[xm] follow summary: {json.dumps(counts, ensure_ascii=False)}")
    if bad:
        print(f"[xm] not following: {json.dumps(bad, ensure_ascii=False)}")
    print(f"[xm] bookmark sample ({len(sample)}): {json.dumps(bm, ensure_ascii=False)}")
    finish_tab(tab, created, original)


# --------------------------------------------------------------------------

def cmd_report(args):
    """Offline report: what was done, what is left, what needs a retry.

    Reads the progress files and the input files. It never touches Chrome, so
    it can be run at any time - including after a job was interrupted.
    """
    now = time.strftime("%Y-%m-%d %H:%M:%S")
    out = []
    out.append("# X migration report")
    out.append("")
    out.append(f"Generated {now}")
    if args.dest:
        out.append(f"Destination account: @{args.dest.lstrip('@')}")
    if args.source:
        out.append(f"Source account: @{args.source.lstrip('@')}")
    out.append("")

    def section(title, items, progress, settled, link):
        """One action type: counts, pending list, attention list."""
        counts = {}
        for v in progress.values():
            counts[v.get("status", "?")] = counts.get(v.get("status", "?"), 0) + 1
        pending = [i for i in items if progress.get(i, {}).get("status") not in settled]
        attention = [(i, progress.get(i, {}).get("status"))
                     for i in items if progress.get(i, {}).get("status") in
                     ("error", "unavailable", "gone", "rate_limited")]
        out.append(f"## {title}")
        out.append("")
        if not items:
            out.append("_No input file was given._")
            out.append("")
            return
        out.append(f"{len(items)} in the input file, {len(items) - len(pending)} settled, "
                   f"{len(pending)} pending.")
        out.append("")
        if counts:
            out.append("| Status | Count |")
            out.append("|---|---:|")
            for k in sorted(counts):
                out.append(f"| {k} | {counts[k]} |")
            out.append("")
        if attention:
            out.append("### Needs a look")
            out.append("")
            for item, status in attention:
                why = progress.get(item, {}).get("why")
                out.append(f"- `{status}` {link(item)}" + (f" - {why}" if why else ""))
            out.append("")
        if pending:
            out.append("### Still pending")
            out.append("")
            for item in pending[:25]:
                out.append(f"- {link(item)}")
            if len(pending) > 25:
                out.append(f"- ...and {len(pending) - 25} more")
            out.append("")

    if args.following:
        users = read_following_file(args.following)
        progress = load_progress(args.progress_follow or "follow_progress.json")
        section("Follows", [u["username"] for u in users], progress,
                ("followed", "already_following", "requested", "unavailable"),
                lambda n: f"@{n}")
    if args.bookmarks:
        rows = read_bookmark_file(args.bookmarks)
        progress = load_progress(args.progress_bookmark or "bookmark_progress.json")
        urls = {r["id"]: r["url"] for r in rows}
        section("Bookmarks", [r["id"] for r in rows], progress,
                ("bookmarked", "already_bookmarked", "gone"),
                lambda n: urls.get(n) or progress.get(n, {}).get("url") or n)
    if not args.following and not args.bookmarks:
        raise SystemExit("[xm] report needs --following and/or --bookmarks")

    out.append("---")
    out.append("")
    out.append("Settled means the destination account confirmed it. `error` entries are "
               "transient and are retried on the next run; `rate_limited` means the run "
               "stopped on purpose - wait an hour before resuming.")
    text = "\n".join(out) + "\n"
    if args.out:
        path = os.path.abspath(args.out)
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with io.open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
        print(f"[xm] wrote {path}")
    else:
        print(text)


def main():
    parser = argparse.ArgumentParser(prog="xm.py", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("profiles", help="list Chrome profiles and signed-in X accounts")
    p.set_defaults(func=cmd_profiles)

    exp = sub.add_parser("export", help="export data from a source account")
    exp_sub = exp.add_subparsers(dest="what", required=True)
    for name, helptext in (("following", "export the accounts a profile follows"),
                           ("bookmarks", "export a profile's bookmarks")):
        p = exp_sub.add_parser(name, help=helptext)
        p.add_argument("--out", required=True)
        p.add_argument("--account", help="signed-in handle of the source profile, e.g. @name")
        p.add_argument("--context", help="browserContextId of the source profile")
        p.add_argument("--handle", help="handle whose following list to read")
        p.set_defaults(func=cmd_export_following if name == "following" else cmd_export_bookmarks)

    imp = sub.add_parser("import", help="apply data to a destination account")
    imp_sub = imp.add_subparsers(dest="what", required=True)
    p = imp_sub.add_parser("follow", help="follow accounts listed in a file")
    p.add_argument("--file", required=True)
    p.add_argument("--account", help="signed-in handle of the destination profile")
    p.add_argument("--context", help="browserContextId of the destination profile")
    p.add_argument("--delay", type=float, help="seconds between follows (default 60)")
    p.add_argument("--limit", type=int)
    p.add_argument("--dry-run", action="store_true",
                   help="parse the file and report the plan without clicking anything")
    p.add_argument("--progress", help="progress file name in ~/.x-migrate/progress, "
                                    "or an absolute path (default follow_progress.json)")
    p.set_defaults(func=cmd_import_follow)

    p = imp_sub.add_parser("bookmark", help="bookmark tweets listed in a file")
    p.add_argument("--file", required=True)
    p.add_argument("--account", help="signed-in handle of the destination profile")
    p.add_argument("--context", help="browserContextId of the destination profile")
    p.add_argument("--delay", type=float, help="seconds between bookmarks (default 5-20)")
    p.add_argument("--limit", type=int)
    p.add_argument("--dry-run", action="store_true",
                   help="parse the file and report the plan without clicking anything")
    p.add_argument("--progress", help="progress file name in ~/.x-migrate/progress, "
                                    "or an absolute path (default bookmark_progress.json)")
    p.set_defaults(func=cmd_import_bookmark)

    p = sub.add_parser("verify", help="re-read the destination account and report")
    p.add_argument("--following")
    p.add_argument("--bookmarks")
    p.add_argument("--account")
    p.add_argument("--context")
    p.add_argument("--sample", type=int, default=12)
    p.set_defaults(func=cmd_verify)

    p = sub.add_parser("report", help="write a Markdown report of a migration (offline)")
    p.add_argument("--following", help="the following file that was imported")
    p.add_argument("--bookmarks", help="the bookmarks file that was imported")
    p.add_argument("--progress-follow", default="follow_progress.json")
    p.add_argument("--progress-bookmark", default="bookmark_progress.json")
    p.add_argument("--source", help="source account handle, for the header")
    p.add_argument("--dest", help="destination account handle, for the header")
    p.add_argument("--out", help="write the report here instead of stdout")
    p.set_defaults(func=cmd_report)

    args = parser.parse_args()
    try:
        args.func(args)
    except RateLimited as exc:
        print(f"\n[xm] RATE LIMITED - stopped early, progress saved. {exc}")
        print("[xm] Everything is resumable: rerun the same command later. Wait at")
        print("[xm] least an hour (X lifts follow limits slowly), then retry a small")
        print("[xm] batch with a LONGER --delay. A shorter delay gets you limited sooner.")
        sys.exit(2)
        sys.exit(3)


if __name__ == "__main__":
    main()
