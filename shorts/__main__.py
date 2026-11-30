"""Command-line entry points for demo production and the 30-day trial."""

import argparse
from datetime import date, datetime
import hashlib
import json
import logging
import math
import os
from pathlib import Path
import statistics
import sys
from uuid import uuid4
from zoneinfo import ZoneInfo

from . import youtube
from .editorial import TOPICS, lesson_for
from .media import render


TRIAL_DAYS = 30


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    temporary.replace(path)


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def today():
    return datetime.now(ZoneInfo("Asia/Taipei")).date()


def rank_topics(evidence, state):
    ranking = []
    for topic in TOPICS:
        rows = sorted(evidence[topic.name], key=lambda row: row["views_per_day"], reverse=True)
        pace = statistics.median([row["views_per_day"] for row in rows[:5]]) if rows else 0
        competition = sum(row["views_per_day"] >= 1000 for row in rows)
        feedback = []
        for entry in state["uploads"].values():
            if entry["topic"] != topic.name or "video_id" not in entry:
                continue
            # Compare fixed-age observations to avoid favoring older uploads.
            for day, snapshot in sorted(state["metrics"].items()):
                age = (date.fromisoformat(day) - date.fromisoformat(entry["day"])).days
                views = snapshot.get(entry["video_id"], {}).get("viewCount")
                if 2 <= age <= 4 and views is not None:
                    feedback.append(views / age)
                    break
        bonus = min(1.0, math.log10(1 + statistics.median(feedback)) / 4) if feedback else 0
        score = math.log10(1 + pace) - math.log10(1 + competition) / 2 + bonus
        ranking.append({
            "topic": topic.name, "score": round(score, 4), "sample_count": len(rows),
            "top_five_median_views_per_day": pace, "competition_count": competition,
            "performance_bonus": round(bonus, 4), "sources": rows,
        })
    return sorted(ranking, key=lambda row: (-row["score"], row["topic"]))


def select_lessons(ranking, uploads):
    topics = {topic.name: topic for topic in TOPICS}
    lessons = []
    for row in ranking:
        topic = topics[row["topic"]]
        for ordinal in range(len(topic.methods) * len(topic.examples)):
            lesson = lesson_for(topic, ordinal)
            if lesson["id"] not in uploads:
                lessons.append(lesson)
                break
        if len(lessons) == 2:
            return lessons
    return lessons


def produce(lesson, output, trial_id=None):
    marker = f"Trial reference: {trial_id or 'preview'}/{lesson['id']}"
    lesson["description"] = (
        f"An original experiment about {lesson['topic'].lower()}. "
        f"Try it and record what you observe.\n\n{marker}\n#Shorts"
    )
    folder = output / lesson["id"]
    logging.info("Rendering %s", lesson["id"])
    video = render(lesson, folder)
    write_json(folder / "metadata.json", lesson)
    return video


def demo(output, live_research=False):
    state = {"uploads": {}, "metrics": {}}
    if live_research:
        ranking = rank_topics(youtube.discover(TOPICS, required_key()), state)
        write_json(output / "research.json", ranking)
        lessons = select_lessons(ranking, {})
    else:
        lessons = [lesson_for(TOPICS[0], 0)]
    receipts = []
    for lesson in lessons:
        video = produce(lesson, output)
        receipts.append({
            "mode": "mock", "lesson": lesson["id"], "privacy": "private",
            "sha256": digest(video),
        })
    write_json(output / "mock-uploads.json", receipts)


def required_key():
    key = os.environ.get("YOUTUBE_API_KEY")
    if not key:
        raise youtube.APIError("Missing secret: YOUTUBE_API_KEY")
    return key


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def prepare(state_path, output, run_id, initialize):
    day = today()
    if state_path.exists():
        state = read_json(state_path)
    elif initialize:
        state = {"start": day.isoformat(), "trial_id": uuid4().hex, "uploads": {}, "metrics": {}, "research": {}}
    else:
        raise ValueError("Trial state missing. Restore it or initialize an entirely new trial explicitly.")

    key = required_key()
    token = youtube.credentials()
    channel, playlist = youtube.own_channel(token)
    if state.setdefault("channel", channel) != channel:
        raise ValueError("OAuth channel does not match the initialized trial")
    youtube.reconcile(state, playlist, token)
    state["metrics"][day.isoformat()] = youtube.sync_statistics(state, token)
    elapsed = (day - date.fromisoformat(state["start"])).days
    batch = []
    if elapsed >= TRIAL_DAYS:
        state["closed"] = True
    if 0 <= elapsed < TRIAL_DAYS and not any(
        entry["day"] == day.isoformat() for entry in state["uploads"].values()
    ):
        ranking = rank_topics(youtube.discover(TOPICS, key), state)
        state["research"] = {
            day.isoformat(): [{key: value for key, value in row.items() if key != "sources"} for row in ranking]
        }
        write_json(output / "research.json", ranking)
        for lesson in select_lessons(ranking, state["uploads"]):
            path = produce(lesson, output, state["trial_id"])
            state["uploads"][lesson["id"]] = {
                "status": "reserved", "topic": lesson["topic"], "day": day.isoformat(),
                "run": run_id, "sha256": digest(path),
            }
            batch.append(lesson["id"])
    state["batch"] = {"run": run_id, "lessons": batch}
    write_json(state_path, state)
    report(state, output)
    logging.info("Reserved %d upload(s) for this run", len(batch))


def upload(state_path, output, run_id):
    state = read_json(state_path)
    if state["batch"]["run"] != run_id:
        raise ValueError("Current run does not own the prepared batch")
    lessons = state["batch"]["lessons"]
    if not lessons:
        return
    token = youtube.credentials()
    channel, _ = youtube.own_channel(token)
    if state["channel"] != channel:
        raise ValueError("OAuth channel does not match the initialized trial")
    for lesson_id in lessons:
        entry = state["uploads"][lesson_id]
        if entry["run"] != run_id or entry["status"] != "reserved":
            raise ValueError("Upload reservation already used or owned by another run")
        folder = output / lesson_id
        video = folder / "short.mp4"
        if digest(video) != entry["sha256"]:
            raise ValueError("Prepared media digest does not match")
        lesson = read_json(folder / "metadata.json")
        if lesson["id"] != lesson_id:
            raise ValueError("Prepared metadata does not match")
        entry["status"] = "uncertain"
        write_json(state_path, state)
        logging.info("Uploading %s as private", lesson_id)
        try:
            video_id = youtube.upload_private(video, lesson, token)
        except youtube.APIError:
            report(state, output)
            raise
        entry.update(status="uploaded", video_id=video_id)
        write_json(state_path, state)
        report(state, output)


def report(state, output):
    elapsed = max(0, (today() - date.fromisoformat(state["start"])).days + 1)
    entries = state["uploads"]
    active_days = {row["day"] for row in entries.values()}
    latest = {}
    for _, snapshot in sorted(state["metrics"].items()):
        latest.update(snapshot)
    totals = {
        name: [values[name] for values in latest.values() if name in values]
        for name in ("viewCount", "likeCount", "commentCount")
    }
    lines = [
        "# 30 天試營運報告", "",
        f"- 起始日（台北時間） {state['start']}",
        f"- 目前進度 {min(elapsed, TRIAL_DAYS)} / {TRIAL_DAYS} 天",
        f"- 已取得私人上傳影片 ID {sum('video_id' in row for row in entries.values())} 部",
        f"- 保留或待核對 {sum('video_id' not in row for row in entries.values())} 部",
        f"- 有保留上傳名額的天數 {len(active_days)} / {min(elapsed, TRIAL_DAYS)} 天",
        "- 觀看、按讚及留言僅列出 API 有回傳的數值。私人影片數據無法代表公開流量。",
    ]
    for name, label in (("viewCount", "觀看"), ("likeCount", "按讚"), ("commentCount", "留言")):
        values = totals[name]
        lines.append(f"- 最新已知{label}合計 {sum(values) if values else '—'}（涵蓋 {len(values)} 部）")
    lines.extend([
        "", "| 日期 | 題材 | 影片或狀態 | 最新觀測日期 | 觀看 | 按讚 | 留言 |",
        "| --- | --- | --- | --- | ---: | ---: | ---: |",
    ])
    for lesson, entry in sorted(entries.items(), key=lambda pair: (pair[1]["day"], pair[0])):
        video = entry.get("video_id")
        observations = [(day, snapshot[video]) for day, snapshot in sorted(state["metrics"].items())
                        if video in snapshot]
        day, values = observations[-1] if observations else ("—", {})
        result = f"https://www.youtube.com/watch?v={video}" if video else f"{lesson} ({entry['status']})"
        lines.append(f"| {entry['day']} | {entry['topic']} | {result} | {day} | "
                     + " | ".join(str(values.get(name, "—"))
                                  for name in ("viewCount", "likeCount", "commentCount")) + " |")

    lines.extend(["", "## 題材分析與優化", "",
                  "排序使用最近樣本觀看速度、競爭樣本數及發布後第 2 至 4 天的頻道資料。", "",
                  "| 題材 | 最近一次分數 | 樣本 | 高流量競爭樣本 | 頻道回饋加分 |",
                  "| --- | ---: | ---: | ---: | ---: |"])
    if state["research"]:
        for row in state["research"][max(state["research"])]:
            lines.append(f"| {row['topic']} | {row['score']} | {row['sample_count']} | "
                         f"{row['competition_count']} | {row['performance_bonus']} |")
    output.mkdir(parents=True, exist_ok=True)
    (output / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("demo", "research", "prepare", "upload", "report"))
    parser.add_argument("--output", type=Path, default=Path("output"))
    parser.add_argument("--state", type=Path, default=Path("state/trial.json"))
    parser.add_argument("--run-id")
    parser.add_argument("--initialize", action="store_true")
    args = parser.parse_args()
    if args.command in {"prepare", "upload"} and not args.run_id:
        parser.error("--run-id is required for trial operations")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        if args.command in {"demo", "research"}:
            demo(args.output, live_research=args.command == "research")
        elif args.command == "prepare":
            prepare(args.state, args.output, args.run_id, args.initialize)
        elif args.command == "upload":
            upload(args.state, args.output, args.run_id)
        else:
            report(read_json(args.state), args.output)
    except (youtube.APIError, ValueError, OSError) as exc:
        logging.error("%s", exc)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
