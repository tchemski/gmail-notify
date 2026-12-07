# gmail-notify

A small personal utility that shows the unread Gmail count in the Waybar panel
on a Sway/Linux desktop, with a local desktop notification when new mail
arrives.

It runs entirely locally: it connects to Gmail over IMAP using OAuth 2.0
(credentials granted by the account owner), reads only the unread count, and
stores the OAuth token on the same machine (`~/.config/gmail-notify/`).

- No data collection, no analytics, no third parties.
- Email contents are never read, copied or transmitted.

## Installation

See [INSTALL.md](INSTALL.md) for the full setup: OAuth client in Google Cloud,
the Waybar module, styling and troubleshooting.

## Pages

This repository also hosts the app's public pages via GitHub Pages:

- Home: https://tchemski.github.io/gmail-notify/
- Privacy policy: https://tchemski.github.io/gmail-notify/privacy.html
- Terms of use: https://tchemski.github.io/gmail-notify/terms.html

## Scripts

- `scripts/gmail-oauth.py` — one-time OAuth 2.0 authorization (loopback flow),
  refreshes the access token automatically.
- `scripts/gmail-check.py` — IMAP check for Waybar (also supports an app
  password via `~/.config/gmail-notify/credentials`).
- `scripts/gmail-mark-read.py` — bulk-mark messages as read over IMAP
  (dry-run by default, `--yes` to apply).

Requires Python 3 (standard library only) and a Nerd Font for the icon.

## Contact

Open an issue: https://github.com/tchemski/gmail-notify/issues
