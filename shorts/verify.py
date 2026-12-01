"""Inspect the final encoded clip before it can enter the upload ledger."""

from pathlib import Path
import re
import subprocess
import sys

from .media import CAPTION_WIDTH, caption_font, probe, run


SAMPLE_WIDTH = 96
SAMPLE_HEIGHT = 170
SAMPLE_FPS = 4


def seconds(value):
    hours, minutes, seconds = value.replace(",", ".").split(":")
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)


def caption_cues(track):
    result = []
    for block in re.split(r"\n\s*\n", track.strip()):
        fields = block.splitlines()
        if len(fields) < 3 or " --> " not in fields[1]:
            raise ValueError("Invalid embedded subtitle cue")
        start, end = (seconds(value) for value in fields[1].split(" --> "))
        result.append((start, end, fields[2:]))
    return result


def caption_issues(cues, duration, script):
    if len(cues) < 4:
        return ["字幕不完整，至少需要四段"]
    errors = []
    if cues[0][0] > 0.10 or cues[0][1] > 2:
        errors.append("鉤子須從開頭開始並在兩秒內完成")
    if script and " ".join(" ".join(lines) for _, _, lines in cues).split() != " ".join(script).split():
        errors.append("字幕文字與原創腳本不一致")
    previous = 0.0
    for index, (start, end, lines) in enumerate(cues):
        if start < previous - 0.025 or start - previous > 0.55 or end <= start or end > duration + 0.10:
            errors.append(f"第 {index + 1} 段字幕時間不連續或超界")
        previous = end
        if len(lines) > 2 or any(caption_font(index == 0).getlength(line) > CAPTION_WIDTH for line in lines):
            errors.append(f"第 {index + 1} 段字幕超出安全範圍")
        if end > start and len(" ".join(lines)) / (end - start) > 29:
            errors.append(f"第 {index + 1} 段字幕閱讀速度超限")
    if previous < duration - 4.5:
        errors.append("結尾缺少字幕與敘事")
    return errors


def silence_ranges(log, duration):
    points = re.findall(r"silence_(start|end): (-?[0-9.]+)", log)
    intervals = []
    start = None
    for edge, value in points:
        when = max(0.0, min(duration, float(value)))
        if edge == "start":
            start = when
        elif start is not None:
            intervals.append((start, when))
            start = None
    if start is not None:
        intervals.append((start, duration))
    return intervals


def audio_issues(cues, duration, silence):
    errors = []
    if any(end - start > (4.5 if end >= duration - 0.15 else 1.6) for start, end in silence):
        errors.append("無聲片段過長")
    if duration - sum(end - start for start, end in silence) < duration * 0.38:
        errors.append("有效配音比例不足")
    for index, (start, end, _) in enumerate(cues):
        quiet = sum(max(0, min(end, right) - max(start, left)) for left, right in silence)
        if end > start and quiet / (end - start) > 0.68:
            errors.append(f"第 {index + 1} 段字幕大部分沒有相應配音")
    return errors


def sample_issues(raw, cues):
    size = SAMPLE_WIDTH * SAMPLE_HEIGHT
    frames = [raw[i:i + size] for i in range(0, len(raw), size) if len(raw[i:i + size]) == size]
    if len(frames) < 2 * SAMPLE_FPS:
        return ["無法取得足夠畫格"]
    errors = []
    # Sample just the illustration, excluding headings, progress, and subtitles.
    area = slice(55 * SAMPLE_WIDTH, 103 * SAMPLE_WIDTH)
    samples = frames[::SAMPLE_FPS]
    comparisons = list(zip(samples, samples[1:]))
    changes = sum(sum(abs(a - b) >= 6 for a, b in zip(old[area], new[area])) >= 32
                  for old, new in comparisons)
    if changes < max(2, len(comparisons) * 0.16):
        errors.append("圖解畫面重複過多")
    for index, (start, end, _) in enumerate(cues):
        sample = min(len(frames) - 1, round((start + end) / 2 * SAMPLE_FPS))
        region = frames[sample][112 * SAMPLE_WIDTH:155 * SAMPLE_WIDTH]
        if sum(value >= 125 for value in region) < 5:
            errors.append(f"畫面未找到第 {index + 1} 段燒錄字幕")
    return errors


def inspect_quality(path, script=None):
    details = probe(path)
    streams = {stream["codec_type"]: stream for stream in details["streams"]}
    video = streams.get("video", {})
    duration = float(details["format"]["duration"])
    if (video.get("width"), video.get("height"), video.get("codec_name")) != (1080, 1920, "h264"):
        raise ValueError("須為 1080×1920 H.264 影片")
    if not 20 <= duration <= 40:
        raise ValueError(f"影片長度超界 ({duration} 秒)")
    if streams.get("audio", {}).get("codec_name") != "aac":
        raise ValueError("缺少 AAC 英文配音")
    if streams.get("subtitle", {}).get("codec_name") != "mov_text":
        raise ValueError("缺少可選 MP4 字幕")
    track = run("ffmpeg", "-v", "error", "-i", str(path), "-map", "0:s:0", "-f", "srt", "-")
    cues = caption_cues(track)
    errors = caption_issues(cues, duration, script)
    audio = streams["audio"]
    if abs(float(video.get("start_time", 0)) - float(audio.get("start_time", 0))) > 0.15 or (
        abs(float(video.get("duration", duration)) - float(audio.get("duration", duration))) > 0.20
    ):
        errors.append("音軌與影像的起訖偏差過大")

    video_scan = subprocess.run([
        "ffmpeg", "-nostdin", "-v", "info", "-xerror", "-filter_threads", "1", "-i", str(path),
        "-map", "0:v:0", "-vf",
        f"blackdetect=d=0.20:pix_th=0.025:pic_th=0.98,fps={SAMPLE_FPS},scale={SAMPLE_WIDTH}:{SAMPLE_HEIGHT},format=gray",
        "-c:v", "rawvideo", "-threads:v", "1", "-f", "rawvideo", "-",
    ], capture_output=True, check=True)
    if b"black_start:" in video_scan.stderr:
        errors.append("偵測到至少 0.2 秒黑畫面")
    errors.extend(sample_issues(video_scan.stdout, cues))
    audio_scan = subprocess.run([
        "ffmpeg", "-nostdin", "-v", "info", "-xerror", "-i", str(path), "-map", "0:a:0",
        "-af", "silencedetect=n=-40dB:d=0.08", "-f", "null", "-",
    ], capture_output=True, check=True)
    errors.extend(audio_issues(cues, duration, silence_ranges(audio_scan.stderr.decode(), duration)))
    return {"passed": not errors, "errors": errors, "duration_seconds": duration, "subtitle_cues": len(cues),
            "checks": ["影音完整解碼", "字幕尺寸與閱讀速度", "字幕與配音時間", "黑畫面", "無聲片段",
                       "燒錄字幕", "圖解動態", "內容完整性"]}


def verify(path):
    result = inspect_quality(path)
    if not result["passed"]:
        raise ValueError("；".join(result["errors"]))
    return result["duration_seconds"]


if __name__ == "__main__":
    clip_duration = verify(Path(sys.argv[1]))
    print(f"1080x1920 H.264, {clip_duration:.3f}s, media quality checks passed")
