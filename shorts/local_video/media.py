"""Assemble clips locally and check their decoded media."""

import hashlib
import json
from pathlib import Path
import re
import subprocess


def command(*args, timeout=180):
    try:
        return subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace",
                              timeout=timeout, check=True)
    except FileNotFoundError:
        raise ValueError(f"Missing executable: {args[0]} (verify PATH)") from None
    except subprocess.TimeoutExpired:
        raise ValueError(f"{args[0]} exceeded its time limit") from None
    except subprocess.CalledProcessError:
        raise ValueError(f"{args[0]} could not decode or process the media") from None


def probe(path):
    result = command("ffprobe", "-v", "error", "-select_streams", "v:0", "-show_streams",
                     "-show_format", "-of", "json", str(path))
    data = json.loads(result.stdout)
    if not data.get("streams"):
        raise ValueError("File has no video stream")
    video = data["streams"][0]
    try:
        duration = float(video.get("duration", "N/A"))
    except ValueError:
        duration = float(data["format"]["duration"])
    return video, duration


def inspect(path, expected_frames, width=1080, height=1920):
    video, duration = probe(path)
    if (video["width"], video["height"]) != (width, height):
        raise ValueError("Unexpected resolution")
    if abs(duration - expected_frames / 24) > .10:
        raise ValueError("Video duration differs from the planned timeline")
    scan = command("ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "info", "-xerror",
                   "-i", str(path), "-map", "0:v:0", "-vf", "blackdetect=d=0.20:pix_th=0.04:pic_th=0.98",
                   "-an", "-progress", "pipe:1", "-nostats", "-f", "null", "-")
    decoded = re.findall(r"^frame=(\d+)$", scan.stdout, flags=re.MULTILINE)
    if not decoded or int(decoded[-1]) != expected_frames:
        raise ValueError("Decoded frame count differs from the planned video")
    if re.search(r"black_start:", scan.stderr):
        raise ValueError("Black video segment detected (at least 0.20 seconds)")
    size = path.stat().st_size
    if size <= 0:
        raise ValueError("Video file is empty")
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    return {"passed": True, "width": width, "height": height, "duration_seconds": duration,
            "size_bytes": size, "decoded_frames": int(decoded[-1]), "sha256": digest, "manual_review": ["動作自然度", "鏡頭連續性", "故事品質"]}


def normalize(source, destination, part, profile):
    video, duration = probe(source)
    if (video["width"], video["height"]) != (profile["width"], profile["height"]):
        raise ValueError("ComfyUI output resolution does not match the configured graph mappings")
    expected = part["length"] / profile["fps"]
    if abs(duration - expected) > max(.13, 2 / profile["fps"]):
        raise ValueError("ComfyUI clip duration differs from expected frames/fps; check both workflow bindings")
    temporary = destination.with_suffix(".partial.mp4")
    try:
        command("ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y", "-xerror",
                "-i", str(source), "-an", "-threads:v", "2", "-filter_threads", "2",
                "-vf", "fps=24,scale=1080:1920:force_original_aspect_ratio=decrease:force_divisible_by=2,"
                       "pad=1080:1920:(ow-iw)/2:(oh-ih)/2,setsar=1,format=yuv420p",
                "-frames:v", str(part["output_frames"]), "-c:v", "libx264", "-preset", "veryfast", str(temporary))
        inspect(temporary, part["output_frames"])
        temporary.replace(destination)
    finally:
        temporary.unlink(missing_ok=True)


def timestamp(value):
    seconds, milliseconds = divmod(round(value * 1000), 1000)
    hours, seconds = divmod(seconds, 3600)
    minutes, seconds = divmod(seconds, 60)
    return f"{hours:02}:{minutes:02}:{seconds:02},{milliseconds:03}"


def assemble(folder, parts, board):
    names = [f"part-{part['part']:03}.mp4" for part in parts]
    manifest = folder / "concat.txt"
    manifest.write_text("".join(f"file '{name}'\n" for name in names), encoding="utf-8")
    output = folder / "short.mp4"
    temporary = folder / "short.partial.mp4"
    try:
        command("ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y", "-xerror",
                "-f", "concat", "-safe", "1", "-i", str(manifest), "-an", "-c:v", "copy",
                "-movflags", "+faststart", str(temporary))
        quality = inspect(temporary, sum(part["output_frames"] for part in parts))
        temporary.replace(output)
    finally:
        temporary.unlink(missing_ok=True)
    cues = [cue for shot in board["shots"] for cue in shot["subtitles"]]
    (folder / "captions.srt").write_text("\n\n".join(
        f"{index}\n{timestamp(cue['start_seconds'])} --> {timestamp(cue['end_seconds'])}\n{cue['text']}"
        for index, cue in enumerate(cues, 1)) + "\n", encoding="utf-8")
    (folder / "audio-plan.json").write_text(json.dumps({
        "schema_version": 1, "video_only": True, "captions": "captions.srt",
        "voiceover": [{"start_seconds": shot["start_seconds"], "text": shot["narration"], "audio_file": None}
                      for shot in board["shots"]],
        "sound_effects": [], "background_music": [],
    }, indent=2, ensure_ascii=False), encoding="utf-8")
    return quality
