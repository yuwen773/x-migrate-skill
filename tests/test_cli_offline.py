#!/usr/bin/env python3
"""Offline regression tests for the parts that used to fail silently.

Nothing here touches a browser, a network, or an account. Every check runs
against a temp directory and the CLI's own code, so it can run in CI and in
a pull request.

    python tests/test_cli_offline.py

The bugs these cover were all invisible in the output of a real migration:

* `--limit N` sliced the raw input file, so a resumed run re-read the accounts
  it had already done and made no progress.
* A Twitter Mark "followers" export was read as a following list, which would
  follow back every follower.
* A tweet page that had not painted was filed as "gone" - 31 live bookmarks
  were retired that way on a real run.
* The pattern that decides "this tweet cannot be bookmarked" had its dot
  escaped twice, so one of X's own messages never matched.
"""

import io
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.join(os.path.dirname(HERE), "skills", "x-migrate")
sys.path.insert(0, os.path.join(SKILL, "scripts"))

import xm  # noqa: E402

FAILURES = []


def check(name, actual, expected):
    a = json.dumps(actual, ensure_ascii=False, sort_keys=True)
    e = json.dumps(expected, ensure_ascii=False, sort_keys=True)
    if a == e:
        print("  ok   %s" % name)
    else:
        FAILURES.append(name)
        print("  FAIL %s\n         expected %s\n         actual   %s" % (name, e, a))


def run_cli(*args):
    """Run the CLI in a subprocess so the tests exercise the real entry point."""
    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"
    proc = subprocess.run(
        [sys.executable, os.path.join(SKILL, "scripts", "xm.py")] + list(args),
        capture_output=True, text=True, encoding="utf-8", env=env)
    return proc.returncode, proc.stdout + proc.stderr


def write_json(path, data):
    with io.open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh)


# --- 1. --limit caps the pending list, not the raw file --------------------

print("import follow --limit")
tmp = tempfile.mkdtemp()
src = os.path.join(tmp, "following.json")
names = ["a", "b", "c", "d", "e"]
write_json(src, {"users": [{"username": n} for n in names]})

prog = os.path.join(tmp, "progress.json")
# The first two are already done - exactly the shape of a resumed run.
write_json(prog, {"a": {"status": "followed"}, "b": {"status": "already_following"}})

code, out = run_cli("import", "follow", "--file", src,
                    "--progress", prog, "--limit", "2", "--dry-run")
check("exit code is 0", code, 0)
check("the two done accounts are skipped", ("@a" in out) or ("@b" in out), False)
check("the pending tail is what gets taken", ("@c" in out) and ("@d" in out), True)
check("the limit applies to pending items", out.count("@"), 2)

code, out = run_cli("import", "follow", "--file", src,
                    "--progress", prog, "--dry-run")
check("without a limit every pending item is listed", out.count("@"), 3)

# --- 2. a followers export is not a following list --------------------------

print("input filtering")
tmp = tempfile.mkdtemp()
path = os.path.join(tmp, "twitter-mark-followers.json")
write_json(path, {"users": [
    {"screen_name": "friend", "you_follow": True},
    {"screen_name": "stranger", "you_follow": False},
    {"screen_name": "legacy", "relationship": {"following": True}},
    {"screen_name": "other", "relationship": {"following": False}},
]})
got = [u["username"] for u in xm.read_following_file(path)]
check("only accounts you follow are kept", got, ["friend", "legacy"])

# Our own export has no such field - nothing is filtered out.
path2 = os.path.join(tmp, "ours.json")
write_json(path2, {"users": [{"username": "x"}, {"username": "y"}]})
got2 = [u["username"] for u in xm.read_following_file(path2)]
check("our own export keeps everything", got2, ["x", "y"])

# --- 3. the ledger and the report ------------------------------------------

print("ledger and report")
tmp = tempfile.mkdtemp()
prog = os.path.join(tmp, "follow.json")
write_json(prog, {
    "a": {"status": "followed"},
    "b": {"status": "already_following"},
    "c": {"status": "unavailable"},
})
src = os.path.join(tmp, "following.json")
write_json(src, {"users": [{"username": n} for n in "abcd"]})

out_md = os.path.join(tmp, "report.md")
code, out = run_cli("report", "--following", src,
                    "--progress-follow", prog, "--out", out_md)
check("report exits cleanly", code, 0)
text = io.open(out_md, encoding="utf-8").read()
check("the report counts the settled accounts", "| followed | 1 |" in text, True)
check("the report counts the pre-existing follows",
      "| already_following | 1 |" in text, True)
check("the report lists the account that needs a look",
      ("@c" in text) and ("unavailable" in text), True)
check("the report says one is still pending", "3 settled, 1 pending" in text, True)

# --- 4. the messages X shows when a tweet cannot be bookmarked -------------

print("unavailable detection")
gone = [
    "This post is from a suspended account.",
    "You're unable to view this post because this account owner limits who can view their posts.",
    "This Post was deleted",
    "Hmm...this page doesn't exist",
    "This post is gone",
]
alive = [
    "To view keyboard shortcuts, press question mark Home Explore Notifications",
    "",
]
for text in gone:
    check("classified as gone: %s" % text[:38],
          bool(xm.BOOKMARK_GONE_RE_SEARCH.search(text)), True)
for text in alive:
    check("not classified as gone: %s" % (text[:38] or "(empty page)"),
          bool(xm.BOOKMARK_GONE_RE_SEARCH.search(text)), False)

# --- 5. progress files stay where they belong ------------------------------

print("progress paths")
name = "x-migrate-selftest-tmp.json"
path = xm.progress_path(name)
check("a bare name lands in the progress directory",
      os.path.dirname(path), xm.PROGRESS_DIR)
try:
    os.remove(path)
except OSError:
    pass
absolute = os.path.join(tempfile.gettempdir(), "abs-progress.json")
check("an absolute path is used as is", xm.progress_path(absolute), absolute)

print()
if FAILURES:
    print("%d check(s) failed" % len(FAILURES))
    sys.exit(1)
print("all checks passed")
