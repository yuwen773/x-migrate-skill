# x-migrate

Move X (Twitter) follows and bookmarks between accounts by driving the browser
you already signed in to. No second browser, no password, no third-party
service.

## Install

```bash
bash install.sh                 # Linux / macOS / Git Bash on Windows
# or copy manually:
#   cp -r skill ~/.claude/skills/x-migrate
```

Requirements: Python 3.8+ (standard library only), Node 22+, Chrome 136+.
Open `chrome://inspect/#remote-debugging` in Chrome and tick "Allow remote
debugging for this browser instance" - the first connection asks you to click
"Allow".

## Where things live

| Path | What |
|---|---|
| `~/.claude/skills/x-migrate/` | the installed skill |
| `~/.x-migrate/progress/` | resumable progress, one file per account pair and action |
| `~/.x-migrate/work/` | exports, reports, diagnostics |

State stays out of this repository on purpose: a progress file lists the
accounts you follow and the bookmarks you saved.

## Commands

```bash
python scripts/xm.py profiles
python scripts/xm.py export following  --account @user --out following.json
python scripts/xm.py export bookmarks --account @user --out bookmarks.csv
python scripts/xm.py import follow   --account @user --file following.json --dry-run
python scripts/xm.py import bookmark --account @user --file bookmarks.csv  --dry-run
python scripts/xm.py import follow   --account @user --file following.json
python scripts/xm.py import bookmark --account @user --file bookmarks.csv
python scripts/xm.py report --following following.json --bookmarks bookmarks.csv --out report.md
python scripts/xm.py verify  --following following.json --bookmarks bookmarks.csv --sample 12
```

## Tests

```bash
cd skill && node scripts/test-hook.mjs
```

## Docs

- `skill/references/setup.md` - Chrome, proxies, profiles, and the CDP traps
- `skill/references/rate-limits.md` - what X actually limits, and the pacing
- `skill/references/formats.md` - input/output formats and ledger states

## License

MIT
