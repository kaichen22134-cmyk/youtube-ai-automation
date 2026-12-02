"""Validate exported API graphs and bind storyboard segments without fixed node IDs."""

from copy import deepcopy
from hashlib import sha256
import json
import math
from pathlib import Path


PROFILES = {
    "low": {"width": 384, "height": 672, "fps": 16, "max_frames": 49, "steps": 12},
    "balanced": {"width": 448, "height": 800, "fps": 20, "max_frames": 65, "steps": 20},
    "quality": {"width": 576, "height": 1024, "fps": 24, "max_frames": 81, "steps": 28},
}
REQUIRED_FIELDS = {"positive", "negative", "width", "height", "length", "fps", "steps", "seed"}


def load_json(path, limit=4_194_304):
    with Path(path).open("rb") as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ValueError(f"JSON exceeds size limit: {Path(path).name}")
    result = json.loads(data)
    if not isinstance(result, dict):
        raise ValueError("Expected a JSON object")
    return result


def fingerprint(value):
    serial = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return sha256(serial.encode()).hexdigest()


def load_graph(path):
    graph = load_json(path)
    if not graph or not all(isinstance(node, dict) and isinstance(node.get("class_type"), str)
                            and isinstance(node.get("inputs"), dict) for node in graph.values()):
        raise ValueError("Use ComfyUI Save (API Format). An editor workflow JSON cannot be submitted.")
    return graph


def node_id(graph, selector):
    if not isinstance(selector, dict) or ("id" in selector) == ("title" in selector):
        raise ValueError("A workflow selector must specify exactly one id or title")
    if "id" in selector:
        matches = [str(selector["id"])] if str(selector["id"]) in graph else []
    else:
        matches = [key for key, node in graph.items()
                   if node.get("_meta", {}).get("title") == selector["title"]]
    if len(matches) != 1:
        raise ValueError(f"Expected one workflow node for selector {selector!r}, found {len(matches)}")
    return matches[0]


def bind_fields(graph, fields):
    missing = REQUIRED_FIELDS - fields.keys()
    if missing or fields.keys() - REQUIRED_FIELDS - {"camera_motion", "duration_seconds", "filename_prefix"}:
        raise ValueError("Workflow mappings need positive, negative, width, height, length, fps, steps and seed")
    bindings = {}
    for role, selector in fields.items():
        key = node_id(graph, selector)
        name = selector.get("input")
        inputs = graph[key]["inputs"]
        text_fields = {"positive", "negative", "camera_motion", "filename_prefix"}
        accepted = (str,) if role in text_fields else (int, float)
        if name not in inputs or type(inputs[name]) not in accepted:
            raise ValueError(f"Workflow role {role} must target a literal input, not a linked socket")
        if (key, name) in bindings.values():
            raise ValueError("Workflow roles must use distinct input sockets")
        bindings[role] = key, name
    return bindings


def settings(profile, overrides=None):
    result = PROFILES[profile] | (overrides or {})
    limits = {"width": (128, 1024), "height": (128, 1536), "fps": (8, 30),
              "max_frames": (5, 145), "steps": (1, 80)}
    if result.keys() != limits.keys() or any(type(result[key]) is not int or not lo <= result[key] <= hi
                                             for key, (lo, hi) in limits.items()):
        raise ValueError("Profile settings are outside supported integer ranges")
    if result["width"] % 32 or result["height"] % 32 or result["max_frames"] % 4 != 1:
        raise ValueError("Width/height must be multiples of 32 and max_frames must be 4n+1")
    return result


def numeric(value):
    return type(value) in (int, float) and math.isfinite(value)


def validate_storyboard(board):
    if (board.get("schema_version") != 1 or not isinstance(board.get("shots"), list)
            or not 1 <= len(board["shots"]) <= 24):
        raise ValueError("Expected storyboard schema version 1 with 1–24 shots")
    cursor = 0.0
    for number, shot in enumerate(board["shots"], 1):
        if not isinstance(shot, dict) or shot.get("number") != number:
            raise ValueError("Shot numbers must be consecutive")
        start, length = shot.get("start_seconds"), shot.get("duration_seconds")
        if not numeric(start) or not numeric(length) or abs(start - cursor) > .015 or not .25 <= length <= 30:
            raise ValueError(f"Shot {number} has an invalid or non-contiguous timeline")
        for field in ("prompt", "negative_prompt", "camera_motion", "narration"):
            text = shot.get(field)
            if not isinstance(text, str) or not text.strip() or len(text) > 5000 or "\x00" in text:
                raise ValueError(f"Shot {number}: invalid {field}")
        cues = shot.get("subtitles")
        if not isinstance(cues, list) or len(cues) > 100:
            raise ValueError(f"Shot {number}: invalid subtitles")
        previous_end = start
        for cue in cues:
            if not isinstance(cue, dict):
                raise ValueError(f"Shot {number}: invalid subtitle")
            left, right, text = cue.get("start_seconds"), cue.get("end_seconds"), cue.get("text")
            if (not numeric(left) or not numeric(right) or left < previous_end - .015 or
                    right > start + length + .015 or right <= left or not isinstance(text, str)
                    or not text.strip() or len(text) > 1000 or "\x00" in text):
                raise ValueError(f"Shot {number}: subtitle outside its timeline")
            previous_end = right
        cursor += length
    if cursor > 120:
        raise ValueError("Storyboard exceeds the 120 second local limit")


def plan_segments(board, profile, seed):
    validate_storyboard(board)
    fps = profile["fps"]
    max_output_frames = max(1, ((profile["max_frames"] - 1) * 24) // fps)
    plan = []
    frames_so_far = 0
    elapsed = 0.0
    for shot in board["shots"]:
        elapsed += shot["duration_seconds"]
        target = round(elapsed * 24)
        remaining = target - frames_so_far
        parts = math.ceil(remaining / max_output_frames)
        quotient, extra = divmod(remaining, parts)
        for index in range(parts):
            frames = quotient + (index < extra)
            length = 4 * ((frames * fps + 95) // 96) + 1
            number = len(plan) + 1
            segment_seed = int(fingerprint([seed, shot["number"], index])[:13], 16)
            plan.append({"part": number, "shot": shot["number"], "piece": index + 1, "pieces": parts,
                         "output_frames": frames, "length": length, "seed": segment_seed})
        frames_so_far = target
    return plan


def prompt_graph(graph, bindings, shot, part, profile, job_key):
    positive = shot["prompt"]
    if "camera_motion" not in bindings and shot["camera_motion"].casefold() not in positive.casefold():
        positive += f". Camera motion: {shot['camera_motion']}."
    values = profile | {"positive": positive, "negative": shot["negative_prompt"],
                        "camera_motion": shot["camera_motion"], "length": part["length"], "seed": part["seed"],
                        "duration_seconds": part["output_frames"] / 24,
                        "filename_prefix": f"shorts_{job_key}_{part['part']:03}"}
    result = deepcopy(graph)
    for field, (key, name) in bindings.items():
        result[key]["inputs"][name] = values[field]
    return result
