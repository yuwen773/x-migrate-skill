# Changelog

All notable changes to this skill. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Fixed - every one of these was silent

- **A JSON input file crashed the importer.** Other exporters spell the handle
  `screen_name` or `handle`; the importer only understood `username` and raised
  a KeyError on a file that looked perfectly reasonable. The handle is
  normalised now.
- **A `relationship` object was read as "not following".** Records of that
  shape were dropped from the import, so accounts that should have been
  followed were skipped in silence.
- **One of X's own "cannot be bookmarked" messages never matched.** The pattern
  escaped its dot twice, which in the browser means a literal backslash, so
  `Hmm...this page` slipped through. The pattern now lives in one constant,
  shared by the browser code and the tests, so the two cannot drift.
- **The export hook captured 0 accounts while the page plainly loaded them.**
  Scripts registered with `Page.addScriptToEvaluateOnNewDocument` live as long
  as the tab does, so a hook left behind by an earlier buggy export ran first
  and claimed the "already installed" flag. The hook now carries a version and
  takes over instead of deferring. A real run went from 0 to 31 accounts, and
  the 31 matched another tool's export exactly, in the same order.
- **A tweet page that had not painted was recorded as "gone".** 31 of 39
  bookmarks marked "deleted" were alive and had never been saved, and the
  verdict was permanent. Only X's own wording now marks something unavailable;
  everything else stays retryable.
- **A successful click was recorded as a failure.** The button label and the
  bookmark icon lag behind the write, so 3 follows and 18 bookmarks were logged
  as errors when every one had gone through. Both importers now reload the
  page and read the stored state before calling something an error.
- **An account was recorded as "unavailable" because its page was slow.** That
  verdict is permanent and silently drops a real follow.
- **`--limit N` capped the raw file, not the pending list.** On a resumed run
  the first N entries are the ones already done, so a limited run did nothing.
- **`verify` listed every account as "not following"** because the label was
  split on "@" without trimming, leaving a trailing space in the key.

### Changed

- Rate limits are documented as a **daily budget**, not only a gap between
  actions: a 60s pace still trips once the day's quota is spent.
- A rate limit now exits with code 2 and says to wait and to use a *longer*
  delay. The old message suggested shortening it, which is exactly wrong.
- `report` shows X's own sentence for the items it could not act on
  ("from a suspended account", "limits who can view their posts").
- The capture hook is documented as tied to the **target**, not the CDP
  session - the previous note had it backwards.

### Added

- `node scripts/test-hook.mjs` - 24 checks against recorded payload shapes,
  including one for "an older hook already claimed the page".
- `verify` re-reads the destination account without writing anything, so a
  ledger full of errors can be checked without re-clicking.

### Repository

- CI runs Python 3.8 on `ubuntu-22.04`: `ubuntu-latest` is Ubuntu 26.04 now and
  its tool cache no longer carries 3.8.
- The payload moved from `skill/` to `skills/x-migrate/`. That is the layout
  `skills.sh` and `npx skills` scan, so the one-line install and the badge
  both work on the standard path instead of relying on a fallback.
- The skill now lives in its own repository: `skill/` is the installable
  payload, the repository root carries the README, license, changelog and the
  Claude Code plugin manifest.
- `tests/test_cli_offline.py` - 22 offline checks for the importer's
  decisions. No browser, no network, no account; they run in CI.
- `scripts/build_skill.py` - validates the skill and builds the `.skill`
  package. Self-contained: CI does not depend on a tool in someone's home
  directory.
- `.github/workflows/ci.yml` - Ubuntu and Windows, Python 3.8 and 3.12, Node 22.
- `tests/check-no-secrets.sh` - fails the build on credential-shaped strings,
  tracked migration state, or Chrome profile material.
- `examples/` - a replay of a real migration and a reproducible demo that
  needs no account.
- `install.ps1` alongside `install.sh`; Windows is where this was built.
- `examples/demo.gif` - the hero demo, recorded from the real demo output.
  `examples/demo.tape` (vhs) and `examples/record-demo-gif.py` (Pillow) both
  re-record it; neither needs an account.
- The skill is listed on skills.sh: `skills.sh/yuwen773/x-migrate-skill`.
- The README carries a skills.sh badge and a `npx skills add` one-liner next
  to the clone-and-install path.
- `tests/check-no-secrets.sh` now checks every `@handle` and `x.com/<handle>`
  in the tracked files against an allowlist of placeholders, and rejects
  numbers long enough to be real tweet ids. Nine real handles and two real
  tweet ids had survived the earlier masking in `references/` and
  `examples/real-run.md`; they are now placeholders.

## [0.1.0] - 2026-12-02

See [RELEASE-NOTES.md](RELEASE-NOTES.md) for the story behind this release.

- First working version: export following and bookmarks, import follows and
  bookmarks with resumable progress, rate-limit-safe pacing, multi-profile
  Chrome support.
