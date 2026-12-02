"""Command line interface for queueing, rendering and stopping local work."""

import argparse
import logging
from pathlib import Path
import sys

from .client import ComfyError
from .github import pull
from .worker import Worker, WorkerPaused, single_worker
from .workflow import load_graph, load_json, plan_segments


def main():
    parser = argparse.ArgumentParser(description="Local-only ComfyUI Shorts worker")
    parser.add_argument("--config", type=Path, default=Path("local-comfyui/config.json"))
    commands = parser.add_subparsers(dest="command", required=True)
    inspect = commands.add_parser("inspect", help="List API workflow node IDs, titles, and input names")
    inspect.add_argument("workflow", type=Path)
    for name in ("plan", "enqueue"):
        entry = commands.add_parser(name)
        entry.add_argument("storyboard", type=Path)
        entry.add_argument("--seed", type=int, default=0)
    fetch = commands.add_parser("pull", help="Import and queue a review artifact from the project's main branch")
    fetch.add_argument("--run-id")
    fetch.add_argument("--seed", type=int, default=0)
    run = commands.add_parser("run")
    run.add_argument("--job")
    for name in ("stop", "resume", "status"):
        commands.add_parser(name)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    try:
        if args.command == "inspect":
            for key, node in load_graph(args.workflow).items():
                print(key, node.get("_meta", {}).get("title", node["class_type"]), node["class_type"],
                      ", ".join(f"{name}{' (linked)' if isinstance(value, list) else ''}"
                                for name, value in node["inputs"].items()))
            return 0
        if args.command in {"stop", "resume", "status"}:
            config = load_json(args.config, 65_536)
            root = (args.config.resolve().parent / config.get("output_dir", "local-output")).resolve()
            root.mkdir(parents=True, exist_ok=True)
            stop = root / "stop.flag"
            if args.command == "stop":
                stop.touch()
                print("Stop requested. Submitted ComfyUI jobs remain recorded.")
            elif args.command == "resume":
                with single_worker(root):
                    stop.unlink(missing_ok=True)
                print("Local pause cleared; run the worker to resume.")
            else:
                print("Queue paused" if stop.exists() else "Queue ready")
                for path in sorted(root.glob("*/job.json")):
                    job = load_json(path)
                    done = sum(part["state"] == "done" for part in job["parts"])
                    print(job["key"], job["state"], f"{done}/{len(job['parts'])}", job.get("error", ""))
            return 0
        worker = Worker(args.config)
        if args.command == "plan":
            parts = plan_segments(load_json(args.storyboard, 262_144), worker.profile, args.seed)
            for item in parts:
                print("shot", item["shot"], "part", item["part"], "frames", item["length"],
                      "seed", item["seed"], "target seconds", round(item["output_frames"] / 24, 3))
            return 0
        with single_worker(worker.root):
            if args.command == "enqueue":
                print(worker.enqueue(load_json(args.storyboard, 262_144), args.seed))
            elif args.command == "pull":
                for board in pull(args.run_id):
                    print(worker.enqueue(board, args.seed))
            else:
                worker.run(args.job)
    except KeyboardInterrupt:
        logging.warning("Local worker stopped. Submitted prompt IDs were retained; ComfyUI may still be rendering.")
        return 130
    except (ComfyError, WorkerPaused, ValueError, KeyError, TypeError, OSError) as error:
        # Provider HTTP bodies, graph inputs and signed URLs are never printed.
        logging.error("%s", error)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
