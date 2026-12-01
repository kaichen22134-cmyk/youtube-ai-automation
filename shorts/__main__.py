"""Command-line entry points for demo production and the 30-day trial."""

import argparse
from collections import Counter
from datetime import date, datetime, timedelta
import hashlib
import json
import logging
import math
import os
from pathlib import Path
import statistics
import subprocess
import sys
from uuid import uuid4
from zoneinfo import ZoneInfo

from . import youtube
from .editorial import TOPICS, lesson_for
from .media import render


TRIAL_DAYS = 30
DAILY_UPLOAD_LIMIT = 2
TAIPEI = ZoneInfo("Asia/Taipei")


def write_json(path, data, *, compact=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, indent=None if compact else 2, ensure_ascii=False) + "\n", encoding="utf-8")
    temporary.replace(path)


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def today(now=None):
    return (datetime.now(TAIPEI) if now is None else now.astimezone(TAIPEI)).date()


def daily_upload_status(state, day):
    start = date.fromisoformat(state["start"])
    end = start + timedelta(days=TRIAL_DAYS)
    entries = [entry for entry in state["uploads"].values() if entry["day"] == day.isoformat()]
    uploaded = sum("video_id" in entry for entry in entries)
    next_day = day + timedelta(days=1)
    if day >= end or state.get("closed"):
        reason, next_day = "trial_ended", None
    elif day < start:
        reason, next_day = "trial_not_started", start
    elif len(entries) >= DAILY_UPLOAD_LIMIT:
        reason = "daily_limit_reached"
    elif entries:
        reason = "daily_batch_already_reserved"
    else:
        reason, next_day = "eligible", day
    if next_day is not None and next_day >= end:
        next_day = None
    return reason, uploaded, len(entries), next_day


def upload_status_line(state, day, *, batch_size=None):
    reason, uploaded, used, next_day = daily_upload_status(state, day)
    if batch_size and reason in {"daily_limit_reached", "daily_batch_already_reserved"}:
        reason = "batch_reserved"
    elif batch_size == 0 and reason == "eligible":
        reason, next_day = "no_eligible_lessons", None
    descriptions = {
        "trial_ended": "30 天試營運已結束",
        "trial_not_started": "試營運尚未開始",
        "daily_limit_reached": "今日兩部名額已占滿",
        "daily_batch_already_reserved": "今日已有批次，可能仍在等候核對",
        "batch_reserved": "本次已保留上傳批次",
        "no_eligible_lessons": "目前沒有未用過的合格教案",
        "eligible": "可建立今日批次",
    }
    available = DAILY_UPLOAD_LIMIT if reason == "eligible" else 0
    next_time = ("無" if next_day is None else
                 "現在（手動執行）" if next_day == day else f"{next_day} 00:00")
    return (f"台北日期（UTC+8） {day}｜原因 {descriptions[reason]} [{reason}]｜今日已確認上傳 {uploaded} 部｜"
            f"已占名額 {used}/{DAILY_UPLOAD_LIMIT}（待上傳或核對 {used - uploaded} 部）｜"
            f"剩餘可用名額 {available}｜下次可上傳（台北時間） {next_time}")


def observe_growth(evidence, previous):
    observed = {}
    stamp = None
    for rows in evidence.values():
        for row in rows:
            stamp = row["observed_at"]
            observed[row["id"]] = row["views"]
            baseline = previous.get("views", {}).get(row["id"])
            if baseline is None or baseline > row["views"]:
                continue
            days = (datetime.fromisoformat(stamp) - datetime.fromisoformat(previous["at"])).total_seconds() / 86400
            if 0.25 <= days <= 7:
                row["observation_days"] = round(days, 3)
                row["observed_growth_per_day"] = round((row["views"] - baseline) / days)
    # Keep a useful baseline through same-day retries and empty search results.
    if stamp and (not previous or (
        datetime.fromisoformat(stamp) - datetime.fromisoformat(previous["at"])
    ) >= timedelta(hours=6)):
        return {"at": stamp, "views": observed}
    return previous


def rank_topics(evidence, state):
    ranking = []
    for name in (*[topic.name for topic in TOPICS], youtube.OPEN_DISCOVERY):
        rows = sorted(evidence.get(name, []), key=lambda row: row["views_per_day"], reverse=True)
        pace = statistics.median([row["views_per_day"] for row in rows[:5]]) if rows else 0
        competition = sum(row["views_per_day"] >= 1000 for row in rows)
        changes = [row["observed_growth_per_day"] for row in rows if "observed_growth_per_day" in row]
        growth = statistics.median(sorted(changes, reverse=True)[:5]) if changes else None
        feedback = []
        retention = []
        for entry in state["uploads"].values():
            if entry["topic"] != name or "video_id" not in entry:
                continue
            # Compare fixed-age observations to avoid favoring older uploads.
            for day, snapshot in sorted(state["metrics"].items(), reverse=True):
                age = (date.fromisoformat(day) - date.fromisoformat(entry["day"])).days
                views = snapshot.get(entry["video_id"], {}).get("viewCount")
                if 2 <= age <= 4 and views is not None:
                    likes = snapshot[entry["video_id"]].get("likeCount", 0)
                    comments = snapshot[entry["video_id"]].get("commentCount", 0)
                    feedback.append((views + min(views, likes + comments) * 2) / age)
                    avg = snapshot[entry["video_id"]].get("averageViewDuration")
                    if avg is not None and views > 0:
                        retention.append(avg)
                    break
        bonus = min(1.0, math.log10(1 + statistics.median(feedback)) / 4) if feedback else 0
        if retention:
            bonus += min(0.25, statistics.median(retention) / 160)
        trend = math.log10(1 + growth) if growth is not None else math.log10(1 + pace)
        score = 0.65 * trend + 0.35 * math.log10(1 + pace) - math.log10(1 + competition) / 2 + bonus
        ranking.append({
            "topic": name, "score": round(score, 4), "sample_count": len(rows),
            "top_five_median_views_per_day": pace, "competition_count": competition,
            "observed_growth_per_day": growth, "growth_sample_count": len(changes),
            "performance_bonus": round(bonus, 4), "sources": rows,
        })
    broad = ranking.pop()
    broad["category_counts"] = dict(Counter(row.get("category_id", "unknown") for row in broad["sources"]))
    return sorted(ranking, key=lambda row: (-row["score"], row["topic"])) + [broad]


def select_lessons(ranking, uploads):
    topics = {topic.name: topic for topic in TOPICS}
    lessons = []
    for row in ranking:
        topic = topics.get(row["topic"])
        if topic is None:
            continue
        for ordinal in range(len(topic.methods) * len(topic.examples)):
            lesson = lesson_for(topic, ordinal)
            if lesson["id"] not in uploads:
                lesson["research_basis"] = "matched_candidates" if row["sample_count"] else "editorial_fallback"
                lesson["matched_candidate_count"] = row["sample_count"]
                lessons.append(lesson)
                break
        if len(lessons) == DAILY_UPLOAD_LIMIT:
            return lessons
    return lessons


def produce(lesson, output, trial_id=None):
    marker = f"Trial reference: {trial_id or 'preview'}/{lesson['id']}"
    lesson["description"] = (
        f"{lesson['summary']}\n\n{marker}\n#Shorts"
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
        lessons = [lesson_for(TOPICS[0], 0), lesson_for(next(topic for topic in TOPICS if topic.name == "Photography"), 0)]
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
    snapshot = youtube.sync_statistics(state, token)
    if os.environ.get("SHORTS_ANALYTICS_ENABLED") == "true":
        through = datetime.now(ZoneInfo("America/Los_Angeles")).date() - timedelta(days=1)
        try:
            analytics = youtube.analytics_statistics(state, token, through)
        except youtube.APIError as error:
            logging.warning("Analytics unavailable (%s); continuing with Data API statistics", error)
        else:
            for video, values in analytics.items():
                snapshot.setdefault(video, {}).update(values)
    previous = state["metrics"].get(day.isoformat(), {})
    for video, values in snapshot.items():
        previous.setdefault(video, {}).update(values)
    state["metrics"][day.isoformat()] = previous
    cutoff = (day - timedelta(days=29)).isoformat()
    state["metrics"] = {stamp: values for stamp, values in state["metrics"].items() if stamp >= cutoff}
    reason, _, _, _ = daily_upload_status(state, day)
    batch = []
    if reason == "trial_ended":
        state["closed"] = True
    if reason == "eligible":
        evidence = youtube.discover(TOPICS, key)
        baseline_path = state_path.with_name("candidates.json")
        prior = read_json(baseline_path) if baseline_path.exists() else {}
        baseline = observe_growth(evidence, prior)
        if baseline and baseline != prior:
            write_json(baseline_path, baseline, compact=True)
        ranking = rank_topics(evidence, state)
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
    write_json(state_path, state, compact=True)
    report(state, output, day=day, batch_size=len(batch))
    logging.info("Reserved %d upload(s) for this run. %s", len(batch),
                 upload_status_line(state, day, batch_size=len(batch)))


def upload(state_path, output, run_id):
    if os.environ.get("SHORTS_EMERGENCY_STOP") == "true":
        raise ValueError("Private uploads have been paused")
    state = read_json(state_path)
    if state["batch"]["run"] != run_id:
        raise ValueError("Current run does not own the prepared batch")
    lessons = state["batch"]["lessons"]
    if not lessons:
        logging.info("No transfers: this run has no reserved videos")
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
        day = today()
        reason, _, used, _ = daily_upload_status(state, day)
        if entry["day"] != day.isoformat() or reason in {"trial_ended", "trial_not_started"}:
            logging.warning("Skipped transfer: reservation is outside its Taipei upload date. %s",
                            upload_status_line(state, day))
            report(state, output, day=day)
            return
        if used > DAILY_UPLOAD_LIMIT:
            raise ValueError("Trial ledger exceeds the daily upload limit")
        entry["status"] = "uncertain"
        write_json(state_path, state, compact=True)
        logging.info("Uploading %s as private", lesson_id)
        try:
            video_id = youtube.upload_private(video, lesson, token)
        except youtube.APIError:
            logging.warning("Transfer for %s was not confirmed; reservation retained for reconciliation", lesson_id)
            report(state, output, day=day)
            raise
        entry.update(status="uploaded", video_id=video_id)
        write_json(state_path, state, compact=True)
        report(state, output, day=day)
        logging.info("Private transfer confirmed. %s", upload_status_line(state, day))


def report(state, output, *, day=None, batch_size=None):
    day = day or today()
    elapsed = max(0, (day - date.fromisoformat(state["start"])).days + 1)
    entries = state["uploads"]
    active_days = {row["day"] for row in entries.values()}
    labels = {"viewCount": "觀看", "likeCount": "按讚", "commentCount": "留言",
              "estimatedMinutesWatched": "估計觀看分鐘", "averageViewDuration": "平均觀看秒數"}
    totals_fields = tuple(labels)[:-1]
    latest = {}
    for _, snapshot in sorted(state["metrics"].items()):
        for video, values in snapshot.items():
            latest.setdefault(video, {}).update(values)
    totals = {
        name: [values[name] for values in latest.values() if name in values]
        for name in totals_fields
    }
    lines = [
        "# 30 天試營運報告", "",
        f"- 起始日（台北時間） {state['start']}",
        f"- {upload_status_line(state, day, batch_size=batch_size)}",
        f"- 目前進度 {min(elapsed, TRIAL_DAYS)} / {TRIAL_DAYS} 天",
        f"- 已取得私人上傳影片 ID {sum('video_id' in row for row in entries.values())} 部",
        f"- 保留或待核對 {sum('video_id' not in row for row in entries.values())} 部",
        f"- 有保留上傳名額的天數 {len(active_days)} / {min(elapsed, TRIAL_DAYS)} 天",
        "- 觀看、按讚及留言及觀看時間僅列出 API 有回傳的數值。缺值顯示「—」。私人影片數據無法代表公開流量。",
    ]
    for name in totals_fields:
        label = labels[name]
        values = totals[name]
        lines.append(f"- 最新已知{label}合計 {sum(values) if values else '—'}（涵蓋 {len(values)} 部）")
    lines.extend([
        "", "| 日期 | 題材 | 影片或狀態 | 最近有資料日期 | 觀看 | 按讚 | 留言 | 估計觀看分鐘 | 平均觀看秒數 |",
        "| --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: |",
    ])
    for lesson, entry in sorted(entries.items(), key=lambda pair: (pair[1]["day"], pair[0])):
        video = entry.get("video_id")
        observations = [(day, snapshot[video]) for day, snapshot in sorted(state["metrics"].items())
                        if video in snapshot]
        observed_day = observations[-1][0] if observations else "—"
        values = latest.get(video, {})
        result = f"https://www.youtube.com/watch?v={video}" if video else f"{lesson} ({entry['status']})"
        lines.append(f"| {entry['day']} | {entry['topic']} | {result} | {observed_day} | "
                     + " | ".join(str(values.get(name, "—"))
                                  for name in labels) + " |")

    lines.extend(["", "## 題材分析與優化", "",
                  "排序優先使用兩次觀測的日成長，缺樣本時用發布以來的觀看速度估計。競爭度及發布後第 2 至 4 天的頻道資料也會影響排序。", "",
                  "| 題材 | 最近一次分數 | 樣本 | 有成長樣本 | 高流量競爭樣本 | 頻道回饋加分 |",
                  "| --- | ---: | ---: | ---: | ---: | ---: |"])
    if state["research"]:
        for row in state["research"][max(state["research"])]:
            lines.append(f"| {row['topic']} | {row['score']} | {row['sample_count']} | "
                         f"{row.get('growth_sample_count', '—')} | {row['competition_count']} | {row['performance_bonus']} |")
    output.mkdir(parents=True, exist_ok=True)
    (output / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    batch = state.get("batch", {})
    write_json(output / "upload-results.json", {
        "run": batch.get("run"),
        "taipei_date": day.isoformat(),
        "results": [{"lesson": lesson, "status": entries[lesson]["status"]}
                    for lesson in batch.get("lessons", [])],
    })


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
    except (youtube.APIError, ValueError, OSError, subprocess.CalledProcessError) as exc:
        logging.error("%s", exc)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
