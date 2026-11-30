from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import Request, urlopen

from shorts import authorize, youtube


class AuthorizeTests(unittest.TestCase):
    def test_callback_rejects_invalid_state_path_and_host_without_logging_code(self):
        statuses = []
        visitors = []

        def browser(url):
            query = parse_qs(urlsplit(url).query)
            redirect = query["redirect_uri"][0]
            state = query["state"][0]
            self.assertEqual(query["code_challenge_method"], ["S256"])
            self.assertEqual(query["scope"], [" ".join(youtube.SCOPES)])

            def visit():
                for endpoint, host, supplied in (
                    (redirect, None, "invalid"),
                    (redirect + "-wrong", None, state),
                    (redirect, "example.test", state),
                    (redirect, None, state),
                ):
                    callback = endpoint + "?" + urlencode({"state": supplied, "code": "fake-code"})
                    try:
                        with urlopen(Request(callback, headers={"Host": host} if host else {}), timeout=3) as response:
                            statuses.append(response.status)
                    except HTTPError as error:
                        statuses.append(error.code)
                        error.close()

            thread = Thread(target=visit, daemon=True)
            thread.start()
            visitors.append(thread)
            self.addCleanup(thread.join, 3)
            return True

        output = StringIO()
        with redirect_stderr(output), redirect_stdout(output):
            code, redirect, verifier = authorize.wait_for_consent("client", timeout=5, browser=browser)
        visitors[0].join(3)
        self.assertEqual(statuses, [400, 400, 400, 200])
        self.assertEqual(code, "fake-code")
        self.assertTrue(redirect.startswith("http://127.0.0.1:"))
        self.assertGreaterEqual(len(verifier), 43)
        self.assertEqual(output.getvalue(), "")

    @patch("shorts.authorize.request")
    def test_code_exchange_is_https_uses_pkce_and_never_retries(self, request):
        request.return_value = ({"refresh_token": "test-token"}, {})
        self.assertEqual(authorize.exchange_code("client", "test-secret", "test-code",
                                                 "http://127.0.0.1:1234/callback", "verifier"), "test-token")
        self.assertEqual(request.call_args.args, (youtube.TOKEN,))
        self.assertEqual(parse_qs(request.call_args.kwargs["data"].decode())["code_verifier"], ["verifier"])
        self.assertFalse(request.call_args.kwargs["retry"])
        request.return_value = ({"access_token": "test-access"}, {})
        with self.assertRaises(youtube.APIError):
            authorize.exchange_code("client", "test-secret", "test-code",
                                    "http://127.0.0.1:1234/callback", "verifier")

    def test_output_file_is_private_and_not_printed(self):
        with TemporaryDirectory() as directory:
            result = authorize.save_token("test-token", Path(directory))
            self.assertEqual(result.parent.parent, Path(directory))
            self.assertEqual(result.read_text(), "test-token")
            if os.name == "posix":
                self.assertEqual(result.stat().st_mode & 0o777, 0o600)
                self.assertEqual(result.parent.stat().st_mode & 0o777, 0o700)

    @patch.dict(os.environ, {"CI": "true"})
    @patch("shorts.authorize.getpass")
    def test_disallows_ci_before_requesting_credentials(self, password):
        with redirect_stderr(StringIO()), patch("sys.argv", ["authorize"]):
            self.assertEqual(authorize.main(), 1)
        password.assert_not_called()
