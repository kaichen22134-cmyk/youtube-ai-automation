"""YouTube Data API access and resumable private uploads using the standard library."""

from datetime import date, datetime, timedelta, timezone
import json
import os
import random
import re
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .relevance import concepts, topic_match


ANALYTICS = "https://youtubeanalytics.googleapis.com/v2/reports"
ANALYTICS_SCOPE = "https://www.googleapis.com/auth/yt-analytics.readonly"
API = "https://www.googleapis.com/youtube/v3"
UPLOAD = "https://www.googleapis.com/upload/youtube/v3/videos"
TOKEN = "https://oauth2.googleapis.com/token"
OPEN_DISCOVERY = "Open discovery"
SCOPES = ("https://www.googleapis.com/auth/youtube.upload",
          "https://www.googleapis.com/auth/youtube.readonly")


class APIError(RuntimeError):
    pass


def failure_hint(error):
    # Never log the response body: it may contain request or credential material.
    try:
        payload = json.loads(error.read(16_384))
        details = payload.get("error", {})
        if isinstance(details, dict):
            reasons = {row.get("reason") for row in details.get("errors", [])}
            if "uploadLimitExceeded" in reasons:
                return "; YOUTUBE_UPLOAD_LIMIT: channel upload limit reached"
            if reasons & {"quotaExceeded", "dailyLimitExceeded", "dailyLimitExceededUnreg"}:
                return "; API_QUOTA_EXHAUSTED: verify free quota in Google Cloud Console"
        if details == "invalid_grant":
            return "; OAUTH_EXPIRED_OR_REVOKED (invalid_grant): refresh the existing authorization"
    except (AttributeError, OSError, TypeError, ValueError):
        pass
    return ""


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def request(url, *, data=None, headers=None, method=None, retry=True):
    opener = build_opener(NoRedirect())
    for attempt in range(4 if retry else 1):
        try:
            with opener.open(Request(url, data, headers or {}, method=method), timeout=120) as result:
                payload = json.loads(result.read() or "{}")
                if not isinstance(payload, dict):
                    raise ValueError("Unexpected response")
                return payload, result.headers
        except HTTPError as error:
            code = error.code
            header = error.headers.get("Retry-After", "")
            delay = min(int(header), 60) if header.isascii() and header.isdigit() else 0
            hint = failure_hint(error) if code in (400, 403) else ""
            if code == 401:
                hint = "; OAUTH_AUTHORIZATION_FAILED: check channel authorization"
            if code == 429:
                hint = "; API_RATE_LIMIT: retry budget may be exhausted"
            error.close()
            if code not in (429, 500, 502, 503, 504) or not retry or attempt == 3:
                raise APIError(f"YouTube HTTP {code}{hint}") from None
        except (URLError, OSError, ValueError):
            if not retry or attempt == 3:
                raise APIError("YouTube request failed or response could not be read") from None
            delay = 0
        time.sleep(max(delay, 2 ** attempt + random.random()))
    raise AssertionError("retry loop exhausted")


def youtube_get(resource, params, *, key=None, token=None):
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    if key:
        params = {**params, "key": key}
    return request(f"{API}/{resource}?{urlencode(params)}", headers=headers)[0]


def credentials():
    fields = ("CLIENT_ID", "CLIENT_SECRET", "REFRESH_TOKEN")
    missing = [f"YOUTUBE_{field}" for field in fields if not os.environ.get(f"YOUTUBE_{field}")]
    if missing:
        raise APIError("Missing secrets: " + ", ".join(missing))
    payload = {field.lower(): os.environ[f"YOUTUBE_{field}"] for field in fields}
    payload["grant_type"] = "refresh_token"
    try:
        token, _ = request(TOKEN, data=urlencode(payload).encode(), method="POST")
    except APIError as error:
        raise APIError(f"OAUTH_REFRESH_FAILED: {error}") from None
    if not token.get("access_token"):
        raise APIError("OAuth refresh did not return an access token")
    return token["access_token"]


def batches(ids):
    for index in range(0, len(ids), 50):
        yield ",".join(ids[index:index + 50])


def video_details(ids, *, key=None, token=None):
    for batch in batches(ids):
        data = youtube_get("videos", {"part": "snippet,contentDetails,statistics,status", "id": batch},
                           key=key, token=token)
        yield from data.get("items", [])


def duration_seconds(value):
    match = re.fullmatch(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", value)
    if not match or not any(match.groups()):
        return None
    hours, minutes, seconds = (int(part or 0) for part in match.groups())
    return hours * 3600 + minutes * 60 + seconds


def channel_sizes(video_rows, key):
    ids = sorted({row["channel_id"] for row in video_rows if row.get("channel_id")})[:50]
    if not ids:
        return {}
    try:
        result = youtube_get("channels", {"part": "statistics", "id": ",".join(ids)}, key=key)
    except APIError as error:
        # Do not move on to production after a quota or authorization failure.
        if any(reason in str(error) for reason in ("401", "403", "429")):
            raise
        return {}
    values = {}
    for item in result.get("items", []):
        stats = item.get("statistics", {})
        count = stats.get("subscriberCount")
        if not stats.get("hiddenSubscriberCount") and isinstance(count, str) and count.isdigit():
            values[item["id"]] = int(count)
    return values


def discover(topics, key, now=None, *, follow_up=()):
    now = now or datetime.now(timezone.utc)
    since = now - timedelta(days=14)
    after = since.strftime("%Y-%m-%dT%H:%M:%SZ")
    filters = {"part": "snippet", "type": "video", "videoDuration": "short",
               "publishedAfter": after, "order": "viewCount", "relevanceLanguage": "en",
               "regionCode": "US"}
    # This search has neither a query nor a category filter.
    broad_ids = set()
    for order in ("viewCount", "date"):
        general = youtube_get("search", {**filters, "order": order, "maxResults": 45}, key=key)
        broad_ids.update(item["id"]["videoId"] for item in general.get("items", []))
    # Rotate targeted searches. Two open searches plus five targeted searches
    # preserve the existing seven-call budget (before transient retries).
    searchable = [topic for topic in topics if topic.query]
    offset = (now.date().toordinal() * 5) % len(searchable) if searchable else 0
    targeted = (searchable[offset:] + searchable[:offset])[:5]
    hits = {topic.name: set() for topic in topics}
    for topic in targeted:
        result = youtube_get("search", {**filters, "maxResults": 17, "q": topic.query}, key=key)
        hits[topic.name].update(item["id"]["videoId"] for item in result.get("items", []))
    tracked = set(follow_up[:25])
    ids = sorted(broad_ids.union(tracked, *hits.values()))
    rows = {}
    matched = {name: {} for name in hits}
    method_terms = {topic.name: concepts(" ".join(method[0] for method in topic.methods)) for topic in topics}
    for item in video_details(ids, key=key):
        video_id = item["id"]
        snippet = item["snippet"]
        duration = duration_seconds(item["contentDetails"]["duration"])
        views = item.get("statistics", {}).get("viewCount")
        if not duration or duration > 180 or views is None:
            continue
        published = datetime.fromisoformat(snippet["publishedAt"].replace("Z", "+00:00"))
        if not since <= published <= now or int(views) < 0:
            continue
        age_days = max(0.25, (now - published).total_seconds() / 86400)
        row = {
            "id": video_id, "url": f"https://www.youtube.com/watch?v={video_id}",
            "title": snippet["title"], "channel": snippet["channelTitle"],
            "published_at": snippet["publishedAt"], "duration_seconds": duration,
            "views": int(views), "observed_at": now.isoformat(), "views_per_day": round(int(views) / age_days),
        }
        if snippet.get("channelId"):
            row["channel_id"] = snippet["channelId"]
        if snippet.get("categoryId"):
            row["category_id"] = snippet["categoryId"]
        rows[video_id] = row
        context = concepts(snippet.get("description", "")[:500])
        for topic, matches in hits.items():
            if video_id in broad_ids or video_id in matches or video_id in tracked:
                reasons = topic_match(topic, snippet["title"], context)
                if reasons:
                    method_context = context & method_terms[topic]
                    matched[topic][video_id] = dict(row, relevance_concepts=sorted(set(reasons) | method_context))
    output = {topic: [hits[key] for key in sorted(hits)] for topic, hits in matched.items()}
    sizes = channel_sizes(rows.values(), key)
    for row in [*rows.values(), *(item for group in output.values() for item in group)]:
        channel = row.get("channel_id")
        if channel in sizes:
            row["subscriber_count"] = sizes[channel]
    # Keep observations of tracked clips even when they fall out of today's search.
    output[OPEN_DISCOVERY] = [dict(rows[key], follow_up_only=key not in broad_ids)
                              for key in sorted((broad_ids | tracked) & rows.keys())]
    return output


def upload_private(path, lesson, token):
    headers = {"Authorization": f"Bearer {token}"}
    body = json.dumps({
        "snippet": {
            "title": lesson["title"], "description": lesson["description"],
            "tags": lesson["tags"], "categoryId": "27", "defaultLanguage": "en",
        },
        "status": {"privacyStatus": "private", "selfDeclaredMadeForKids": False},
    }).encode()
    try:
        _, response = request(f"{UPLOAD}?part=snippet,status&uploadType=resumable", data=body,
                              headers={**headers, "Content-Type": "application/json",
                                       "X-Upload-Content-Type": "video/mp4",
                                       "X-Upload-Content-Length": str(path.stat().st_size)},
                              method="POST", retry=False)
    except APIError as error:
        raise APIError(f"UPLOAD_SESSION_FAILED: {error}") from None
    location = response.get("Location", "")
    parsed = urlsplit(location)
    if (parsed.scheme, parsed.netloc, parsed.path) != ("https", "www.googleapis.com", "/upload/youtube/v3/videos"):
        raise APIError("UPLOAD_SESSION_FAILED: unexpected resumable endpoint")
    try:
        result, _ = request(location, data=path.read_bytes(), method="PUT",
                            headers={**headers, "Content-Type": "video/mp4"}, retry=False)
    except APIError as error:
        raise APIError(f"UPLOAD_UNCONFIRMED: {error}; retained for reconciliation") from None
    if not result.get("id"):
        raise APIError("UPLOAD_UNCONFIRMED: response has no video ID; retained for reconciliation")
    return result["id"]


def own_channel(token):
    data = youtube_get("channels", {"part": "contentDetails", "mine": "true"}, token=token)
    items = data.get("items", [])
    if len(items) != 1:
        raise APIError("OAuth must identify one YouTube channel")
    item = items[0]
    return item["id"], item["contentDetails"]["relatedPlaylists"]["uploads"]


def reconcile(state, playlist, token):
    pending = {lesson: entry for lesson, entry in state["uploads"].items() if "video_id" not in entry}
    if not pending:
        return
    result = youtube_get("playlistItems", {
        "part": "contentDetails", "playlistId": playlist, "maxResults": 50,
    }, token=token)
    ids = [item["contentDetails"]["videoId"] for item in result.get("items", [])]
    matches = {}
    prefix = f"Trial reference: {state['trial_id']}/"
    for item in video_details(ids, token=token):
        for line in set(item["snippet"].get("description", "").splitlines()):
            lesson = line.removeprefix(prefix)
            if line.startswith(prefix) and lesson in pending:
                matches.setdefault(lesson, []).append(item["id"])
    for lesson, ids in matches.items():
        if len(ids) == 1:
            pending[lesson].update(status="uploaded", video_id=ids[0])


def sync_statistics(state, token):
    ids = [entry["video_id"] for entry in state["uploads"].values() if "video_id" in entry]
    return {
        item["id"]: {
            name: int(item["statistics"][name])
            for name in ("viewCount", "likeCount", "commentCount")
            if item.get("statistics", {}).get(name) is not None
        }
        for item in video_details(ids, token=token)
    }


def analytics_statistics(state, token, through):
    """Read trial-to-date watch data grouped by video, using API calendar days."""
    start = date.fromisoformat(state["start"]) - timedelta(days=1)
    if through < start:
        return {}
    ids = sorted({entry["video_id"] for entry in state["uploads"].values() if "video_id" in entry})
    metrics = ("estimatedMinutesWatched", "averageViewDuration")
    output = {}
    for batch in batches(ids):
        members = set(batch.split(","))
        params = urlencode({
            "ids": "channel==MINE", "startDate": start.isoformat(), "endDate": through.isoformat(),
            "metrics": ",".join(metrics), "dimensions": "video", "filters": f"video=={batch}",
            "maxResults": 50,
        })
        data, _ = request(f"{ANALYTICS}?{params}", headers={"Authorization": f"Bearer {token}"}, retry=False)
        columns = [column["name"] for column in data.get("columnHeaders", [])]
        for row in data.get("rows", []):
            values = dict(zip(columns, row))
            if values.get("video") in members:
                output[values["video"]] = {
                    key: values[key] for key in metrics if isinstance(values.get(key), (int, float))
                }
    return output
