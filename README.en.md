<sub>🌐 <a href="README.md"><b>中文</b></a> · <b>English</b></sub>

<div align="center">

# x-migrate

> *「You switched accounts. Your follows and bookmarks did not come with you — and they were only ever a few dozen clicks away.»*

[![Claude Code](https://img.shields.io/badge/Claude%20Code-skill-purple.svg)](https://claude.com/code)
[![skills.sh](https://skills.sh/b/yuwen773/x-migrate-skill)](https://skills.sh/yuwen773/x-migrate-skill)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.8%2B-blue.svg)](https://www.python.org/)
[![Node](https://img.shields.io/badge/node-22%2B-green.svg)](https://nodejs.org/)
[![Platform](https://img.shields.io/badge/tested_on-Windows%2011-lightgrey.svg)](https://learn.microsoft.com/windows/)

**Move follows and bookmarks between X accounts through the browser you already signed in to — slow enough not to get rate limited, resumable when it breaks, and every single action re-read back afterwards.**

[What it solves](#what-it-solves) · [Example](#example) · [Quick start](#quick-start) · [Triggers](#triggers) · [How it differs](#how-it-differs) · [Safety](#safety) · [Tests](#tests)

</div>

---

<div align="center">

![x-migrate demo](examples/demo.gif)

<sub>Recorded from real output: <code>examples/record-demo-gif.py</code> (no account needed, re-recordable)</sub>

</div>

---

## What it solves

You switched X accounts. The old one holds 296 bookmarks and 31 follows — things you
collected one day at a time. None of it follows you automatically.

X's own migration only covers lists, and the free API tier cannot read bookmarks at all.
So the choice is usually: click it all by hand, or hand your password to a third party.

x-migrate takes a different route: **it never touches your password, never opens a second
browser, and never talks to a third-party service.** It drives the Chrome you are already
signed in to — same profile, same cookies, same trust — and clicks the real UI, one item
at a time.

Slow on purpose. X throttles bulk writes; the default 60-second pace is what keeps the
account alive long enough to finish.

And there is a subtler failure that most tools get wrong: **they record "it failed" as
"it worked", and "the page had not loaded" as "the content is gone".** On one real
migration those two mistakes nearly erased 31 live bookmarks and 2 followable accounts,
silently, with no error anywhere.

So every write is re-read from the page once it settles. The server state decides, not
the animation.

---

## Example

<div align="center">

```
$ node examples/demo-hook.mjs
[hook] captured 5 accounts from 5 timeline entries
[hook] endpoints seen: Following
[hook]   @alpha_account      followers=17224   verified=true protected=false
...

$ python scripts/xm.py import follow --file following.json --progress progress.json --limit 2 --dry-run
[xm] 5 accounts in file, 2 pending this run
[xm] dry run - nothing was clicked. First 10: @gamma, @delta
```

</div>

<sub>Real output, reproducible offline: `bash examples/record-demo.sh`.
The full replay of a real migration is in
[examples/real-run.md](examples/real-run.md).</sub>

---

## Quick start

```bash
npx skills add yuwen773/x-migrate-skill
```

Or install from source (if you want to change the code):

```bash
git clone https://github.com/yuwen773/x-migrate-skill.git
cd x-migrate
bash install.sh                  # Windows: powershell -ExecutionPolicy Bypass -File install.ps1
```

Then say this to your agent:

```text
Use x-migrate to move the follows and bookmarks from @source_account to @dest_account
```

Requirements: Python 3.8+ (standard library only), Node 22+, Chrome 136+. Turn on
`chrome://inspect/#remote-debugging` in Chrome and tick "Allow remote debugging" —
the first connection asks you to click **Allow**, and Chrome allows only one debugging
connection at a time.

```bash
cd ~/.claude/skills/x-migrate
python scripts/xm.py profiles
python scripts/xm.py export following  --account @source_user --out following.json
python scripts/xm.py export bookmarks --account @source_user --out bookmarks.csv
python scripts/xm.py import follow   --file following.json --dry-run
python scripts/xm.py import follow   --account @dest_user --file following.json
python scripts/xm.py report --following following.json --bookmarks bookmarks.csv --out report.md
python scripts/xm.py verify  --following following.json --bookmarks bookmarks.csv --sample 12
```

---

## Triggers

- migrate X / Twitter follows to a new account
- export my bookmarks
- back up my X bookmarks
- move this account's follows to that account
- twitter backup / export twitter bookmarks

---

## How it differs

| | x-migrate | Twitter Mark | Circleboom | Official API |
|---|---|---|---|---|
| Moves follows from A to B | ✅ | ❌ read-only sync | ⚠️ export then do it by hand | ❌ |
| Bookmarks both ways | ✅ | ✅ | ❌ | not on the free tier |
| Needs a third-party account | ❌ | ❌ | ❌ but needs OAuth | ✅ |
| Re-login | ❌ | ❌ | — | — |
| Rate-limit handling on writes | ✅ stops, saves, resumes | — | — | — |
| Results re-read afterwards | ✅ `verify` | — | — | — |
| Open source | ✅ MIT | closed source | closed source | — |

The one that matters: **it never records a failure as a success, and never records a
bookmark it could have made as "gone".** On a real run, the old logic retired 31 live
bookmarks as "deleted", 18 saved bookmarks as "failed", and 2 followable accounts as
"unavailable" — all silently. See [examples/real-run.md](examples/real-run.md).

---

## Safety

- **Never your password.** It drives the browser you already signed in to.
- **Never a third-party service.** Everything goes through a local bridge on
  `127.0.0.1`. Nothing is uploaded.
- **Never a copy of your Chrome profile.** The state directory holds a ledger and
  your exports, nothing else.
- **Never lists, DMs, likes or posts.** Follows and bookmarks only.
- **Never pushes through a rate limit.** It stops, saves, and tells you when to come back.

It does write to your account: follows and bookmarks are public or semi-public, and X
forbids bulk automation. The default pace is deliberately slow.

Bookmarks are private — once they live in the second account, that account's followers
can see the copy.

---

## File layout

```
x-migrate/
├── skills/x-migrate/          ← what gets installed into ~/.claude/skills/x-migrate/
│   │                           (the layout skills.sh and npx skills expect)
│   ├── SKILL.md               ← the agent-facing instructions (triggers live here)
│   ├── scripts/               ← xm.py CLI, cdp.py client, cdp-bridge.mjs, test-hook.mjs
│   └── references/            ← setup.md, rate-limits.md, formats.md
├── tests/                     ← offline regression tests and a secret scan
├── examples/                  ← the hero GIF, its recording scripts, a real migration replay
├── scripts/build_skill.py     ← validate and package
└── .github/workflows/ci.yml
```

State lives outside the repository, so your real account data is never pushed:

```
~/.x-migrate/
├── progress/   ← one ledger per account pair and action
└── work/       ← exports, reports, diagnostics
```

---

## Tests

```bash
node skills/x-migrate/scripts/test-hook.mjs    # 24 checks: the export hook
python tests/test_cli_offline.py    # 22 checks: the importer's decisions
python scripts/build_skill.py       # validate + package
bash tests/check-no-secrets.sh      # credential and account-data scan
python examples/record-demo-gif.py  # re-record the hero GIF (needs Pillow)
```

The importer has no automated tests (that would need a real account), so it is checked
by `verify`, which re-opens the destination's pages and reads the real state back.

---

## Troubleshooting

**Commands hang with no error.** Chrome freezes renderers of occluded or background
windows, and a frozen renderer never answers `Runtime.evaluate`. Fix:
`Page.bringToFront` on the tab — `cdp.wake()` does this before every navigation.

**Only one profile works.** Chrome refuses `Target.createTarget` for a non-default
profile ("Failed to find browser context"). Reuse an existing x.com tab there — the
tool does this automatically and restores the page afterwards.

**An export comes back empty.** Run `node skills/x-migrate/scripts/test-hook.mjs` first. If it
passes, the parsing is fine and the problem is installation: hooks registered with
`Page.addScriptToEvaluateOnNewDocument` live as long as the tab does, so the hook
carries a version and takes over from any older one left behind.

**Nothing connects at all.** Another debugging client (Playwright, a `cdp-proxy`) holds
Chrome's single debugging connection slot.

---

## Credits

- [obra/superpowers](https://github.com/obra/superpowers) — README structure
- [mattpocock/skills](https://github.com/mattpocock/skills) — badges, "30-second setup"
- [daymade/claude-code-skills](https://github.com/daymade/claude-code-skills) — badge block, bilingual READMEs, secret scanning
- [CharlesXu-HQ/cdp-browser-access](https://github.com/CharlesXu-HQ/cdp-browser-access) — browser discovery across profiles
- [vladkens/twscrape](https://github.com/vladkens/twscrape) — modelling "rate limited" and "account suspended" as different states

---

## License

[MIT](LICENSE)

---

<div align="center">

*Quietly move the thing through the browser you already trust.*

</div>
