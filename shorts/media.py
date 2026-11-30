"""Generate original graphics, timed captions, and offline English narration."""

import json
import os
from pathlib import Path
import subprocess
import textwrap
from tempfile import TemporaryDirectory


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


def render(lesson, destination):
    destination = Path(destination).resolve()
    destination.mkdir(parents=True, exist_ok=True)
    ffmpeg = ("ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y")
    captions = []
    audio_inputs = []
    offset = 0.0
    for index, line in enumerate(lesson["script"], 1):
        voice = destination / f"voice-{index}.txt"
        voice.write_text(line, encoding="utf-8")
        wav = f"voice-{index}.wav"
        run(*ffmpeg, "-f", "lavfi", "-i", f"flite=textfile={voice.name}:voice=slt",
            "-af", "apad=pad_dur=0.35", "-ar", "48000", wav, cwd=destination)
        end = offset + float(probe(destination / wav)["format"]["duration"])
        captions.append((offset, end, "\n".join(textwrap.wrap(line, width=26))))
        audio_inputs.append(f"file '{wav}'")
        offset = end

    duration = min(39.0, max(21.0, offset))
    tempo = offset / duration
    cues = [
        f"{index}\n{timestamp(start / tempo)} --> {timestamp(end / tempo)}\n{words}"
        for index, (start, end, words) in enumerate(captions, 1)
    ]
    (destination / "captions.srt").write_text("\n\n".join(cues) + "\n", encoding="utf-8")
    (destination / "voice-list.txt").write_text("\n".join(audio_inputs) + "\n", encoding="utf-8")
    (destination / "title.txt").write_text("\n".join(textwrap.wrap(lesson["title"], 21)), encoding="utf-8")
    # Original procedural background and moving progress bar. No downloaded media.
    filters = (
        "format=yuv420p,"
        "drawbox=x=70:y=145:w=940:h=1610:color=0x16263d:t=fill,"
        "drawbox=x=110:y=235:w=860:h=8:color=0x59e1c3:t=fill,"
        "drawtext=font=DejaVu Sans:textfile=title.txt:expansion=none:"
        "fontcolor=white:fontsize=77:line_spacing=12:x=(w-tw)/2:y=430,"
        "drawtext=font=DejaVu Sans:text='ONE SMALL EXPERIMENT':"
        "fontcolor=0x59e1c3:fontsize=35:x=(w-tw)/2:y=295,"
        "drawbox=x=137:y=968:w=806:h=10:color=0x324966:t=fill,"
        f"drawtext=font=DejaVu Sans:text='■':fontcolor=0x59e1c3:fontsize=70:x=137+760*t/{duration}:y=928,"
        "subtitles=captions.srt:force_style='FontName=DejaVu Sans,FontSize=14,"
        "Alignment=2,MarginV=74,Outline=1,Shadow=0,PrimaryColour=&H00FFFFFF'"
    )
    output = destination / "short.mp4"
    with TemporaryDirectory(prefix="shorts-font-cache-") as cache:
        run(*ffmpeg, "-filter_threads", "2", "-f", "lavfi", "-i", "color=c=0x101827:s=1080x1920:r=24",
            "-f", "concat", "-safe", "0", "-i", "voice-list.txt", "-i", "captions.srt",
            "-map", "0:v", "-map", "1:a", "-map", "2:s", "-vf", filters,
            "-af", f"atempo={tempo:.8f},volume=1.5,alimiter=limit=0.9:latency=1",
            "-t", f"{duration:.3f}", "-c:v", "libx264", "-threads:v", "2", "-preset", "veryfast",
            "-crf", "22", "-c:a", "aac", "-b:a", "96k", "-c:s", "mov_text",
            "-metadata:s:s:0", "language=eng", "-movflags", "+faststart", output.name,
            cwd=destination, env={**os.environ, "XDG_CACHE_HOME": cache})
    return output
