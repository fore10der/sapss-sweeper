# sapss-sweeper

Interactive command-line tool for Telegram: search a group, supergroup or
channel with Telegram's **native** message search, review what this account is
actually allowed to delete, and delete the confirmed set in supported batches.

Search results are exactly what Telegram returns - the tool never filters,
re-ranks or re-interprets them. Deletion eligibility is decided by Telegram
permissions, never guessed.

## Requirements

- Python 3.10+
- Your own Telegram **API credentials** from <https://my.telegram.org>
  (`Api_id` + `api_hash`). Bot tokens do not work: message search and
  historical deletion are user-API features.

## Install and run

```sh
python -m venv .venv && source .venv/bin/activate
pip install .            # optional speedup: pip install '.[crypto]'
python -m sapss_sweeper  # or: sapss-sweeper
```

## What it asks for, on every run

1. **API_ID** - digits only, visible.
2. **API_HASH** - 32 hex characters, entered hidden (getpass).
3. **Session string** (optional, hidden) - Pyrogram-compatible
   (`StringSession.export_string()`). Empty answer falls back to the full
   interactive login: phone number, confirmation code (hidden), and two-factor
   password (hidden) if your account uses one.
4. **Chat identifier** - one of:
   - numeric ID, including the `-100…` form used for supergroups/channels,
   - `@username` of a public group/channel,
   - `t.me/<username>` link.
   `q` quits. Only basic groups, supergroups and channels are accepted; private
   chats, bots and inaccessible or unknown targets are rejected with an
   actionable message and re-asked.
5. **Search query** - passed verbatim to Telegram's native search (`messages.
   search`). Empty query is rejected; `c` changes the chat.

## Deletion rules

For each native-search result set:

| Your role in the chat | What gets deleted |
| --- | --- |
| Owner, or admin **with** "Delete messages" permission | every matching message |
| Admin **without** that permission, member, or unknown | only messages authored by your own account; channel-attributed posts are skipped |

- The tool always counts first: `Found N matching message(s)` and the
  deletable count are shown as separate numbers (`Deletable by this account:
  12 of 40 (28 are not).`).
- Nothing deletable? It explains why and never shows a destructive prompt.
- Deletion requires an explicit `yes` (or `y`) - the prompt names the exact
  count and "anything else cancels". An empty answer, `no`, or Ctrl-D deletes
  nothing.
- Deletions run in batches of 100 (the protocol maximum) and the final report
  states deleted / skipped / failed counts, plus why it stopped early if a
  batch failed.

## Errors and rate limits

Flood waits (`FloodWait`, slowmode, …) are honoured automatically up to 10
minutes and the batch is retried once; beyond that the tool stops with the
exact remaining totals instead of hanging. Permission loss, invalid session,
and network failures are reported with the concrete next action and keep the
session alive where possible. No traceback is ever dumped at the user.

## Secrets

- `API_HASH`, session strings, login codes and the 2FA password are prompted
  via `getpass` and never echoed.
- The session is held in memory only (`in_memory=True`): a run leaves no
  session file on disk.
- Any credential that was ever entered is redacted from all program output,
  including error lines.
- `.gitignore` already covers `*.session*`, `.env*`, and credential files.

Deleting messages is irreversible. Run it on a test query first if you are
unsure what a search term matches in a busy chat.
