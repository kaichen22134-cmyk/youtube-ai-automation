"""Command-line entry points for demo production and the 30-day trial."""

import argparse
from collections import Counter
from datetime import date, datetime, timedelta
import hashlib
import json
import logging
import math
import os
import re
from pathlib import Path
import statistics
import subprocess
import sys
from uuid import uuid4
from zoneinfo import ZoneInfo

from . import youtube
from .editorial import TOPICS, lesson_for
from .media import render
from .narratives import DEMO_TOPICS, STORIES
from .relevance import method_matches
from .verify import inspect_quality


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


def observation_history(document):
    if "snapshots" in document:
        return document["snapshots"]
    return [document] if "at" in document and "views" in document else []


def follow_up_ids(document, history_limit=25):
    history = observation_history(document)
    if not history:
        return []
    # Track a fixed panel while the clips qualify, instead of selecting new
    # follow-ups from the viral list on every run.
    panel = document.get("panel", [])
    counts = history[-1]["views"]
    prioritized = sorted(counts, key=lambda video: (-counts[video], video))
    return list(dict.fromkeys([*panel, *prioritized]))[:history_limit]


def observe_growth(evidence, previous):
    rows = [row for group in evidence.values() for row in group]
    if not rows:
        return previous
    stamp = rows[0]["observed_at"]
    now = datetime.fromisoformat(stamp)
    history = [sample for sample in observation_history(previous)
               if timedelta(hours=6) <= now - datetime.fromisoformat(sample["at"]) <= timedelta(days=7)]
    observed = {row["id"]: row["views"] for row in rows}
    for row in rows:
        usable = []
        for sample in history:
            if row["id"] not in sample["views"]:
                continue
            views = sample["views"][row["id"]]
            if usable and views < usable[-1][1]:
                usable.clear()
            usable.append((sample["at"], views))
        row["observation_count"] = 1
        if usable and row["views"] >= usable[-1][1]:
            start, count = usable[0]
            days = (now - datetime.fromisoformat(start)).total_seconds() / 86400
            row.update(observation_count=len(usable) + 1, observation_days=round(days, 3),
                       observed_growth_per_day=round((row["views"] - count) / days))
    prior = observation_history(previous)
    if prior and now - datetime.fromisoformat(prior[-1]["at"]) < timedelta(hours=6):
        return previous
    panel = [video for video in follow_up_ids(previous) if video in observed]
    updated = {"snapshots": [*history[-7:], {"at": stamp, "views": observed}], "panel": panel}
    updated["panel"] = follow_up_ids(updated)
    return updated


def rank_topics(evidence, state):
    ranking = []
    for name in (*[topic.name for topic in TOPICS], youtube.OPEN_DISCOVERY):
        rows = sorted(evidence.get(name, []), key=lambda row: row["views_per_day"], reverse=True)
        # Give each channel one vote, using its most recent qualifying sample.
        samples = {}
        for row in sorted(rows, key=lambda item: item.get("published_at", ""), reverse=True):
            source = row.get("channel_id") or row.get("channel") or "unknown"
            samples.setdefault(source, row)
        sample_count = len(samples)
        rates = [row["views_per_day"] for row in samples.values()]
        pace = (min(rates) if sample_count < 3 else statistics.median(rates)) if rates else 0
        competition = sum(rate >= 1000 for rate in rates)
        competition_share = competition / sample_count if sample_count else 0
        changes = [row["observed_growth_per_day"] for row in samples.values() if "observed_growth_per_day" in row]
        growth = statistics.median(changes) if changes else None
        confidence = min(1.0, sample_count / 5)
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
        historical = math.log10(1 + pace)
        weight = 0.65 * min(1.0, len(changes) / 5) if len(changes) >= 3 else 0
        trend = min(math.log10(1 + growth), historical + 1) if growth is not None else historical
        # A lone viral sample cannot contribute more than a small signal.
        signal = (1 - weight) * historical + weight * trend
        if sample_count < 5:
            signal = min(signal, 2.0)
        ages = [
            (datetime.fromisoformat(row["observed_at"]) -
             datetime.fromisoformat(row["published_at"].replace("Z", "+00:00"))).total_seconds() / 86400
            for row in samples.values() if row.get("published_at") and row.get("observed_at")
        ]
        age = statistics.median(ages) if ages else None
        channel_rates = [row["views_per_day"] / row["subscriber_count"]
                         for row in samples.values() if row.get("subscriber_count", 0) > 0]
        channel_signal = min(0.25, statistics.median(channel_rates)) if channel_rates else 0
        freshness = max(0, 1 - age / 14) * 0.25 if age is not None else 0
        topic = next((topic for topic in TOPICS if topic.name == name), None)
        remaining = sum(f"{name.lower()}-{ordinal + 1:02}" not in state["uploads"]
                        for ordinal in range(len(topic.examples) * len(topic.methods))) if topic else 0
        feasibility = min(1.0, remaining / 2)
        score = confidence * (signal - 0.45 * competition_share + bonus + freshness + channel_signal
                              + 0.2 * feasibility)
        ranking.append({
            "topic": name, "score": round(score, 4), "sample_count": sample_count,
            "candidate_count": len(rows), "sample_confidence": confidence,
            "historical_views_per_day": pace, "competition_count": competition, "competition_share": competition_share,
            "observed_growth_per_day": growth, "growth_sample_count": len(changes),
            "performance_bonus": round(bonus, 4), "sources": rows,
            "median_publication_age_days": round(age, 2) if age is not None else None,
            "known_channel_sizes": len(channel_rates), "channel_size_signal": round(channel_signal, 4),
            "production_feasibility": feasibility, "remaining_original_scripts": remaining,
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
        sources = [source for source in row["sources"] if source.get("id")]
        if not sources:
            continue
        method_usage = Counter(
            (int(key.rsplit("-", 1)[-1]) - 1) % len(topic.methods)
            for key, entry in uploads.items()
            if entry["topic"] == topic.name and key.rsplit("-", 1)[-1].isdigit()
        )
        candidates = []
        for ordinal in range(len(topic.methods) * len(topic.examples)):
            lesson = lesson_for(topic, ordinal)
            if lesson["id"] in uploads:
                continue
            # Use topic evidence to choose among our authored methods, without
            # passing third-party titles, scripts, or footage into production.
            matches = [source for source in sources if method_matches(lesson["method"], source)]
            matching_channels = {hit.get("channel_id") or hit.get("channel") for hit in matches}
            preference = min(3, len(matching_channels)) - 2 * method_usage[lesson["method_index"]]
            candidates.append((lesson, matches, preference))
        if candidates:
            lesson, matches, _ = max(candidates, key=lambda item: item[2])
            lesson["research_basis"] = "matched_method" if matches else "matched_candidates"
            chosen = matches or sources
            lesson["matched_candidate_count"] = row["sample_count"]
            lesson["matched_source_ids"] = [source["id"] for source in chosen[:5]]
            lesson["research_sources"] = [
                {**source, "scope": "method_match" if matches else "topic_match"} for source in chosen[:5]
            ]
            lesson["sample_confidence"] = row["sample_confidence"]
            lesson["competition_share"] = row["competition_share"]
            lessons.append(lesson)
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
    write_json(folder / "metadata.json", lesson)
    try:
        video = render(lesson, folder)
        quality = inspect_quality(video, script=lesson["script"])
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        candidate = folder / "short.mp4"
        if candidate.exists():
            candidate.replace(folder / "rejected.mp4")
        write_json(folder / "quality.json", {"passed": False, "errors": [f"無法完成檢查 ({type(error).__name__})"]})
        raise
    write_json(folder / "quality.json", quality)
    if not quality["passed"]:
        if video.exists():
            video.replace(folder / "rejected.mp4")
        raise ValueError(f"{lesson['id']} 未通過影片品管：{'；'.join(quality['errors'])}")
    return video


def demo(output, live_research=False):
    state = {"uploads": {}, "metrics": {}}
    if live_research:
        ranking = rank_topics(youtube.discover(TOPICS, required_key()), state)
        write_json(output / "research.json", ranking)
        lessons = select_lessons(ranking, {})
    else:
        lessons = [lesson_for(topic, 0) for topic in TOPICS if topic.name in DEMO_TOPICS]
        for lesson in lessons:
            lesson["research_basis"] = "editorial_reference"
            lesson["research_sources"] = [
                {"url": url, "scope": "editorial_background"} for url in lesson["reference_urls"]
            ]
    receipts = []
    for lesson in lessons:
        video = produce(lesson, output)
        receipts.append({
            "mode": "mock", "lesson": lesson["id"], "privacy": "private",
            "sha256": digest(video),
        })
    write_json(output / "mock-uploads.json", receipts)
    write_run_report(output, ["# 影片驗收報告", "", "- 上傳狀態：模擬完成，未聯絡上傳端點。"])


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
        baseline_path = state_path.with_name("candidates.json")
        prior = read_json(baseline_path) if baseline_path.exists() else {}
        evidence = youtube.discover(TOPICS, key, follow_up=follow_up_ids(prior))
        baseline = observe_growth(evidence, prior)
        if baseline and baseline != prior:
            write_json(baseline_path, baseline, compact=True)
        ranking = rank_topics(evidence, state)
        summary_fields = ("topic", "score", "sample_count", "growth_sample_count",
                          "competition_count", "performance_bonus")
        state["research"][day.isoformat()] = [
            {field: row[field] for field in summary_fields} for row in ranking
        ]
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
        if read_json(folder / "quality.json").get("passed") is not True:
            raise ValueError("影片未通過品管，已停止傳送")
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


def markdown_text(value):
    # Candidate titles are untrusted text returned by the remote API.
    text = " ".join(str(value).split()).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return re.sub(r"([|\\`*_!\[\]()])", r"\\\1", text)


def write_run_report(output, lines):
    output.mkdir(parents=True, exist_ok=True)
    lines = [*lines, "", "## 成本與執行條件", "",
             "使用本機／標準公開 GitHub runner、原創圖形與 Flite。流程未呼叫付費合成服務。",
             "帳號即時用量須由管理者核對，研究排序與品管結果無法預測真實流量。", ""]
    research = output / "research.json"
    lines.extend(["## 本次市場樣本", ""])
    if research.exists():
        lines.extend(["實測成長與歷史平均採不同欄位。表列各題材最多五筆，其餘見 research.json。", "",
                      "| 題材 | 有效頻道 | 競爭比例 | 來源 | 發布時間 | 觀看 | 觀測次數 | 實測日增 | 發布以來日均 |",
                      "| --- | ---: | ---: | --- | --- | ---: | ---: | ---: | ---: |"])
        for row in read_json(research):
            for source in row["sources"][:5]:
                key = source.get("id", "")
                url = f"https://www.youtube.com/watch?v={key}" if re.fullmatch(r"[A-Za-z0-9_-]{1,20}", key) else ""
                title = markdown_text(source.get("title", "—"))
                link = f"[{title}]({url})" if url else title
                lines.append(f"| {row['topic']} | {row['sample_count']} | {row['competition_share']:.0%} | "
                             f"{link} | {source.get('published_at', '—')} | {source.get('views', '—')} | "
                             f"{source.get('observation_count', 1)} | {source.get('observed_growth_per_day', '—')} | {source.get('views_per_day', '—')} |")
    else:
        lines.append("本次無研究樣本。")
    lines.extend(["", "## 選題與品管", ""])
    reasons = {"matched_method": "候選樣本的多項概念與原創方法相符",
               "matched_candidates": "有相關題材樣本，採用原創教案",
               "editorial_fallback": "缺少足夠研究依據，使用原創教案備案",
               "editorial_reference": "離線示範，引用背景資料，未採集市場數字"}
    for path in sorted(output.glob("*/metadata.json")):
        lesson = read_json(path)
        basis = reasons.get(lesson.get("research_basis"), "離線原創示範")
        confidence = lesson.get("sample_confidence")
        quality_file = path.with_name("quality.json")
        quality = read_json(quality_file) if quality_file.exists() else {}
        verdict = "通過" if quality.get("passed") else "未通過或未完成"
        lines.append(f"- **{markdown_text(lesson['title'])}**｜{basis}｜品管：{verdict}")
        for source in lesson.get("research_sources", []):
            url = source.get("url")
            if url and re.fullmatch(r"https://[A-Za-z0-9./_?=\-]+", url):
                lines.append(f"  - 來源 {url}（{source['scope']}）")
        if confidence is not None:
            lines.append(f"  - 樣本信心 {confidence:.0%}，競爭比例 {lesson['competition_share']:.0%}")
        if quality.get("passed") and quality.get("checks"):
            lines.append(f"  - {quality['duration_seconds']:.2f} 秒，{quality['subtitle_cues']} 段字幕。"
                         f"檢查項目：{'、'.join(quality['checks'])}。")
        for failure in quality.get("errors", []):
            lines.append(f"  - {markdown_text(failure)}")
    (output / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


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
        f"- 已保存研究摘要的天數 {len(state['research'])} 天",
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
    write_run_report(output, lines)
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
        report_file = args.output / "report.md"
        if args.command == "upload" and report_file.exists():
            with report_file.open("a", encoding="utf-8") as stream:
                stream.write("\n本次上傳步驟未完成，請查看 Actions 日誌及保留狀態。\n")
        else:
            write_run_report(args.output, ["# 執行未完成", "", "- 上傳狀態：本次未完成，請查看 Actions 日誌。"])
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
