// Self-check for the export hook.
//
// The hook is the part of this skill that cannot be verified by looking at it:
// it parses X's GraphQL responses, and the two ways it used to go wrong were
// invisible in the output (users captured in reverse order, tweet authors
// missing). This test feeds it recorded-shape responses and asserts on the
// result, so a change to the hook fails here instead of silently exporting a
// wrong list.
//
//   node scripts/test-hook.mjs
//
// The hook source is read out of xm.py, so the test always exercises the
// code that actually ships.

import fs from 'node:fs';
import path from 'node:path';
import vm from 'node:vm';
import { fileURLToPath } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const XM = path.join(HERE, 'xm.py');

function hookSource() {
  const src = fs.readFileSync(XM, 'utf8');
  const m = src.match(/^HOOK = r"""([\s\S]*?)"""$/m);
  if (!m) throw new Error('could not find the HOOK block in xm.py');
  return m[1];
}

function dumpSource() {
  const src = fs.readFileSync(XM, 'utf8');
  const m = src.match(/^DUMP = """([\s\S]*?)"""$/m);
  if (!m) throw new Error('could not find the DUMP block in xm.py');
  return m[1];
}

// A fake browser page: window.fetch and XMLHttpRequest are the two transports
// X uses for GraphQL, and the hook patches both.
function makePage() {
  const win = {};
  win.fetch = async () => { throw new Error('not used in the test'); };
  class FakeXHR {
    open(method, url) { this.__url = String(url); }
    send() {}
    addEventListener() {}
  }
  return { win, FakeXHR };
}

async function runHook(responses) {
  const { win, FakeXHR } = makePage();
  // One endpoint can answer many times (that is how pagination arrives), so
  // each url keeps a queue of bodies.
  const queues = new Map();
  for (const r of responses) {
    if (!queues.has(r.url)) queues.set(r.url, []);
    queues.get(r.url).push(r.body);
  }
  // The page's own fetch: returns a response whose clone() carries the body.
  win.fetch = async (url) => {
    const key = typeof url === 'string' ? url : (url && url.url);
    const queue = queues.get(key) || [];
    const body = queue.length > 1 ? queue.shift() : queue[0];
    return { clone() { return { text: async () => body }; } };
  };
  const ctx = vm.createContext({ window: win, XMLHttpRequest: FakeXHR });
  vm.runInContext(hookSource(), ctx);

  for (const { url } of responses) {
    await win.fetch(url); // the hook replaced win.fetch with its wrapper
  }
  await new Promise((r) => setTimeout(r, 0)); // let the clone().text() handler run
  return { win };
}

// The fixtures below mirror the payloads X actually returned (captured
// 2026-12-01): snake_case `user_results` / `tweet_results`, counts under
// `relationship_counts`, no `legacy` on users. If X reshapes these, update the
// fixture from a fresh capture - that is the point of this test.
function followingResponse(handles) {
  const entries = handles.map((h, i) => ({
    entryId: `user-${1000 + i}`,
    content: {
      __typename: 'TimelineTimelineItem',
      itemContent: {
        __typename: 'TimelineUser',
        itemType: 'TimelineUser',
        userDisplayType: 'User',
        user_results: {
          result: {
            __typename: 'User',
            rest_id: String(1000 + i),
            core: { created_at: 'Fri May 10 09:14:14 +0000 2024', name: h.toUpperCase(), screen_name: h },
            relationship_counts: { followers: 10 * (i + 1), following: 5 },
            privacy: { protected: false },
            verification: { verified: false },
            is_blue_verified: i % 2 === 0,
          },
        },
      },
    },
  }));
  return JSON.stringify({
    data: { user: { result: { timeline: { timeline: { instructions: [
      { type: 'TimelineClearCache' },
      { type: 'TimelineAddEntries', entries },
    ] } } } } },
  });
}

function bookmarkResponse(tweets) {
  const entries = tweets.map((t, i) => ({
    entryId: `tweet-${i + 1}`,
    content: {
      __typename: 'TimelineTimelineItem',
      itemContent: {
        __typename: 'TimelineTweet',
        tweet_results: {
          result: {
            __typename: 'Tweet',
            rest_id: t.id,
            legacy: { full_text: t.text, created_at: t.created_at },
            core: t.author
              ? { user_results: { result: { core: { screen_name: t.author } } } }
              : {},
          },
        },
      },
    },
  }));
  return JSON.stringify({
    data: { bookmark_timeline_v2: { timeline: { instructions: [
      { type: 'TimelineAddEntries', entries },
    ] } } },
  });
}

// --- assertions -----------------------------------------------------------

let failures = 0;
function check(name, actual, expected) {
  const a = JSON.stringify(actual);
  const e = JSON.stringify(expected);
  if (a === e) {
    console.log(`  ok   ${name}`);
  } else {
    failures++;
    console.log(`  FAIL ${name}\n         expected ${e}\n         actual   ${a}`);
  }
}

const HANDLES = ['alpha_account', 'bravo_account', 'charlie_x', 'delta_account', 'echo_ops'];

console.log('following export');
{
  const { win } = await runHook([
    { url: 'https://x.com/i/api/graphql/abc/Following', body: followingResponse(HANDLES) },
  ]);
  const users = Object.values(win.__xmUsers || {});
  check('captured every handle', users.map((u) => u.username), HANDLES);
  check('kept the timeline order', users.map((u) => u.username), HANDLES);
  check('kept the display name', users[0].name, 'ALPHA_ACCOUNT');
  check('read followers from relationship_counts', users[0].followers, 10);
  check('read the id', users[0].id, '1000');
  check('read is_blue_verified', users[0].verified, true);
  check('read privacy.protected', users[0].protected, false);
  check('counted the entries', win.__xmEntries, HANDLES.length);
  check('recorded the endpoint', win.__xmUrls, ['Following']);
}

console.log('bookmark export');
{
  const { win } = await runHook([
    { url: 'https://x.com/i/api/graphql/abc/BookmarksTimeline', body: bookmarkResponse([
      { id: '111', text: 'first', created_at: '2026-01-01T00:00:00Z', author: 'carol' },
      { id: '222', text: 'second', created_at: '2026-01-02T00:00:00Z', author: 'dave' },
    ]) },
  ]);
  const tweets = Object.values(win.__xmTweets || {});
  check('captured both tweets', tweets.map((t) => t.id), ['111', '222']);
  check('read the author', tweets.map((t) => t.author), ['carol', 'dave']);
  check('read the text', tweets.map((t) => t.text), ['first', 'second']);
}

console.log('tweet without an author');
{
  const { win } = await runHook([
    { url: 'https://x.com/i/api/graphql/abc/BookmarksTimeline',
      body: bookmarkResponse([{ id: '333', text: 'anon', created_at: '', author: null }]) },
  ]);
  const tweets = Object.values(win.__xmTweets || {});
  check('still captured the tweet', tweets.map((t) => t.id), ['333']);
  check('left the author empty', tweets.map((t) => t.author), ['']);
}

console.log('second page appends, it does not overwrite');
{
  const { win } = await runHook([
    { url: 'https://x.com/i/api/graphql/abc/Following', body: followingResponse(['a', 'b']) },
    { url: 'https://x.com/i/api/graphql/abc/Following', body: followingResponse(['c', 'd']) },
  ]);
  check('kept every handle', Object.values(win.__xmUsers || {}).map((u) => u.username),
    ['a', 'b', 'c', 'd']);
}

console.log('camelCase payloads (older shape) still parse');
{
  const body = JSON.stringify({
    data: { user: { result: { timeline: { timeline: { instructions: [
      { type: 'TimelineAddEntries', entries: [{
        entryId: 'user-9',
        content: { itemContent: { userResults: { result: {
          rest_id: '9',
          core: { screen_name: 'legacy_user', name: 'Legacy', followers_count: 7,
                  verified: true, protected: false },
        } } } },
      }] },
    ] } } } } },
  });
  const { win } = await runHook([
    { url: 'https://x.com/i/api/graphql/abc/Following', body },
  ]);
  const users = Object.values(win.__xmUsers || {});
  check('parsed the camelCase shape', users.map((u) => u.username), ['legacy_user']);
  check('used core.followers_count', users[0].followers, 7);
  check('used core.verified', users[0].verified, true);
}

console.log('an older hook left on the tab does not block the new one');
{
  // Page.addScriptToEvaluateOnNewDocument scripts stay on the tab for its whole
  // life, so a tab an earlier buggy export touched still runs that hook, and it
  // sets __xmHooked before this one can. An export that then reports "0 users"
  // while the page plainly loaded 33 entries is exactly this. The new hook must
  // take over instead of deferring.
  const { win, FakeXHR } = makePage();
  const queues = new Map([
    ['https://x.com/i/api/graphql/abc/Following', [followingResponse(['fresh_one', 'fresh_two'])]],
  ]);
  win.fetch = async (url) => {
    const body = (queues.get(url) || [''])[0];
    return { clone() { return { text: async () => body }; } };
  };
  const ctx = vm.createContext({ window: win, XMLHttpRequest: FakeXHR });

  // The stale hook: same guard an earlier version used, nothing versioned.
  vm.runInContext(`
    (() => {
      if (window.__xmHooked) return;
      window.__xmHooked = true;
      window.__xmUsers = {};
      const f = window.fetch;
      window.fetch = async function (...a) { return f.apply(this, a); };
    })();
  `, ctx);
  check('the stale hook claimed the page', win.__xmHooked, true);

  vm.runInContext(hookSource(), ctx);
  check('the new hook installed over it', win.__xmHookVer, 3);
  await win.fetch('https://x.com/i/api/graphql/abc/Following');
  await new Promise((r) => setTimeout(r, 0));
  check('and still captured the users', Object.values(win.__xmUsers).map((u) => u.username),
    ['fresh_one', 'fresh_two']);
}

console.log('DUMP actually returns the data');
{
  // A dump expression that is never invoked evaluates to a function, and CDP
  // hands that back as `{}` - an export that "captured 31 records" then writes
  // an empty file. This check would have caught exactly that.
  const { win, FakeXHR } = makePage();
  win.__xmUsers = { alpha: { username: 'alpha' } };
  win.__xmTweets = {};
  win.__xmUrls = ['Following'];
  win.__xmEntries = 1;
  const ctx = vm.createContext({
    window: win, XMLHttpRequest: FakeXHR, location: { pathname: '/someone/following' },
  });
  const dump = vm.runInContext(dumpSource(), ctx);
  check('DUMP is a value, not a function', typeof dump, 'object');
  check('DUMP carries the users', (dump.users || []).map((u) => u.username), ['alpha']);
  check('DUMP carries the path', dump.path, '/someone/following');
}

console.log(failures ? `\n${failures} check(s) failed` : '\nall checks passed');
process.exit(failures ? 1 : 0);
