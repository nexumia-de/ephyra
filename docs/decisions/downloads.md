---
type: Decision Record
title: Downloads for offline use
description: Ephyra's choices for the offline mode - original quality by default with three converted presets, Any Wi-Fi, Smart Downloads off with 3 episodes and a day's delay, downloads kept per server and account, a local file preferred over streaming - and how to reverse each.
tags: [decision, downloads, offline]
generated: { by: claude-code/5.5, at: 2026-12-02T12:00:00Z }
---

# Status

Accepted (2026-11-30), decided by the agent on the owner's delegation
and posted on [issue 41](https://github.com/nexumia-de/ephyra/issues/41#issuecomment-7279158358).
The defaults shared with Nauta are in phosh-toolkit's
[decision](../../../phosh-toolkit/docs/decisions/download-defaults.md).
Behaviour: [downloads](../downloads.md).

# Decisions

| Question | Decision | Reverse by |
|---|---|---|
| Default quality | Original; presets 1080p · 8 Mbit/s, 720p · 4 Mbit/s, 480p · 1.5 Mbit/s. Where the account may not download originals, 720p, said once. | `quality.DEFAULT`, `settings.Account.download_quality` |
| Network | Any Wi-Fi (not metered); Home Network Only and Mobile Data Too in the preferences. | `Account.download_network` |
| Smart Downloads | Off; when on: 3 episodes, watched ones deleted after 1 day, never the series' last finished download, only series the user turned on. | `Account.smart_*`, `smart.DELAYS` |
| Space | Shown in the preferences with Remove All Downloads; no limit by default, 500 MB of the disk always kept. | `Account.download_limit`, the toolkit's `RESERVE` |
| Milestone | M3 – Offline viewing, after M2, holding #42–#45. | Move the issues |

# Ephyra-only choices

- **A downloaded file plays from the phone also online.** It saves data
  and the server's work; progress is still reported to the server.
- **Downloads are kept per server and account** (a directory per server
  id and user id): after signing in to another server or as another
  user nothing of the first one is shown, sent
  or deleted.
- **One index file plus `item.json` per item** instead of one folder
  database: the index is rewritten atomically on every change and stays
  small because metadata lives in the item folders.
- **The queue and the index are separate.** The engine's queue is only
  progress; the index is intent, and the queue is rebuilt from it after
  a restart or an Undo.
- **Removing acts at once, deleting waits for the Undo toast**; files of
  a removal the app was closed in the middle of are removed at the next
  start.
- **Picture subtitles are not offered offline** (no SRT exists for
  them); only text subtitles are downloaded.
- **Offline, the next episode is offered only if it is downloaded**;
  otherwise a toast says so.
- **Conflict rule for watched state: newer wins per item**, by the
  server's `LastPlayedDate` against the time the entry happened.
