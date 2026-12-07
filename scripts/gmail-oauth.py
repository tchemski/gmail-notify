#!/usr/bin/env python3
"""OAuth2 (loopback) для Gmail IMAP — без 2FA и пароля приложения.

Берёт OAuth-клиент из ~/.config/gmail-notify/client_secret_*.json
(тип Desktop app из Google Cloud Console).

Один раз настроить:
    ./gmail-oauth.py auth
Скрипт спросит Gmail-адрес, откроет браузер, после согласия сохранит
токен в ~/.config/gmail-notify/oauth-token.json (chmod 600).
gmail-check.py вызывает `gmail-oauth.py token` для получения свежего токена.
"""
import base64
import hashlib
import json
import secrets
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

CONF_DIR = Path.home() / ".config/gmail-notify"
TOKEN_FILE = CONF_DIR / "oauth-token.json"
SCOPE = "https://mail.google.com/"
AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"


def post(url, data):
    req = urllib.request.Request(
        url,
        data=urllib.parse.urlencode(data).encode(),
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    with urllib.request.urlopen(req) as resp:
        return json.load(resp)


def load_client():
    files = sorted(CONF_DIR.glob("client_secret_*.json"))
    if not files:
        sys.exit(f"Нет OAuth-клиента: положи client_secret_*.json в {CONF_DIR}")
    data = json.loads(files[0].read_text())
    client = data.get("installed") or data.get("web")
    if not client:
        sys.exit(f"Не понял формат {files[0]}")
    return client["client_id"], client["client_secret"]


class Handler(BaseHTTPRequestHandler):
    code = None
    error = None

    def do_GET(self):
        query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        if "code" in query:
            Handler.code = query["code"][0]
        elif "error" in query:
            Handler.error = query["error"][0]
        else:
            return  # favicon и прочее
        body = ("<h2>Готово</h2><p>Можно закрыть вкладку и вернуться в терминал.</p>"
                if Handler.code else f"<h2>Отказано</h2><p>{Handler.error}</p>").encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def auth():
    cid, csec = load_client()
    email = input("Gmail address: ").strip()

    verifier = base64.urlsafe_b64encode(secrets.token_bytes(64)).rstrip(b"=").decode()
    challenge = base64.urlsafe_b64encode(
        hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()

    server = HTTPServer(("localhost", 0), Handler)
    server.timeout = 300
    port = server.server_address[1]
    redirect_uri = f"http://localhost:{port}"

    url = AUTH_URL + "?" + urllib.parse.urlencode({
        "client_id": cid,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": SCOPE,
        "access_type": "offline",
        "prompt": "consent",
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    })
    print("Открываю браузер. Если не открылся — зайди сам по ссылке:\n" + url)
    webbrowser.open(url)

    server.handle_request()  # ждём один запрос с кодом (или ошибкой)
    server.server_close()

    if Handler.error:
        sys.exit(f"Авторизация отклонена: {Handler.error}")
    if not Handler.code:
        sys.exit("Код не получен (таймаут?). Попробуй ещё раз.")

    tok = post(TOKEN_URL, {
        "client_id": cid,
        "client_secret": csec,
        "code": Handler.code,
        "code_verifier": verifier,
        "redirect_uri": redirect_uri,
        "grant_type": "authorization_code",
    })
    tok.update({"client_id": cid, "client_secret": csec, "email": email,
                "obtained_at": int(time.time())})
    TOKEN_FILE.write_text(json.dumps(tok, indent=2))
    TOKEN_FILE.chmod(0o600)
    print(f"Готово, токен сохранён: {TOKEN_FILE}")


def access_token():
    tok = json.loads(TOKEN_FILE.read_text())
    fresh_for = int(tok.get("obtained_at", 0)) + int(tok.get("expires_in", 0)) - 120
    if time.time() < fresh_for:
        return tok["access_token"]
    resp = post(TOKEN_URL, {
        "client_id": tok["client_id"],
        "client_secret": tok["client_secret"],
        "refresh_token": tok["refresh_token"],
        "grant_type": "refresh_token",
    })
    tok["access_token"] = resp["access_token"]
    tok["expires_in"] = resp.get("expires_in", 3600)
    tok["obtained_at"] = int(time.time())
    TOKEN_FILE.write_text(json.dumps(tok, indent=2))
    return tok["access_token"]


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "auth":
        auth()
    elif cmd == "token":
        print(access_token())
    else:
        sys.exit("Использование: gmail-oauth.py {auth|token}")
