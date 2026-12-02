# Setup

## 0. What has to be on the machine

| Requirement | Why |
|---|---|
| Python 3.8+ (standard library only) | `scripts/xm.py`, `scripts/cdp.py` - no pip install |
| Node 22+ | `scripts/cdp-bridge.mjs` uses the built-in `WebSocket` (Node 21 and older need `npm i ws`) |
| Google Chrome 136+ | the remote-debugging toggle and `DevToolsActivePort` |
| Windows | this is where the skill was built and tested. The bridge reads `%LOCALAPPDATA%`; on macOS/Linux point it at `~/Library/Application Support/Google/Chrome/User Data/DevToolsActivePort` instead |

## 0b. What this tool must never do

**Never copy a Chrome user-data directory.** An earlier version of this project
signed in through a throwaway Chrome of its own, which left a full profile copy
behind - `Login Data`, `Web Data`, `History` and the account's session cookies,
sitting in the state directory. That approach is obsolete: driving the profile
the user already signed in to is the whole point, and it keeps the account's
trust and cookies where they belong.

The state directory holds two things and nothing else:

```
~/.x-migrate/
├── progress/   one ledger per account pair and action
└── work/       exports, reports, diagnostics
```

No profile copies, no credential stores, no caches. If a tool in this family
ever needs to persist anything else, it belongs outside `~/.x-migrate/`.


## 1. Turn on Chrome's debugging port

Chrome 136+ removed `--remote-debugging-port` for the default profile. The
supported way is a UI toggle:

1. Open `chrome://inspect/#remote-debugging` in the Chrome you want to drive.
2. Tick **Allow remote debugging for this browser instance**.
3. Chrome may ask to restart - do it.

The port (usually 9222) and the WebSocket path are written to:

```
%LOCALAPPDATA%\Google\Chrome\User Data\DevToolsActivePort
```

The HTTP discovery endpoints (`/json/version`, `/json/list`) return **404** in
this mode. Everything must go through the WebSocket path in that file, or
through the bridge in this skill, which reads it for you.

## 2. The approval prompt

Every new debugging connection makes Chrome show a prompt. The user has to
click "Allow". Until they do, the connection just hangs - there is no error.

Chrome allows **one debugging connection at a time**. If Playwright, a
`cdp-proxy`, or a second bridge holds the slot, new connections hang the same
way. The bridge in this skill keeps one connection alive for the whole session.

## 3. Map profiles to accounts

One Chrome install can hold several profiles, each with its own cookies - that
is how two X accounts can be signed in at the same time.

```bash
python scripts/xm.py profiles
```

Output looks like:

```
78B47C31...  x-tabs=2  @old_account (yuwen @old_account)
      5629A81E  https://x.com/home
BEE26099...  x-tabs=1  @new_account (yuwen @new_account)
      632D3B4E  https://x.com/explore
```

The first column is the `browserContextId`; pass it as `--context` when
`--account` is ambiguous. The profile is identified by reading the signed-in
account from an open x.com tab, so a profile needs at least one x.com tab
open at the moment you run `profiles`.

To sign a second account in, open x.com in that profile's window and log in
normally. No extra setup.

## 4. The bridge

`xm.py` starts `scripts/cdp-bridge.mjs` on demand (port 3457, override with
`XCDP_PORT`). To run it yourself:

```bash
node scripts/cdp-bridge.mjs
```

Set the same variable for the client, or the two will not talk to each other:

```bash
XCDP_PORT=3458 python scripts/xm.py profiles
```

The bridge connects to Chrome as soon as it starts, so the approval prompt
appears right away instead of at the first command. `xm.py` waits for the
connection and prints what to do if it never arrives:

```
[xm] waiting for Chrome to allow the debugging connection - click 'Allow' in
     the Chrome prompt if one is showing.
```

Endpoints: `/health`, `/targets`, `/new`, `/close`, `/navigate`, `/eval`,
`/cdp` (raw passthrough - `{method, params}`), `/detach`.

`/health` reports `connected` and also triggers the connection, so a caller
can poll it instead of issuing a command that would hang until approval.

## Quirks worth remembering

- **Frozen renderers.** Chrome freezes renderers of occluded/background
  windows. A frozen renderer does not answer `Runtime.evaluate`; the call hangs
  until it times out. `Page.bringToFront` wakes it. Always wake a tab before
  driving it.
- **Tab creation is limited to one profile.** `Target.createTarget` with a
  `browserContextId` works for the profile Chrome treats as default; for other
  profiles it fails with "Failed to find browser context". Reuse an existing
  tab there. Note that creating a tab *without* `browserContextId` lands in the
  default profile, which is not always the one you expect.
- **Init scripts outlive the session.** `Page.addScriptToEvaluateOnNewDocument`
  registers on the *target*, not on the CDP session: the script keeps running
  after that session is detached, and again on every later navigation, for the
  whole life of the tab. Running several exports against one tab therefore
  stacks hooks on it, and a hook that merely asks "already installed?" lets the
  **oldest** one win. That is how an export reported 35 timeline entries and 0
  accounts. The hook carries a version number and takes over instead of bailing
  out; bump `VER` when its parsing changes. A brand-new tab is the clean slate.
- **`Page.enable` first.** Without it, `addScriptToEvaluateOnNewDocument` is
  accepted but never executed.
- **Auto-attach events.** Chrome emits `Target.attachedToTarget` for pages it
  attaches by itself. Those session ids must not overwrite the session the
  client attached explicitly.
- **`/json/*` is gone.** Playwright's `connect_over_cdp("http://127.0.0.1:9222")`
  fails; it needs the `ws://` URL from `DevToolsActivePort`.
