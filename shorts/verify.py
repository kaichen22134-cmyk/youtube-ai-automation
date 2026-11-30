"""Verify the rendered media and decode every video and audio frame."""

from pathlib import Path
import re
import sys

from .media import probe, run


def verify(path):
    details = probe(path)
    streams = {stream["codec_type"]: stream for stream in details["streams"]}
    video = streams.get("video", {})
    duration = float(details["format"]["duration"])
    if (video.get("width"), video.get("height"), video.get("codec_name")) != (1080, 1920, "h264"):
        raise ValueError("Expected 1080x1920 H.264")
    if not 20 <= duration <= 40:
        raise ValueError(f"Unexpected duration: {duration}")
    if streams.get("audio", {}).get("codec_name") != "aac":
        raise ValueError("Expected AAC narration")
    if streams.get("subtitle", {}).get("codec_name") != "mov_text":
        raise ValueError("Expected a selectable MP4 subtitle track")
    captions = run("ffmpeg", "-v", "error", "-i", str(path), "-map", "0:s:0", "-f", "srt", "-")
    cues = re.findall(r"^\d{2}:\d{2}:\d{2},\d{3} --> (\d{2}:\d{2}:\d{2},\d{3})", captions, re.MULTILINE)
    if len(cues) != 4:
        raise ValueError(f"Expected four timed captions, found {len(cues)}")
    if cues[0] > "00:00:03,000":
        raise ValueError(f"Hook exceeds three seconds: {cues[0]}")
    run("ffmpeg", "-v", "error", "-xerror", "-i", str(path), "-map", "0:v", "-map", "0:a", "-f", "null", "-")
    audio = run("ffmpeg", "-v", "error", "-i", str(path), "-map", "0:a:0",
                "-af", "silencedetect=n=-40dB:d=0.1,ametadata=mode=print:file=-", "-f", "null", "-")
    total_silence = sum(float(value) for value in re.findall(r"lavfi.silence_duration=([0-9.]+)", audio))
    ends = [float(value) for value in re.findall(r"lavfi.silence_start=([0-9.]+)", audio)]
    completed = audio.count("lavfi.silence_end=")
    if len(ends) > completed:
        total_silence += duration - ends[-1]
    if duration - total_silence < duration / 4:
        raise ValueError("Narration is absent or mostly silent")
    return duration


if __name__ == "__main__":
    seconds = verify(Path(sys.argv[1]))
    print(f"1080x1920 H.264, {seconds:.3f}s, AAC narration, four subtitle cues, full decode passed")
