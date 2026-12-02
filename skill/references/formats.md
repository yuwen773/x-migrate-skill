# File formats

## Following export (JSON)

What `xm.py export following` writes:

```json
{
  "format": "x-migrate-following",
  "version": 1,
  "source": "liangyuwen996",
  "exportedAt": "2026-12-01T12:00:00Z",
  "count": 31,
  "users": [
    {
      "order": 1,
      "username": "alpha_account",
      "name": "Falitata",
      "id": "1788860050087530496",
      "followers": 17213,
      "verified": true,
      "protected": false
    }
  ]
}
```

Only `username` is required by the importer.

`users` is in **timeline order** - the order X serves the following list, which
is newest follow first. The order is data, not an accident: do not re-sort it
by follower count.

## Bookmark export (CSV)

What `xm.py export bookmarks` writes:

```csv
saved_order,id,url,created,author_username,author_name,text
1,2127354445839417563,https://x.com/EthanWanderss/status/2127354445839417563,2026-11-30T10:49:58.000Z,EthanWanderss,,
```

The importer needs `id` and `url`; `created`, `author_username` and `text` are
kept for reference.

`url` is the permalink `https://x.com/<author>/status/<id>`. It is what the
importer navigates to, so a row without an author cannot be bookmarked - the
export prints a warning when that happens.

## Accepted input formats

`import follow` and `import bookmark` also accept the **Twitter Mark**
extension exports, which are the easiest way to get a list without running an
export at all:

| File | Shape | Notes |
|---|---|---|
| `twitter-mark-following-*.json` | `{format, version, list, exportedAt, count, users:[{username, name, ...}]}` | `relationship` distinguishes `you_follow` from `followers` - only `you_follow` rows are imported |
| `twitter-mark-following-*.csv` | `order,user_id,username,name,profile_url,relationship,you_follow,follows_you,...` | same filter; `you_follow == true` |
| `twitter-mark-bookmark-*.csv` | `saved_order,id,url,created,author_username,author_name,text,type,...` | `id` + `url` are what the importer reads |

A plain list of handles in a JSON array also works for `import follow`.

The `you_follow` filter is the important part. A Twitter Mark "followers"
export lists accounts *you do not* follow; importing it as-is would make you
follow back everyone who followed you. Any record that carries `youFollow`,
`you_follow` or `relationship` is checked before it is imported; records
without those fields (our own format) are imported as they are.

Beware when reading the Twitter Mark CSV by hand: the description column can
contain newlines, so the file has far more lines than it has rows. Count rows
with a CSV parser, not with `wc -l`.

## Progress files

`~/.x-migrate/progress/follow_progress.json` and `bookmark_progress.json`:
one entry per handle or tweet id with a status.

| Status | Meaning |
|---|---|
| `followed` / `bookmarked` | The action was confirmed on the destination account. |
| `already_following` / `already_bookmarked` | The destination already had it. |
| `requested` | Protected account: a follow request was sent. |
| `unavailable` / `gone` | The account or tweet no longer exists. |
| `error` | Transient - retried on the next run. Often not a real failure: read it back with `verify` before re-clicking. |
| `rate_limited` | Stopped by the limit; resume later. |

`--progress <name-or-path>` points an import at a different progress file, so
two destinations (or two accounts) never share state. Pass an absolute path to
keep a run's history outside `~/.x-migrate/progress/`.

`--limit N` caps **how many pending items this run handles**, not how far into
the file it reads. It is the tool for probing after a rate limit: `--limit 2`
takes two, and if they go through the limit has lifted. Capping the raw file
instead would re-read the top of the list - which, on a resumed run, is exactly
the part that is already done.

```bash
python scripts/xm.py import follow --file following.json --dry-run \
    --progress "$HOME/.x-migrate/progress/follow_dest_progress.json"
```

`--dry-run` parses the file, reports how many entries are still pending and
prints the first few, without opening Chrome or clicking anything. Use it
before every bulk import.

## The migration report

`xm.py report` turns the progress files into a Markdown report - what was
done, what is still pending, what needs a retry:

```bash
python scripts/xm.py report --following following.json --bookmarks bookmarks.csv \
    --progress-follow follow_dest_progress.json --progress-bookmark bookmark_progress.json \
    --source source_user --dest dest_user --out report.md
```

It is offline: no browser, no network. Useful after an interrupted run, and
useful as the artifact the user keeps afterwards.
