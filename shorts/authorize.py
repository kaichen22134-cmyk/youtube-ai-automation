"""One-time desktop OAuth consent. Run locally, never in CI."""

import argparse
import base64
from getpass import GetPassWarning, getpass
import hashlib
from http.server import BaseHTTPRequestHandler, HTTPServer
import os
from pathlib import Path
import re
import secrets
import sys
from tempfile import mkdtemp
import time
from urllib.parse import parse_qs, urlencode, urlsplit
import warnings
import webbrowser

from .youtube import ANALYTICS_SCOPE, APIError, SCOPES, TOKEN, request


AUTHORIZE = "https://accounts.google.com/o/oauth2/v2/auth"


def authorization_url(client_id, redirect, state, verifier, scopes=SCOPES):
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return AUTHORIZE + "?" + urlencode({
        "client_id": client_id, "redirect_uri": redirect, "response_type": "code",
        "scope": " ".join(scopes), "access_type": "offline", "prompt": "consent",
        "state": state, "code_challenge": challenge, "code_challenge_method": "S256",
    })


def wait_for_consent(client_id, timeout=300, browser=None, scopes=SCOPES):
    state = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(48)
    result = {}

    class Callback(BaseHTTPRequestHandler):
        def log_message(self, *args):
            # The callback query contains an authorization code.
            pass

        def setup(self):
            self.request.settimeout(2)
            super().setup()

        def do_GET(self):
            target = urlsplit(self.path)
            query = parse_qs(target.query)
            code = query.get("code", [])
            states = query.get("state", [])
            valid_state = (len(states) == 1 and states[0].isascii()
                           and secrets.compare_digest(states[0], state))
            if self.headers.get("Host") != host or target.path != "/callback" or not valid_state:
                status, message = 400, "Invalid authorization callback."
            elif "error" in query or len(code) != 1:
                result["denied"] = True
                status, message = 400, "Authorization declined. Close this tab."
            else:
                result["code"] = code[0]
                status, message = 200, "Authorization received. Close this tab and return to the terminal."
            self.send_response(status)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.end_headers()
            self.wfile.write(message.encode())

    with HTTPServer(("127.0.0.1", 0), Callback) as server:
        # Avoid HTTPServer's default traceback if a browser closes its connection.
        server.handle_error = lambda *_: None
        host = f"127.0.0.1:{server.server_port}"
        redirect = f"http://{host}/callback"
        open_browser = browser or (lambda url: webbrowser.open(url, new=1))
        if not open_browser(authorization_url(client_id, redirect, state, verifier, scopes)):
            raise APIError("無法開啟瀏覽器，請在有圖形介面的個人電腦重試。")
        deadline = time.monotonic() + timeout
        server.timeout = 0.5
        while not result and time.monotonic() < deadline:
            server.handle_request()
    if "code" not in result:
        raise APIError("授權已取消或逾時，請重新執行。")
    return result["code"], redirect, verifier


def exchange_code(client_id, client_secret, code, redirect, verifier):
    token, _ = request(TOKEN, data=urlencode({
        "client_id": client_id, "client_secret": client_secret, "code": code,
        "redirect_uri": redirect, "code_verifier": verifier, "grant_type": "authorization_code",
    }).encode(), headers={"Content-Type": "application/x-www-form-urlencoded"},
        method="POST", retry=False)
    refresh = token.get("refresh_token")
    if not isinstance(refresh, str) or not refresh or not refresh.isascii() or not refresh.isprintable():
        raise APIError("Google 未回傳可用的 Refresh Token，請重新完成授權。")
    return refresh


def save_token(token, home=None):
    folder = Path(mkdtemp(prefix="youtube-oauth-", dir=home or Path.home()))
    path = folder / "refresh-token.txt"
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="ascii") as stream:
            stream.write(token)
    except OSError:
        path.unlink(missing_ok=True)
        folder.rmdir()
        raise
    return path


def main():
    parser = argparse.ArgumentParser(description="在自己的電腦執行一次 YouTube OAuth 授權。")
    parser.add_argument("--analytics", action="store_true", help="另外授權讀取 YouTube Analytics。")
    args = parser.parse_args()
    if os.environ.get("CI") or os.environ.get("GITHUB_ACTIONS") or not sys.stdin.isatty():
        print("請在個人電腦的互動式終端機執行，避免使用 CI 或雲端終端機。", file=sys.stderr)
        return 1
    try:
        client_id = input("貼上 Desktop app 的 OAuth Client ID：").strip()
        if not re.fullmatch(r"[A-Za-z0-9_-]+\.apps\.googleusercontent\.com", client_id):
            raise APIError("Client ID 格式不符。")
        with warnings.catch_warnings():
            warnings.simplefilter("error", GetPassWarning)
            secret = getpass("貼上 OAuth Client Secret（輸入時不顯示）：").strip()
        if not secret:
            raise APIError("Client Secret 為空。")
        print("請在開啟的 Google 頁面登入並確認 YouTube 頻道。")
        scopes = (*SCOPES, ANALYTICS_SCOPE) if args.analytics else SCOPES
        code, redirect, verifier = wait_for_consent(client_id, scopes=scopes)
        path = save_token(exchange_code(client_id, secret, code, redirect, verifier))
    except APIError as error:
        print(error, file=sys.stderr)
        return 1
    except (OSError, EOFError, KeyboardInterrupt, GetPassWarning, ValueError):
        print("無法完成本機授權或儲存，請從可隱藏輸入的互動式終端機重試。", file=sys.stderr)
        return 1
    print(f"授權完成。請用本機文字編輯器開啟此檔，複製到 GitHub Secrets 後刪除：\n{path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
