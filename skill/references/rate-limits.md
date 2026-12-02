# Rate limits and account safety

## What X actually enforces

Follows are the dangerous one. The commonly quoted "400 follows/day" is a
daily ceiling, not a safe rate: X also throttles bursts.

Observed in practice (August-November 2026, one account, X.com):

| Action | Result |
|---|---|
| Follow, 5-20s delay between attempts | Cut off after **16 follows in ~6.5 minutes** |
| Follow, 60s delay, first run of the day | No limit reached |
| Follow, 60s delay, ~16 already followed that day | Cut off after **~6 more**, about 5 hours later |
| Bookmark, 2-5s apart, ~240 already saved that day | Cut off on the **next one** |

The last two rows are the point: **the gap between actions is not the only
thing X counts.** A quota that was already spent earlier in the day trips on a
much smaller batch even at a 60s pace. Breadth of experience over one long
session is a bad teacher - what looks like "60s is safe" is really "60s is safe
until the daily quota runs out". Plan for a few dozen follows per day, not a few
hundred.

The follow run that hit the first limit: attempt 1 at 22:26:36, attempt 16 at
22:32:59, first failure at 22:33:22, four failures in a row after that. The
effective gap was ~24s, not the 5-20s the delay asked for - the page load
between two attempts adds another ~10s. **Effective gap is what X counts**, so
a `--delay 60` really means roughly a minute and a bit.

The follow rate-limit message is:

> Sorry, you are rate limited. Please wait a few moments then try again.

It appears as a toast in the page and **disappears after ~5 seconds**. The
follow button keeps its old state, so a naive check after the action settles
sees nothing wrong and files the failure as "error". Read the toast *while it
is visible* - `xm.py` samples the alert text during the confirmation loop.

Bookmarks are a separate bucket and are much looser. They also notify nobody,
so they carry less reputation risk than follows.

## Pacing

| Situation | `--delay` |
|---|---|
| Fresh account, small list | 60 (the default for follows) |
| Account already hit a limit today | wait an hour, then 120+ |
| Anything after ~20 follows in a day | 120+, or stop for the day |
| Bookmarks | leave the default (5-20s) |

`--delay` is the typical gap in seconds; actual gaps vary by ±20%.

Add jitter (already built in). Even spacing looks automated.

The default for `import follow` is **60 seconds**, not the 5-20s that feels
natural to write. That default is the difference between finishing the list
and getting the account throttled.

## Rules

1. **One action type at a time per account.** Do not import follows and
   bookmarks simultaneously.
2. **Stop on the first rate limit.** `xm.py` exits with code 2 and saves
   progress. Do not wrap it in a tight retry loop; a *spaced* resume is fine -
   wait tens of minutes, then take a small batch of 2-3 and see whether it
   goes through.
3. **Do not lower `--delay` to "finish faster".** A limit usually costs more
   time than the remaining work.
4. **Confirm the count with the user before a large import.** Over a few
   hundred follows is where accounts get restricted.
5. **Resume, do not restart.** Progress is per action in
   `~/.x-migrate/progress/`. Re-running the same command continues.
6. **Watch for account-level warnings.** "This account can't follow more people
   right now", "Your account is locked", or a login prompt on the profile page
   means something stricter than a rate limit. Stop and tell the user.

## Signals to watch

| Signal | Meaning |
|---|---|
| Toast "you are rate limited" | Burst or daily limit. Wait, then resume slower. |
| Toast "This account can't follow" | Daily cap or account restriction. |
| Follow button never changes state | Usually the rate limit toast already faded. Check alerts, not the button. |
| Action reported `error`, but the button reads `Following` later | Not a failure - the label lags the write. `verify` reads the true state back. |
| Page shows a login prompt | Session expired; the user must log in again. |
| `EGO`-style CDP timeouts on every command | The tab's renderer is frozen (occluded window) - `Page.bringToFront`. Not a rate limit. |

## Recovery

1. Stop the job (Ctrl+C is safe; progress is written after every action).
2. Wait. An hour is a reasonable minimum after a follow limit.
3. Re-run the same command with a larger `--delay`.
4. If it limits again after only a few follows, the account itself may be
   restricted - report that to the user instead of retrying.
