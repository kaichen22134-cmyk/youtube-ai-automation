"""Offline tests using a synthetic GPU and a real loopback HTTP fake."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import tempfile
from threading import Thread
import time
import unittest
from unittest.mock import Mock
import zipfile

from shorts.local_video.client import ComfyClient, ComfyError, failure_category
from shorts.local_video.github import read_boards
from shorts.local_video.media import command, inspect
from shorts.local_video.worker import Worker, WorkerPaused, single_worker
from shorts.local_video.workflow import bind_fields, load_json, plan_segments, prompt_graph, settings


def storyboard():
    return {"schema_version": 1, "shots": [
        {"number": index + 1, "start_seconds": index * .75, "duration_seconds": .75,
         "prompt": "Testing a moving shape", "negative_prompt": "black frame",
         "camera_motion": "gentle pan", "narration": "An original demonstration",
         "subtitles": [{"start_seconds": index * .75, "end_seconds": (index + 1) * .75, "text": "Demo"}]}
        for index in range(2)
    ]}


def api_graph():
    nodes = {
        "p-87": ("Positive", {"text": "default"}),
        "37": ("Negative", {"text": "default"}),
        "602": ("Latent", {"width": 384, "height": 672, "length": 13}),
        "14": ("Video", {"fps": 16}),
        "c-1": ("Sampler", {"seed": 0, "steps": 5}),
        "122": ("Save", {"filename_prefix": "default"}),
    }
    return {key: {"class_type": "FixtureNode", "_meta": {"title": title}, "inputs": inputs}
            for key, (title, inputs) in nodes.items()}


def config(root, port):
    mappings = {"positive": ("Positive", "text"), "negative": ("Negative", "text"),
                "width": ("Latent", "width"), "height": ("Latent", "height"), "length": ("Latent", "length"),
                "fps": ("Video", "fps"), "seed": ("Sampler", "seed"), "steps": ("Sampler", "steps"),
                "filename_prefix": ("Save", "filename_prefix")}
    graph_path = root / "workflow.api.json"
    graph_path.write_text(json.dumps(api_graph()), encoding="utf-8")
    path = root / "config.json"
    path.write_text(json.dumps({
        "workflow": graph_path.name, "base_url": f"http://127.0.0.1:{port}", "timeout_seconds": 3,
        "poll_seconds": 1, "fields": {key: {"title": title, "input": name}
                                     for key, (title, name) in mappings.items()},
        "output_node": {"title": "Save"},
    }), encoding="utf-8")
    return path


class PlanningTests(unittest.TestCase):
    def test_long_shot_splits_with_stable_seeds_and_bound_graph(self):
        board = storyboard()
        board["shots"] = [dict(board["shots"][0], duration_seconds=9.375)]
        profile = settings("low")
        parts = plan_segments(board, profile, 42)
        self.assertEqual(len(parts), 4)
        self.assertEqual(sum(part["output_frames"] for part in parts), 225)
        self.assertEqual(parts, plan_segments(board, profile, 42))
        self.assertEqual(len({part["seed"] for part in parts}), len(parts))
        self.assertTrue(all(part["length"] <= 49 and part["length"] % 4 == 1 for part in parts))
        graph = api_graph()
        with tempfile.TemporaryDirectory() as directory:
            mock = load_json(config(Path(directory), 8188))
        bindings = bind_fields(graph, mock["fields"])
        mapped = prompt_graph(graph, bindings, board["shots"][0], parts[0], profile, "job")
        self.assertIn("gentle pan", mapped["p-87"]["inputs"]["text"])
        self.assertEqual(mapped["37"]["inputs"]["text"], "black frame")
        self.assertEqual(mapped["c-1"]["inputs"]["seed"], parts[0]["seed"])
        self.assertEqual(graph["p-87"]["inputs"]["text"], "default")

    def test_workflow_rejects_linked_and_ambiguous_inputs(self):
        with tempfile.TemporaryDirectory() as directory:
            fields = load_json(config(Path(directory), 8188))["fields"]
        graph = api_graph()
        graph["p-87"]["inputs"]["text"] = ["something", 0]
        with self.assertRaises(ValueError):
            bind_fields(graph, fields)
        graph = api_graph()
        graph["copy"] = graph["p-87"]
        with self.assertRaises(ValueError):
            bind_fields(graph, fields)

    def test_rejects_remote_endpoints_and_zip_path_traversal(self):
        for url in ("http://192.168.1.3:8188", "https://127.0.0.1", "http://user@127.0.0.1"):
            with self.assertRaises(ValueError):
                ComfyClient(url)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "review.zip"
            with zipfile.ZipFile(path, "w") as archive:
                archive.writestr("animals-01/storyboard.json", json.dumps(storyboard()))
            self.assertEqual(read_boards(path), [storyboard()])
            with zipfile.ZipFile(path, "w") as archive:
                archive.writestr("../storyboard.json", json.dumps(storyboard()))
            with self.assertRaises(ValueError):
                read_boards(path)

    def test_lock_and_oom_category(self):
        with tempfile.TemporaryDirectory() as directory, single_worker(Path(directory)):
            with self.assertRaisesRegex(WorkerPaused, "WORKER_BUSY"):
                with single_worker(Path(directory)):
                    pass
        self.assertEqual(failure_category({"message": "CUDA out of memory /private/filename"}), "GPU_OUT_OF_MEMORY")


class LoopbackIntegrationTests(unittest.TestCase):
    @staticmethod
    def fake_gpu(_):
        return {"temperature_c": 65, "vram_used_mib": 2048, "vram_total_mib": 12288,
                "gpu_utilization_percent": 20}

    def test_lost_response_recovers_without_resubmitting_and_assembles_real_mp4(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            video = root / "fixture.mp4"
            command("ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=384x672:rate=16",
                    "-frames:v", "13", "-threads:v", "2", "-c:v", "libx264", str(video))
            requests, history = [], {}

            class Handler(BaseHTTPRequestHandler):
                def log_message(self, *_):
                    pass

                def reply(self, body):
                    data = json.dumps(body).encode() if isinstance(body, dict) else body
                    self.send_response(200)
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)

                def do_POST(self):
                    payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                    requests.append((self.path, payload))
                    prompt = "server-minted" if len(requests) == 1 else payload["prompt_id"]
                    history[prompt] = {
                        "prompt": [0, prompt, {}, payload["extra_data"]],
                        "status": {"completed": True, "status_str": "success", "messages": [
                            ["execution_start", {"timestamp": 1000}], ["execution_success", {"timestamp": 2500}],
                        ]},
                        "outputs": {"122": {"videos": [{"filename": "fixture.mp4", "type": "output"}]}},
                    }
                    if len(requests) > 1:
                        self.reply({"prompt_id": prompt})

                def do_GET(self):
                    if self.path == "/queue":
                        self.reply({"queue_running": [], "queue_pending": []})
                    elif self.path == "/history?max_items=100":
                        self.reply(history)
                    elif self.path.startswith("/history/"):
                        prompt = self.path.rsplit("/", 1)[-1]
                        self.reply({prompt: history[prompt]} if prompt in history else {})
                    else:
                        self.reply(video.read_bytes())

            with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
                thread = Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    path = config(root, server.server_port)
                    worker = Worker(path, gpu_reader=self.fake_gpu)
                    key = worker.enqueue(storyboard())
                    self.assertEqual(worker.enqueue(storyboard()), key)
                    with self.assertRaisesRegex(WorkerPaused, "SUBMISSION_UNCERTAIN"):
                        worker.run()
                    self.assertEqual(load_json(worker.root / key / "job.json")["parts"][0]["state"], "submitting")
                    worker = Worker(path, gpu_reader=self.fake_gpu)
                    worker.run()
                    self.assertEqual(len(requests), 2)
                    folder = worker.root / key
                    self.assertEqual(load_json(folder / "quality.json")["duration_seconds"], 1.5)
                    self.assertTrue((folder / "captions.srt").exists())
                    self.assertTrue(load_json(folder / "audio-plan.json")["video_only"])
                    (folder / "short.mp4").write_bytes(b"corrupted")
                    worker.run()
                    self.assertEqual(len(requests), 2)
                    self.assertTrue(inspect(folder / "short.mp4", 36)["passed"])
                    log = (folder / "resources.jsonl").read_text()
                    self.assertIn("gpu_sample", log)
                    self.assertIn('"generation_seconds": 1.5', log)
                finally:
                    server.shutdown()
                    thread.join(timeout=5)

    def test_temperature_timeout_stop_and_offline_have_no_duplicate_submissions(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            client = Mock()
            client.history.return_value = None
            client.remove_pending.return_value = True
            config_path = config(root, 8188)
            worker = Worker(config_path, client_factory=lambda _: client, gpu_reader=self.fake_gpu)
            key = worker.enqueue(storyboard())
            folder = worker.root / key
            segment = {"part": 1, "prompt_id": "known", "submitted_at": time.time() - 10}
            with self.assertRaisesRegex(WorkerPaused, "GENERATION_TIMEOUT"):
                worker.get_output(folder, segment)
            worker.gpu_reader = lambda _: {"temperature_c": 90}
            with self.assertRaisesRegex(WorkerPaused, "THERMAL_STOP"):
                worker.thermal(folder, 1, "known")
            client.remove_pending.assert_called_once_with("known")
            client.interrupt_owned.assert_not_called()
            with self.assertRaisesRegex(WorkerPaused, "STOP_REQUESTED"):
                worker.run()
            worker.stop_file.unlink()
            worker.gpu_reader = self.fake_gpu
            client.queue.side_effect = ComfyError("COMFY_UNREACHABLE")
            with self.assertRaisesRegex(ComfyError, "COMFY_UNREACHABLE"):
                worker.run()
            self.assertEqual(load_json(folder / "job.json")["parts"][0]["state"], "pending")
            client.submit.assert_not_called()

    def test_oom_marks_job_failed_without_retrying(self):
        with tempfile.TemporaryDirectory() as directory:
            client = Mock()
            client.submit.return_value = "oom-job"
            client.history.return_value = {"status": {
                "status_str": "error", "messages": [["execution_error", {"exception_message": "CUDA out of memory"}]],
            }}
            worker = Worker(config(Path(directory), 8188), client_factory=lambda _: client,
                            gpu_reader=self.fake_gpu)
            key = worker.enqueue(storyboard())
            with self.assertRaisesRegex(ComfyError, "GPU_OUT_OF_MEMORY"):
                worker.run()
            job = load_json(worker.root / key / "job.json")
            self.assertEqual((job["state"], job["error"]), ("failed", "GPU_OUT_OF_MEMORY"))
            worker.run()
            client.submit.assert_called_once()

    def test_real_black_clip_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            video = Path(directory) / "black.mp4"
            command("ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=black:size=384x672:rate=24",
                    "-frames:v", "24", "-threads:v", "2", "-c:v", "libx264", str(video))
            with self.assertRaisesRegex(ValueError, "Black video"):
                inspect(video, 24, 384, 672)
