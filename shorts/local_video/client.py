"""Bounded HTTP client for a loopback-only ComfyUI instance."""

from http.client import HTTPException
import json
from pathlib import Path, PurePosixPath
import time
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener


class ComfyError(RuntimeError):
    """A sanitized error that is safe to place in local logs."""


class ComfyRejected(ComfyError):
    """The server explicitly rejected a submission."""


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def failure_category(payload):
    # Inspect provider errors locally without logging workflow text or file paths.
    words = json.dumps(payload).lower()
    if any(marker in words for marker in ("out of memory", "outofmemory", "cuda_error_out_of_memory")):
        return "GPU_OUT_OF_MEMORY"
    if "interrupt" in words:
        return "COMFY_INTERRUPTED"
    return "COMFY_EXECUTION_FAILED"


class ComfyClient:
    def __init__(self, base_url):
        url = urlsplit(base_url)
        if (url.scheme, url.hostname, url.path.rstrip("/")) != ("http", "127.0.0.1", "") or (
            url.username is not None or url.password is not None or url.query or url.fragment
        ):
            raise ValueError("ComfyUI URL must be http://127.0.0.1:<port> (loopback only)")
        self.base_url = f"http://127.0.0.1:{url.port or 80}"
        self.opener = build_opener(ProxyHandler({}), NoRedirect())

    def _open(self, path, body=None):
        data = None if body is None else json.dumps(body).encode()
        request = Request(self.base_url + path, data=data,
                          headers={"Content-Type": "application/json"} if data is not None else {})
        return self.opener.open(request, timeout=5)

    def json(self, path, body=None):
        try:
            with self._open(path, body) as response:
                raw = response.read(8_388_609)
            if len(raw) > 8_388_608:
                raise ComfyError("COMFY_RESPONSE_TOO_LARGE")
            result = json.loads(raw or "{}")
            if not isinstance(result, dict):
                raise ComfyError("COMFY_INVALID_RESPONSE")
            return result
        except HTTPError as error:
            status = error.code
            error.close()
            if path == "/prompt" and status in {400, 401, 403, 404, 422}:
                raise ComfyRejected(f"COMFY_PROMPT_REJECTED ({status}); inspect local node connections or API settings") from None
            raise ComfyError(f"COMFY_HTTP_{status}") from None
        except (URLError, OSError, HTTPException, ValueError):
            raise ComfyError("COMFY_UNREACHABLE_OR_INVALID_RESPONSE: check ComfyUI Desktop or its local port") from None

    def submit(self, graph, key, requested_id):
        result = self.json("/prompt", {"prompt": graph, "prompt_id": requested_id,
                                       "extra_data": {"local_shorts_key": key}})
        prompt = result.get("prompt_id")
        if not isinstance(prompt, str) or not prompt or len(prompt) > 128:
            raise ComfyError("COMFY_SUBMISSION_UNCERTAIN: response missing prompt_id")
        return prompt

    def queue(self):
        return self.json("/queue")

    def recover(self, key, requested_id):
        if self.history(requested_id) is not None:
            return requested_id
        queue = self.queue()
        records = [*queue.get("queue_running", []), *queue.get("queue_pending", [])]
        records.extend(entry.get("prompt", []) for entry in self.json("/history?max_items=100").values())
        matches = {item[1] for item in records if len(item) >= 4 and (
            item[1] == requested_id or isinstance(item[3], dict) and item[3].get("local_shorts_key") == key
        )}
        if len(matches) != 1:
            raise ComfyError("COMFY_SUBMISSION_UNCERTAIN: check Desktop queue/history; the worker will not resubmit")
        return matches.pop()

    def history(self, prompt_id):
        return self.json("/history/" + quote(prompt_id, safe="")).get(prompt_id)

    def remove_pending(self, prompt_id):
        pending = self.queue().get("queue_pending", [])
        if any(len(item) >= 2 and item[1] == prompt_id for item in pending):
            self.json("/queue", {"delete": [prompt_id]})
            return True
        return False

    def interrupt_owned(self, prompt_id):
        # Older servers used a global interrupt. The caller must opt in on a
        # dedicated instance, and we still verify exactly whose job is running.
        running = self.queue().get("queue_running", [])
        if len(running) == 1 and len(running[0]) >= 2 and running[0][1] == prompt_id:
            self.json("/interrupt", {"prompt_id": prompt_id})
            return True
        return False

    @staticmethod
    def output_file(history, output_node):
        output = history.get("outputs", {}).get(output_node, {})
        files = []
        for group in output.values():
            if not isinstance(group, list):
                continue
            for item in group:
                if not isinstance(item, dict) or item.get("type") != "output":
                    continue
                name = item.get("filename")
                subfolder = item.get("subfolder", "")
                if not isinstance(name, str) or not isinstance(subfolder, str):
                    continue
                path = PurePosixPath(subfolder)
                if (not name or "/" in name or "\\" in name or ":" in name or
                    "\\" in subfolder or ":" in subfolder or path.is_absolute() or ".." in path.parts):
                    continue
                if Path(name).suffix.lower() in {".mp4", ".mov", ".webm", ".mkv"}:
                    files.append((name, subfolder))
        unique = set(files)
        if len(unique) != 1:
            raise ComfyError("COMFY_OUTPUT_AMBIGUOUS: selected save node must return one output video")
        return unique.pop()

    def download(self, file_info, destination, stop_check=lambda: None):
        name, folder = file_info
        args = urlencode({"filename": name, "subfolder": folder, "type": "output"})
        temporary = destination.with_suffix(".partial")
        deadline = time.monotonic() + 120
        try:
            with self._open("/view?" + args) as response, temporary.open("wb") as stream:
                total = 0
                while True:
                    stop_check()
                    if time.monotonic() > deadline:
                        raise ComfyError("COMFY_DOWNLOAD_TIMEOUT")
                    data = response.read1(65_536)
                    if not data:
                        break
                    total += len(data)
                    if total > 268_435_456:
                        raise ComfyError("COMFY_VIDEO_TOO_LARGE")
                    stream.write(data)
            if not total:
                raise ComfyError("COMFY_EMPTY_VIDEO")
            temporary.replace(destination)
        except (URLError, OSError, HTTPException):
            raise ComfyError("COMFY_DOWNLOAD_FAILED: original prompt remains saved for resume") from None
        finally:
            temporary.unlink(missing_ok=True)
