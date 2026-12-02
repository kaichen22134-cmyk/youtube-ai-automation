"""Durable single-worker queue, GPU protection and local composition."""

from contextlib import contextmanager
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import subprocess
import time
import uuid

from .client import ComfyClient, ComfyError, ComfyRejected, failure_category
from .media import assemble, normalize
from .workflow import bind_fields, fingerprint, load_graph, load_json, node_id, plan_segments, prompt_graph, settings


LOG = logging.getLogger(__name__)


class WorkerPaused(RuntimeError):
    pass


def save_json(path, payload):
    temporary = path.with_suffix(".tmp")
    with temporary.open("w", encoding="utf-8") as stream:
        json.dump(payload, stream, ensure_ascii=False, indent=2)
        stream.flush()
        os.fsync(stream.fileno())
    temporary.replace(path)


@contextmanager
def single_worker(root):
    lock = root / "worker.lock"
    with lock.open("a+b") as stream:
        if stream.tell() == 0:
            stream.write(b"0")
            stream.flush()
        stream.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise WorkerPaused("WORKER_BUSY: another local process owns this queue") from None
        yield  # Closing the file releases the OS lock even after a process crash.


def gpu_sample(index):
    try:
        result = subprocess.run(
            ["nvidia-smi", "-i", str(index),
             "--query-gpu=temperature.gpu,memory.used,memory.total,utilization.gpu",
             "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=5, check=True,
        )
        values = [int(value.strip()) for value in result.stdout.strip().split(",")]
        temperature, used, capacity, utilization = values
        if not 0 < temperature < 120 or not 0 <= used <= capacity or not 0 <= utilization <= 100:
            raise ValueError
        return {"temperature_c": temperature, "vram_used_mib": used,
                "vram_total_mib": capacity, "gpu_utilization_percent": utilization}
    except (OSError, subprocess.SubprocessError, ValueError):
        raise WorkerPaused("GPU_TELEMETRY_UNAVAILABLE: verify NVIDIA driver and nvidia-smi; queue paused") from None


class Worker:
    def __init__(self, config_path, *, client_factory=ComfyClient, gpu_reader=gpu_sample):
        path = Path(config_path).resolve()
        config = load_json(path, 65_536)
        self.root = (path.parent / config.get("output_dir", "local-output")).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.graph = load_graph(path.parent / config["workflow"])
        self.bindings = bind_fields(self.graph, config["fields"])
        self.output_node = node_id(self.graph, config["output_node"])
        self.profile = settings(config.get("profile", "low"), config.get("overrides"))
        self.config_hash = fingerprint([self.graph, self.bindings, self.output_node, self.profile])
        self.client = client_factory(config.get("base_url", "http://127.0.0.1:8188"))
        self.gpu_reader = gpu_reader
        self.gpu_index = config.get("gpu_index", 0)
        self.poll = config.get("poll_seconds", 3)
        self.timeout = config.get("timeout_seconds", 1200)
        thermals = config.get("thermal", {})
        self.pause_temp, self.stop_temp = thermals.get("pause_c", 80), thermals.get("stop_c", 88)
        self.allow_interrupt = thermals.get("interrupt_dedicated_instance", False) is True
        if not (type(self.gpu_index) is int and self.gpu_index >= 0 and
                type(self.poll) in (int, float) and 1 <= self.poll <= 30 and
                type(self.timeout) in (int, float) and 3 <= self.timeout <= 7200 and
                45 <= self.pause_temp < self.stop_temp <= 100):
            raise ValueError("Invalid GPU, polling, timeout or thermal settings")
        self.stop_file = self.root / "stop.flag"

    def enqueue(self, board, seed=0):
        if type(seed) is not int or not 0 <= seed < 2**53:
            raise ValueError("Base seed must be an integer from 0 to 2^53-1")
        parts = plan_segments(board, self.profile, seed)
        key = fingerprint([board, seed])[:24]
        folder = self.root / key
        checkpoint = folder / "job.json"
        if checkpoint.exists():
            job = load_json(checkpoint)
            if job["config"] != self.config_hash:
                raise ValueError("Job already exists with different render settings; use its original settings or a new seed")
            return key
        folder.mkdir(exist_ok=True)
        for part in parts:
            part["state"] = "pending"
        save_json(checkpoint, {"key": key, "config": self.config_hash, "created": time.time(),
                               "board": board, "parts": parts, "state": "queued"})
        return key

    def check_stop(self):
        if self.stop_file.exists():
            raise WorkerPaused("STOP_REQUESTED: queued and submitted work retained; use resume to clear")

    def event(self, folder, kind, part=None, **data):
        event = {"at_unix": time.time(), "event": kind, "part": part} | data
        with (folder / "resources.jsonl").open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(event, ensure_ascii=False) + "\n")

    def thermal_stop(self, folder, part, prompt_id, event):
        self.stop_file.touch()
        removed = interrupted = False
        if prompt_id:
            try:
                removed = self.client.remove_pending(prompt_id)
                if not removed and self.allow_interrupt:
                    interrupted = self.client.interrupt_owned(prompt_id)
            except ComfyError:
                pass
        self.event(folder, event, part, pending_removal_requested=removed, interrupt_requested=interrupted)

    def thermal(self, folder, part, prompt_id=None):
        self.check_stop()
        try:
            sample = self.gpu_reader(self.gpu_index)
        except WorkerPaused:
            self.thermal_stop(folder, part, prompt_id, "gpu_telemetry_unavailable")
            raise
        self.event(folder, "gpu_sample", part, **sample)
        if sample["temperature_c"] >= self.stop_temp:
            self.thermal_stop(folder, part, prompt_id, "thermal_stop")
            raise WorkerPaused("GPU_THERMAL_STOP: submissions stopped; verify Desktop GPU task before restarting")
        return sample["temperature_c"]

    def ready_to_submit(self, folder, part):
        deadline = time.monotonic() + self.timeout
        while True:
            temperature = self.thermal(folder, part)
            if temperature < self.pause_temp:
                # Validate connectivity without creating an ambiguous POST.
                self.client.queue()
                return
            if time.monotonic() >= deadline:
                raise WorkerPaused("GPU_COOLDOWN_TIMEOUT: no new prompt submitted")
            LOG.info("GPU cooling before next segment (%d °C)", temperature)
            time.sleep(self.poll)

    def get_output(self, folder, part):
        prompt_id = part["prompt_id"]
        last_position = None
        deadline = time.monotonic() + self.timeout
        while True:
            self.thermal(folder, part["part"], prompt_id)
            history = self.client.history(prompt_id)
            if history is not None:
                status = history.get("status", {})
                if status.get("status_str") == "error" or any(
                    row and row[0] in ("execution_error", "execution_interrupted")
                    for row in status.get("messages", []) if isinstance(row, list)
                ):
                    raise ComfyRejected(failure_category(status))
                if status.get("completed") is not False and history.get("outputs"):
                    timestamps = {row[0]: row[1].get("timestamp") for row in status.get("messages", [])
                                  if isinstance(row, list) and len(row) >= 2 and isinstance(row[1], dict)
                                  and row[0] in {"execution_start", "execution_success"}}
                    start, end = timestamps.get("execution_start"), timestamps.get("execution_success")
                    if type(start) is int and type(end) is int and 0 <= end - start <= 86_400_000:
                        self.event(folder, "comfy_finished", part["part"], generation_seconds=(end - start) / 1000)
                    return self.client.output_file(history, self.output_node)
                if status.get("completed"):
                    raise ComfyRejected("COMFY_NO_VIDEO_OUTPUT")
            age = time.time() - part["submitted_at"]
            if age >= self.timeout or time.monotonic() >= deadline:
                raise WorkerPaused("COMFY_GENERATION_TIMEOUT: saved prompt remains resumable, no automatic resubmission")
            queue = self.client.queue()
            position = next((name for name in ("queue_running", "queue_pending")
                             if any(len(row) > 1 and row[1] == prompt_id for row in queue.get(name, []))),
                            "awaiting history")
            if position != last_position:
                LOG.info("Segment %s: %s", part["part"], position)
                self.event(folder, position, part["part"], elapsed_seconds=round(age))
                last_position = position
            time.sleep(self.poll)

    def process_part(self, job, folder, part):
        checkpoint = folder / "job.json"
        number = part["part"]
        output = folder / f"part-{number:03}.mp4"
        raw = folder / f"part-{number:03}.raw"
        if part["state"] == "done" and file_hash(output) == part.get("sha256"):
            return
        if part["state"] == "done":
            part["state"] = "submitted"
            save_json(checkpoint, job)
        if part["state"] == "pending":
            self.ready_to_submit(folder, number)
            key = f"{job['key']}:{number}"
            graph = prompt_graph(self.graph, self.bindings, job["board"]["shots"][part["shot"] - 1],
                                 part, self.profile, job["key"])
            part.update(state="submitting", submitted_at=time.time(), correlation=key,
                        requested_id=str(uuid.uuid5(uuid.NAMESPACE_URL, "local-shorts:" + key)))
            save_json(checkpoint, job)
            try:
                part["prompt_id"] = self.client.submit(graph, key, part["requested_id"])
            except ComfyRejected:
                raise
            except ComfyError:
                raise WorkerPaused("COMFY_SUBMISSION_UNCERTAIN: rerun to match queue/history, do not submit again") from None
            part["state"] = "submitted"
            save_json(checkpoint, job)
        if part["state"] == "submitting":
            part.update(state="submitted", prompt_id=self.client.recover(part["correlation"], part["requested_id"]))
            save_json(checkpoint, job)
        if not raw.exists():
            self.client.download(self.get_output(folder, part), raw, self.check_stop)
        self.check_stop()
        try:
            normalize(raw, output, part, self.profile)
        except ValueError as error:
            raise ComfyRejected(f"MEDIA_QA_REJECTED: {error}") from None
        part.update(state="done", sha256=file_hash(output))
        self.event(folder, "segment_done", number, elapsed_seconds=round(time.time() - part["submitted_at"], 1))
        save_json(checkpoint, job)
        raw.unlink(missing_ok=True)

    def run(self, only=None):
        if only and not re.fullmatch(r"[a-f0-9]{24}", only):
            raise ValueError("Invalid job ID")
        files = sorted(self.root.glob("*/job.json"), key=lambda path: path.stat().st_ctime)
        if only:
            files = [path for path in files if path.parent.name == only]
            if not files:
                raise ValueError("Job not found")
        for path in files:
            self.check_stop()
            job = load_json(path)
            folder = path.parent
            if job["state"] == "failed":
                if only:
                    raise WorkerPaused("JOB_FAILED: review the saved error and use a new seed if starting over")
                continue
            if job["state"] == "done" and file_hash(folder / "short.mp4") == job.get("sha256"):
                continue
            if job["config"] != self.config_hash:
                raise WorkerPaused("JOB_CONFIG_MISMATCH: use the original graph/profile for this job")
            try:
                for part in job["parts"]:
                    LOG.info("Job %s segment %d/%d", job["key"], part["part"], len(job["parts"]))
                    self.check_stop()
                    self.process_part(job, folder, part)
                self.check_stop()
                try:
                    quality = assemble(folder, job["parts"], job["board"])
                except ValueError as error:
                    raise ComfyRejected(f"ASSEMBLY_QA_REJECTED: {error}") from None
                save_json(folder / "quality.json", quality)
                job.update(state="done", sha256=quality["sha256"])
                save_json(path, job)
                self.event(folder, "job_done", duration_seconds=quality["duration_seconds"])
                LOG.info("Finished %s", folder / "short.mp4")
            except ComfyRejected as error:
                job.update(state="failed", error=str(error))
                save_json(path, job)
                self.event(folder, "job_failed", error=str(error))
                raise


def file_hash(path):
    if not path.is_file():
        return None
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()
