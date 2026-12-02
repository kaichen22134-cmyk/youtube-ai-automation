"""Generate original graphics, timed captions, and offline English narration."""

import json
import math
import os
from pathlib import Path
import subprocess
from functools import lru_cache

from PIL import ImageFont
from tempfile import TemporaryDirectory

from .storyboard import build_storyboard
from .visuals import PALETTES, SIZE, frame


def run(*args, cwd=None, env=None):
    return subprocess.check_output(args, cwd=cwd, env=env, text=True)


def probe(path):
    return json.loads(run(
        "ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", str(path)
    ))


def timestamp(seconds):
    minutes, remainder = divmod(round(seconds * 1000), 60_000)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02}:{minutes:02}:{remainder // 1000:02},{remainder % 1000:03}"


CAPTION_WIDTH = 278


@lru_cache
def caption_font(hook=False):
    return ImageFont.truetype("DejaVuSans-Bold.ttf" if hook else "DejaVuSans.ttf", 22 if hook else 21)


def caption_chunks(text, hook=False):
    font = caption_font(hook)
    lines = []
    line = ""
    for word in text.split():
        combined = f"{line} {word}".strip()
        if line and font.getlength(combined) > CAPTION_WIDTH:
            lines.append(line)
            line = word
        else:
            line = combined
    if line:
        lines.append(line)
    # Keep sentence endings as natural synthesis breaks when they line up.
    chunks = []
    index = 0
    while index < len(lines):
        count = 1 if lines[index].endswith((".", "!", "?")) else 2
        chunks.append("\n".join(lines[index:index + count]))
        index += count
    if len(chunks) > 1 and len(chunks[-1].split()) < 4:
        previous = chunks[-2].splitlines()
        tail = chunks[-1]
        while len(tail.split()) < 4 and len(previous[-1].split()) > 1:
            remaining, word = previous[-1].rsplit(" ", 1)
            candidate = f"{word} {tail}"
            if font.getlength(candidate) > CAPTION_WIDTH:
                break
            previous[-1], tail = remaining, candidate
        chunks[-2], chunks[-1] = "\n".join(previous), tail
    return chunks


def burn_captions(destination, lesson, captions, tempo):
    accent = PALETTES[lesson["topic"]][1][1:]
    bgr = accent[4:] + accent[2:4] + accent[:2]
    # ASS uses H:MM:SS.cc timestamps and BGR color. The SRT remains unstyled.
    header = """[Script Info]
ScriptType: v4.00+
PlayResX: 360
PlayResY: 640
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Normal,DejaVu Sans,21,&H00FFFFFF,&H00000000,&H00101420,&H00101420,0,0,0,0,100,100,0,0,1,2,0,2,30,30,98
Style: Hook,DejaVu Sans,22,&H00""" + bgr + """,&H00000000,&H00101420,&H00101420,-1,0,0,0,100,100,0,0,1,2,0,2,30,30,98

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    events = []
    for index, (start, end, words) in enumerate(captions):
        start_time = timestamp(start / tempo).replace(",", ".")[1:-1]
        end_time = timestamp(end / tempo).replace(",", ".")[1:-1]
        style = "Hook" if index == 0 else "Normal"
        text = words.replace("\n", r"\N")
        events.append(f"Dialogue: 0,{start_time},{end_time},{style},,0,0,0,,{text}")
    (destination / "captions.ass").write_text(header + "\n".join(events) + "\n", encoding="utf-8")


def render(lesson, destination):
    destination = Path(destination).resolve()
    destination.mkdir(parents=True, exist_ok=True)
    ffmpeg = ("ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y")
    captions = []
    audio_inputs = []
    offset = 0.0
    scene_ends = []
    for beat, line in enumerate(lesson["script"]):
        chunks = caption_chunks(line, hook=beat == 0)
        for chunk_index, words in enumerate(chunks):
            index = len(captions) + 1
            voice = destination / f"voice-{index}.txt"
            voice.write_text(words.replace("\n", " "), encoding="utf-8")
            raw = f"raw-{index}.wav"
            wav = f"voice-{index}.wav"
            run(*ffmpeg, "-f", "lavfi", "-i", f"flite=textfile={voice.name}:voice=slt", raw, cwd=destination)
            spoken = float(probe(destination / raw)["format"]["duration"])
            if not math.isfinite(spoken) or spoken <= 0:
                raise ValueError(f"Narration cue {index} has no positive duration")
            if beat == 0:
                pace, pause = max(1.0, spoken / 1.78), 0.08
            else:
                phrase_end = words.endswith((".", "!", "?"))
                pace = min(0.99, spoken * 23 / len(words))
                pause = 0.15 if phrase_end else 0.06
                if chunk_index == len(chunks) - 1:
                    pause += 0.10
            run(*ffmpeg, "-i", raw, "-af", f"atempo={max(0.5, pace)},apad=pad_dur={pause}", "-ar", "48000",
                wav, cwd=destination)
            end = offset + float(probe(destination / wav)["format"]["duration"])
            if not math.isfinite(end) or end <= offset:
                raise ValueError(f"Narration cue {index} has no positive duration")
            captions.append((offset, end, words))
            audio_inputs.append(f"file '{wav}'")
            offset = end
        scene_ends.append(offset)
    duration = min(39.0, max(20.0, offset))
    tempo = max(1.0, offset / duration)
    # Keep the synthesized cadence and extend the last visual beat on short reads.
    cues = [
        f"{index}\n{timestamp(start / tempo)} --> {timestamp(end / tempo)}\n{words}"
        for index, (start, end, words) in enumerate(captions, 1)
    ]
    (destination / "captions.srt").write_text("\n\n".join(cues) + "\n", encoding="utf-8")
    (destination / "voice-list.txt").write_text("\n".join(audio_inputs) + "\n", encoding="utf-8")
    burn_captions(destination, lesson, captions, tempo)
    filters = "scale=1080:1920:flags=bicubic,format=yuv420p,ass=captions.ass"
    output = destination / "short.mp4"
    with TemporaryDirectory(prefix="shorts-font-cache-") as cache:
        command = (*ffmpeg, "-filter_threads", "2", "-f", "rawvideo", "-pixel_format", "rgb24",
                   "-video_size", f"{SIZE[0]}x{SIZE[1]}", "-framerate", "24", "-i", "pipe:0",
                   "-f", "concat", "-safe", "0", "-i", "voice-list.txt", "-i", "captions.srt",
                   "-map", "0:v", "-map", "1:a", "-map", "2:s", "-vf", filters,
                   "-af", f"atempo={tempo:.8f},highpass=f=85,loudnorm=I=-17:TP=-2:LRA=7,apad",
                   "-t", f"{duration:.3f}", "-c:v", "libx264", "-threads:v", "2", "-preset", "veryfast",
                   "-crf", "23", "-maxrate", "290k", "-bufsize", "300k", "-c:a", "aac", "-ar", "48000",
                   "-b:a", "64k", "-c:s", "mov_text",
                   "-metadata:s:s:0", "language=eng", "-movflags", "+faststart", output.name)
        with subprocess.Popen(command, stdin=subprocess.PIPE, cwd=destination,
                              env={**os.environ, "XDG_CACHE_HOME": cache}) as process:
            try:
                for index in range(round(duration * 24)):
                    current = index / 24
                    scene = sum(end / tempo <= current for end in scene_ends[:-1])
                    start = scene_ends[scene - 1] if scene else 0
                    end = scene_ends[scene]
                    progress = (current * tempo - start) / (end - start)
                    process.stdin.write(frame(lesson, scene, progress, current / duration))
                process.stdin.close()
            except BrokenPipeError:
                process.stdin.close()
            if process.wait():
                raise subprocess.CalledProcessError(process.returncode, command)
    storyboard = build_storyboard(lesson, scene_ends, captions, duration, tempo)
    (destination / "storyboard.json").write_text(json.dumps(storyboard, indent=2) + "\n", encoding="utf-8")
    return output
