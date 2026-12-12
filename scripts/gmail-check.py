#!/usr/bin/env python3
"""Gmail unread checker — модуль Waybar (непрерывный процесс).

Waybar обновляет модуль по каждой строке stdout нашего процесса
(continuous script), не перезапуская его. Проверка почты идёт по
внутреннему таймеру раз в `poll_interval` секунд (из конфига Waybar).
Клик по иконке посылает SIGUSR1: сбрасывает счётчик и печатает 0,
НЕ обращаясь к Gmail и не перезапуская процесс.

Авторизация (выбор по файлам в ~/.config/gmail-notify/):
  1. OAuth2 без 2FA: oauth-token.json (получить: gmail-oauth.py auth)
  2. Пароль приложения (требует 2FA): credentials — EMAIL=/APP_PASSWORD=

Режимы:
  --daemon   непрерывный процесс (используется Waybar)
  --reset    одноразовый сброс (для ручного вызова)
  (без флагов) одноразовая проверка (для ручного вызова)
"""
import imaplib
import json
import os
import re
import signal
import ssl
import subprocess
import sys
import time
from pathlib import Path

CONF = Path.home() / ".config/gmail-notify"
CRED = CONF / "credentials"
OAUTH_TOKEN = CONF / "oauth-token.json"
OAUTH_HELPER = Path.home() / ".config/sway/scripts/gmail-oauth.py"
STATE = Path.home() / ".cache/gmail-notify/last_count"
LAST_CHECK = Path.home() / ".cache/gmail-notify/last_check"
PID_FILE = Path.home() / ".cache/gmail-notify/daemon.pid"
WAYBAR_CONFIG = Path.home() / ".config/waybar/config.jsonc"
IMAP_HOST = "imap.gmail.com"
ICON = "\uf0e0"  #  (Nerd Font: fa-envelope)


def get_interval(default=300):
    """Интервал опроса берём из конфига Waybar — единый источник истины."""
    try:
        src = re.sub(r"^\s*//.*$", "", WAYBAR_CONFIG.read_text(), flags=re.M)
        cfg = json.loads(src)
        return int(cfg.get("custom/gmail", {}).get("poll_interval", default))
    except Exception:
        return default


INTERVAL = get_interval()

# Какие вкладки-категории Gmail считать (запросы Gmail-поиска).
# «Несортированные» = primary, «Оповещения» = updates.
TARGETS = [
    ("Несортированные", "category:primary is:unread in:inbox"),
    ("Оповещения", "category:updates is:unread in:inbox"),
]


def out(text, tooltip, cls="normal"):
    print(json.dumps({"text": text, "tooltip": tooltip, "class": cls}), flush=True)


def read_int(path):
    try:
        return int(path.read_text().strip())
    except (OSError, ValueError):
        return 0


def dismiss_gmail_notifications():
    """Закрыть в mako только уведомления приложения Gmail."""
    try:
        res = subprocess.run(["makoctl", "list", "-j"], capture_output=True, text=True)
        for note in json.loads(res.stdout or "[]"):
            if note.get("app_name") == "Gmail":
                subprocess.run(["makoctl", "dismiss", "-n", str(note["id"])], check=False)
    except Exception:
        pass


def load_creds():
    email = password = None
    for line in CRED.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        if key.strip() == "EMAIL":
            email = val.strip()
        elif key.strip() == "APP_PASSWORD":
            password = val.strip().replace(" ", "")
    return email, password


def oauth_login(imap):
    tok = json.loads(OAUTH_TOKEN.read_text())
    res = subprocess.run([str(OAUTH_HELPER), "token"], capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(res.stderr.strip() or "не удалось обновить OAuth-токен")
    auth = f"user={tok.get('email')}\x01auth=Bearer {res.stdout.strip()}\x01\x01"
    imap.authenticate("XOAUTH2", lambda _: auth.encode())
    return tok.get("email")


def check_once():
    """Один опрос Gmail: считаем, уведомляем о росте, печатаем JSON."""
    if not CRED.exists() and not OAUTH_TOKEN.exists():
        out(ICON, "Gmail: нет авторизации. Запусти gmail-oauth.py auth "
                  "(OAuth, без 2FA) или создай credentials с паролем приложения")
        return

    try:
        with imaplib.IMAP4_SSL(IMAP_HOST, 993,
                              ssl_context=ssl.create_default_context()) as imap:
            if OAUTH_TOKEN.exists():
                email = oauth_login(imap)
            else:
                email, password = load_creds()
                if not email or not password:
                    out(f"{ICON} ?", "Gmail: в credentials не хватает EMAIL или APP_PASSWORD", "error")
                    return
                imap.login(email, password)
            imap.select("INBOX", readonly=True)
            counts = []
            for label, query in TARGETS:
                typ, data = imap.search(None, "X-GM-RAW", f'"{query}"')
                if typ != "OK":
                    raise RuntimeError(f"поиск не удался: {query}")
                counts.append((label, len(data[0].split()) if data and data[0] else 0))
            count = sum(c for _, c in counts)
            breakdown = ", ".join(f"{label}: {c}" for label, c in counts)
    except Exception as exc:
        out(f"{ICON} !", f"Gmail: ошибка: {exc}", "error")
        return

    # Уведомление только при росте числа непрочитанных
    if STATE.exists():
        last = read_int(STATE)
        if count > last:
            subprocess.run(
                ["notify-send", "-a", "Gmail", "-i", "mail-message-new",
                 "Новая почта Gmail", f"Непрочитанных: {count}"],
                check=False,
            )
    STATE.write_text(str(count))
    LAST_CHECK.write_text(str(int(time.time())))

    text = f"{ICON} {count}" if count else ICON
    tooltip = f"Gmail ({email}): {breakdown} — непрочитанных {count}" if count else f"Gmail ({email}): нет новой почты"
    out(text, tooltip, "has-mail" if count else "no-mail")


def reset():
    """Сброс по клику: обнулить, закрыть уведомления, НЕ трогать Gmail."""
    STATE.write_text("0")
    dismiss_gmail_notifications()
    out(ICON, f"Gmail: счётчик сброшен, следующая проверка через ~{INTERVAL // 120} мин", "no-mail")


def daemon():
    # Завершаем предыдущий экземпляр, если Waybar перезапустился вместе с модулем
    if PID_FILE.exists():
        old = read_int(PID_FILE)
        if old and old != os.getpid():
            try:
                os.kill(old, signal.SIGTERM)
            except ProcessLookupError:
                pass
    PID_FILE.parent.mkdir(parents=True, exist_ok=True)
    PID_FILE.write_text(str(os.getpid()))

    state = {"next_check": 0.0}

    def on_reset(_signum, _frame):
        state["next_check"] = time.monotonic() + INTERVAL // 2  # опрос через полинтервала от клика
        reset()

    signal.signal(signal.SIGUSR1, on_reset)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))

    check_once()                                  # стартовое значение
    state["next_check"] = time.monotonic() + INTERVAL
    while True:
        time.sleep(1)
        if time.monotonic() >= state["next_check"]:
            state["next_check"] = time.monotonic() + INTERVAL
            check_once()


if __name__ == "__main__":
    if "--daemon" in sys.argv:
        daemon()
    elif "--reset" in sys.argv:
        reset()
    else:
        check_once()
