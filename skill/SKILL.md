---
name: x-migrate
description: >-
  Export and import X (Twitter) follows and bookmarks between accounts by driving
  the user's already-signed-in Chrome over the Chrome DevTools Protocol - no
  second browser, no re-login, no third-party account. Use when the user wants to
  migrate, copy, sync, back up or restore X/Twitter follows, following lists,
  bookmarks or saved tweets between accounts, or wants an export of their X
  graph. Covers multi-profile Chrome setups, rate-limit-safe pacing, and
  resumable progress. Triggers: migrate twitter account, move bookmarks to
  another account, export twitter bookmarks, transfer x follows, copy x account,
  twitter backup, 迁移 X 关注, 导出书签, 换号关注.
---

# x-migrate

Move X (Twitter) **follows** and **bookmarks** between two accounts, reusing the
user's real Chrome session - so both accounts keep their login, cookies and
anti-bot trust. No second browser, no password, no third-party service.

The session never leaves the machine: the script talks to Chrome over
localhost and writes files only where you point it.

## Layout

| Path | What it is |
|---|---|
| `scripts/xm.py` | CLI: `profiles`, `export`, `import`, `verify`, `report` |
| `scripts/cdp.py` | CDP client library (talks to the bridge) |
| `scripts/cdp-bridge.mjs` | Local CDP bridge, one long-lived connection to Chrome |
| `scripts/test-hook.mjs` | Self-check for the export hook: `node scripts/test-hook.mjs` |

## Quick start

```bash
# 0. once per session: which Chrome profile is which account?
python scripts/xm.py profiles

# 1. export from the source account
python scripts/xm.py export following --account @source_user --out following.json
python scripts/xm.py export bookmarks --account @source_user --out bookmarks.csv

# 2. read the plan - nothing is clicked, nothing is opened
python scripts/xm.py import follow   --file following.json --dry-run
python scripts/xm.py import bookmark --file bookmarks.csv  --dry-run

# 3. import into the destination account (follows wait 60s apart by default)
python scripts/xm.py import follow   --account @dest_user --file following.json
python scripts/xm.py import bookmark --account @dest_user --file bookmarks.csv

# 4. write the report, then independently re-read the destination
python scripts/xm.py report --following following.json --bookmarks bookmarks.csv --out report.md
python scripts/xm.py verify  --following following.json --bookmarks bookmarks.csv --sample 12
```

`--account` takes the handle signed in to that profile; `--context` takes a raw
`browserContextId` from `profiles` when handles are ambiguous. `--progress
<name-or-path>` keeps two destinations from sharing state.

Export reads X's own GraphQL responses through an injected hook, so it captures
accounts that do not follow you back - DOM scraping cannot. Import clicks the
real UI buttons.

## Before the first command

Needs Python 3.8+ (standard library only) and Node 22+. Nothing to install.

1. Chrome must expose its debugging port: open `chrome://inspect/#remote-debugging`
   and tick **Allow remote debugging for this browser instance** (it writes
   `DevToolsActivePort`; the port is usually 9222).
2. `xm.py` starts the bridge automatically. The first connection makes Chrome
   show an approval prompt - **the user must click "Allow"**. Chrome allows only
   one debugging connection at a time, so keep one bridge alive for the whole
   session and never start a second one.
3. `python scripts/xm.py profiles` lists every Chrome profile and the X account
   signed in to it. Read this before anything else - it is how you tell the
   source profile from the destination profile.

Full setup detail, including how to map accounts to profiles: `references/setup.md`.
File formats, and the Twitter Mark export format that is accepted as input:
`references/formats.md`.

## Where state lives

`~/.x-migrate/progress/` holds one ledger per account pair and action, written
after every single action. `~/.x-migrate/work/` holds exports and reports.
Nothing else belongs there - the tool drives the browser the user already
signed in to and never copies a Chrome profile or stores credentials.

## Rate limits - the part that decides whether this works

X rate-limits follows hard. In testing, one account was cut off after **16
follows in ~6.5 minutes**; the follow button silently stops working and a toast
says "Sorry, you are rate limited. Please wait a few moments then try again."
Bookmarks are throttled separately and far more loosely.

Rules:

- **Default to a slow pace.** `import follow` waits 60s between follows by
  default. Passing nothing is the safe thing; a faster `--delay` is what
  trips the limit.
- **The rate-limit toast lives ~5 seconds.** Detect it while it is on screen.
  Reading the page after the action settles finds nothing, and the failure gets
  misfiled as "error". `xm.py` reads it during the confirmation loop.
- **Stop, do not push through.** `xm.py` exits with code 2 on a rate limit and
  saves progress. Resume later with the same command; it continues where it
  stopped. Do not shorten `--delay` to "get through" - that is what caused the
  limit.
- **Never run two import jobs against one account**, and never import follows
  and bookmarks in parallel - they share the account's reputation.
- If a limit has already been hit, wait at least an hour before resuming, and
  resume slower than before.

Progress lives in `~/.x-migrate/progress/*.json`, one file per action, written
after every single action. Ctrl+C is safe; re-running resumes.

Details, including what the limits look like in practice: `references/rate-limits.md`.

## Troubleshooting

**Commands hang with no error.** Chrome freezes the renderers of windows that
are occluded or in the background, and a frozen renderer never answers
`Runtime.evaluate` - the call just times out. Fix: `Page.bringToFront` on the
tab (`cdp.wake()` does this). `xm.py` calls it before every navigation. It does
steal focus, which is the intended behaviour: the user can see the automation.

**Only one profile works.** Chrome refuses `Target.createTarget` for a profile
other than the default one ("Failed to find browser context"). Reuse an
existing x.com tab in that profile instead - `xm.py` does this automatically and
restores it afterwards. If a tab *is* created but lands in the default profile
anyway, `xm.py` closes it rather than importing into the wrong account.

**The capture hook never installs.** `Page.addScriptToEvaluateOnNewDocument` is
ignored unless `Page.enable` ran first on the same session.

**An export comes back empty.** Run `node scripts/test-hook.mjs` first - if it
passes, the parsing is right and the problem is installation. The hook is
registered with `Page.addScriptToEvaluateOnNewDocument`, and **those scripts stay
on the tab for its whole life**: a tab an earlier or buggy export touched still
runs that hook, it sets the "already installed" flag first, and the new hook
defers to it while the old one finds nothing. `xm.py` therefore versions the
hook and takes over instead of bailing out (bump `VER` in `HOOK` when the
payload handling changes). If the numbers still look wrong, close the tab and
let `xm.py` open a fresh one.

**A follow does not register.** X renders the follow button in three shapes:
`aria-label="Follow @user"`, no aria-label with the text "Follow", and a
"Subscribe to @user" button that also ends with the handle. Match on the
follow-family labels only, and fall back to the header text.

**The ledger says `error` but the action was done.** The button label and the
bookmark icon lag behind the write - on a real run, 3 follows and 18 bookmarks
were logged as errors and every one had gone through. Both importers now wait,
then reload the page and read the stored state before calling something an
error. If an older progress file is full of errors, do not re-click it: run
`verify` against that list, and it reads the true state back without writing
anything. Re-running the importer is also safe - it only clicks a button that
still says "Follow" or "Bookmark".

**An account is logged as `unavailable`.** Only X's own wording counts: the
profile prints "This account doesn't exist" or "account suspended". A page that
has simply not painted yet looks identical in the DOM - no header, no button -
and calling that `unavailable` retires the account for good while it is perfectly
followable. The importer treats only the explicit message as unavailable and
keeps everything else retryable.

**Nothing can connect at all.** Another debugging client (Playwright, a
`cdp-proxy`) holds the single connection slot. Stop it first.

## Boundaries

- X forbids bulk automation in its terms of service. Keep rates low, keep the
  volume small, and confirm with the user before importing a large list.
- Bookmarks are private to the account. Importing them into another account
  makes that account's copy visible to anyone who follows it.
- Only follows and bookmarks are covered. Lists, DMs, likes and posts are not.
- The tool never uploads anything and never asks for a password. It drives the
  browser the user already signed in to, and it writes only the files named on
  the command line.
