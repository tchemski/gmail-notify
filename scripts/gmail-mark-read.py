#!/usr/bin/env python3
"""Массово отметить письма прочитанными через IMAP (Gmail).

Примеры:
  gmail-mark-read.py --dry-run
      сколько непрочитанных во Входящих
  gmail-mark-read.py --yes
      отметить ВСЕ непрочитанные во Входящих прочитанными
  gmail-mark-read.py --query 'category:updates is:unread in:inbox' --yes
      только вкладка «Оповещения»
  gmail-mark-read.py --mailbox ALL --query 'is:unread' --yes
      всё непрочитанное во всей почте (Все письма)

Без --yes ничего не меняет, только показывает счётчик.
"""
import argparse
import imaplib
import json
import ssl
import subprocess
from pathlib import Path

CONF = Path.home() / ".config/gmail-notify"
CRED = CONF / "credentials"
OAUTH_TOKEN = CONF / "oauth-token.json"
OAUTH_HELPER = Path.home() / ".config/sway/scripts/gmail-oauth.py"
IMAP_HOST = "imap.gmail.com"
CHUNK = 500


def connect():
    imap = imaplib.IMAP4_SSL(IMAP_HOST, 993, ssl_context=ssl.create_default_context())
    if OAUTH_TOKEN.exists():
        tok = json.loads(OAUTH_TOKEN.read_text())
        res = subprocess.run([str(OAUTH_HELPER), "token"], capture_output=True, text=True)
        if res.returncode != 0:
            raise RuntimeError(res.stderr.strip() or "не удалось обновить OAuth-токен")
        auth = f"user={tok.get('email')}\x01auth=Bearer {res.stdout.strip()}\x01\x01"
        imap.authenticate("XOAUTH2", lambda _: auth.encode())
    else:
        email = password = None
        for line in CRED.read_text().splitlines():
            if line.startswith("EMAIL="):
                email = line.split("=", 1)[1].strip()
            elif line.startswith("APP_PASSWORD="):
                password = line.split("=", 1)[1].strip().replace(" ", "")
        imap.login(email, password)
    return imap


def resolve_mailbox(imap, name):
    if name != "ALL":
        return name
    typ, boxes = imap.list()
    for line in boxes:
        raw = line.decode()
        if "\\All" in raw:
            return raw.split(' "/" ')[-1].strip().strip('"')
    raise RuntimeError("не нашёл почтовый ящик «Вся почта»")


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--mailbox", default="INBOX",
                    help="IMAP-ящик (по умолчанию INBOX; ALL = «Вся почта»)")
    ap.add_argument("--query", help="Gmail-поиск вместо всех непрочитанных, например "
                                   "'category:updates is:unread in:inbox'")
    ap.add_argument("--dry-run", action="store_true", help="только показать счётчик")
    ap.add_argument("--yes", action="store_true", help="действительно отметить прочитанными")
    args = ap.parse_args()

    imap = connect()
    try:
        mailbox = resolve_mailbox(imap, args.mailbox)
        imap.select(f'"{mailbox}"', readonly=not args.yes)
        if args.query:
            typ, data = imap.uid("SEARCH", "X-GM-RAW", f'"{args.query}"')
        else:
            typ, data = imap.uid("SEARCH", "UNSEEN")
        if typ != "OK":
            raise RuntimeError(f"поиск не удался: {data}")
        uids = data[0].split() if data and data[0] else []
        print(f"Ящик: {mailbox} | найдено непрочитанных: {len(uids)}")
        if args.dry_run or not args.yes:
            print("Ничего не изменено (добавь --yes, чтобы отметить прочитанными).")
            return
        done = 0
        for i in range(0, len(uids), CHUNK):
            chunk = uids[i:i + CHUNK]
            typ, data = imap.uid("STORE", ",".join(u.decode() for u in chunk),
                                "+FLAGS.SILENT", "(\\Seen)")
            if typ != "OK":
                raise RuntimeError(f"STORE не удался: {data}")
            done += len(chunk)
            print(f"  отмечено: {done}/{len(uids)}")
        print("Готово.")
    finally:
        try:
            imap.logout()
        except Exception:
            pass


if __name__ == "__main__":
    main()
