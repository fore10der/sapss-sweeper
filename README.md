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

## First run and later runs

The first run on a machine asks for:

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

After a successful login the authorization is saved in a private session file
on the machine running the CLI. Later runs reuse it and ask only for the chat
and search query: no Telegram login code or two-factor password is requested
again. The CLI does not need to stay running between uses.

## Stored session

- Default location: `~/.local/share/sapss-sweeper/sapss-sweeper.session`.
  `$XDG_DATA_HOME` is honoured when set, and `SAPSS_SWEEPER_DATA_DIR` overrides
  the whole directory.
- The directory is mode `700`; the session file and its SQLite side files are
  mode `600`.
- The session is outside this repository and is ignored by git. It contains an
  auth key: never copy it to an SSH client or another machine.
- There is no daemon or keepalive process; the session is loaded when the CLI
  starts and saved when it stops.
- Telegram can revoke or expire the authorization at any time (for example,
  "Log out of all devices"). The tool detects that, removes the unusable
  session, explains that a new login is required, and asks for the API
  credentials and login steps again.
- To force a new login or switch accounts, delete the directory and run again:
  `rm -rf ~/.local/share/sapss-sweeper` (or the path in
  `SAPSS_SWEEPER_DATA_DIR`).

## Running on a server over SSH

Run the CLI on the server; the session is created and reused there, not on the
client:

```sh
ssh server
cd /path/to/sapss-sweeper
. .venv/bin/activate
sapss-sweeper
```

Or run it as a single command with a remote terminal:

```sh
ssh -t server 'cd /path/to/sapss-sweeper && .venv/bin/sapss-sweeper'
```

`-t` gives the remote process a terminal, which the hidden prompts need. The
SSH client only displays the terminal; it does not need a session file.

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
exact remaining totals instead of hanging. Permission loss, a revoked or
expired saved session, and network failures are reported with the concrete
next action. A revoked session is removed and can be replaced by logging in
again; no traceback is ever dumped at the user.

## Secrets

- `API_HASH`, session strings, login codes and the 2FA password are prompted
  via `getpass` and never echoed.
- The Telegram session is stored in a private file on the machine running the
  CLI: directory `700`, session files `600`, outside the repository. It is
  never printed or exported.
- `API_HASH`, phone numbers and session strings are redacted from program
  output, including error lines.
- `.gitignore` already covers `*.session*`, `.env*`, and credential files.

Deleting messages is irreversible. Run it on a test query first if you are
unsure what a search term matches in a busy chat.
