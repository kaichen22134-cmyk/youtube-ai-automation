"""Read one approved GitHub Actions storyboard artifact through the local gh CLI."""

import json
from pathlib import Path, PurePosixPath
import subprocess
from tempfile import TemporaryDirectory
import zipfile

from .workflow import validate_storyboard


REPOSITORY = "kaichen22134-cmyk/youtube-ai-automation"


def gh_json(*args):
    try:
        response = subprocess.run(["gh", *args], capture_output=True, timeout=30, check=True)
        return json.loads(response.stdout)
    except (OSError, subprocess.SubprocessError, ValueError):
        raise ValueError("GITHUB_READ_FAILED: check gh auth status and repository access") from None


def read_boards(archive):
    with zipfile.ZipFile(archive) as zipped:
        files = [item for item in zipped.infolist() if not item.is_dir()]
        if len(files) > 40 or sum(item.file_size for item in files) > 8 * 1024 * 1024:
            raise ValueError("GitHub artifact exceeds local import budget")
        boards = []
        for item in files:
            path = PurePosixPath(item.filename)
            if path.name != "storyboard.json":
                continue
            if item.file_size > 262_144 or path.is_absolute() or ".." in path.parts or "\\" in item.filename:
                raise ValueError("Invalid storyboard member in GitHub artifact")
            with zipped.open(item) as stream:
                board = json.loads(stream.read(262_145))
            if not isinstance(board, dict):
                raise ValueError("Invalid storyboard JSON")
            validate_storyboard(board)
            boards.append(board)
        if not boards or len(boards) > 2:
            raise ValueError("Expected one or two storyboards in the selected review artifact")
        return boards


def pull(run_id=None):
    if run_id is None:
        recent = gh_json("run", "list", "--repo", REPOSITORY, "--branch", "main",
                         "--workflow", "shorts.yml", "--status", "success", "--limit", "1",
                         "--json", "databaseId")
        if not recent:
            raise ValueError("No successful Shorts workflow executions on main")
        run_id = recent[0]["databaseId"]
    if not str(run_id).isdigit():
        raise ValueError("GitHub run ID must be numeric")
    run = gh_json("api", f"repos/{REPOSITORY}/actions/runs/{run_id}")
    if (run.get("path"), run.get("head_branch"), run.get("conclusion"), (run.get("head_repository") or {}).get("full_name")) != (
        ".github/workflows/shorts.yml", "main", "success", REPOSITORY
    ):
        raise ValueError("Only successful runs of shorts.yml from this repository's main branch are accepted")
    artifacts = gh_json("api", f"repos/{REPOSITORY}/actions/runs/{run_id}/artifacts").get("artifacts", [])
    expected = f"shorts-review-{run_id}-{run.get('run_attempt', 1)}"
    matches = [item for item in artifacts if item["name"] == expected and not item["expired"]]
    if len(matches) != 1 or not 0 < matches[0]["size_in_bytes"] <= 5 * 1024 * 1024:
        raise ValueError("Review artifact missing, expired, or beyond the local size limit")
    with TemporaryDirectory(prefix="shorts-github-") as folder:
        archive = Path(folder) / "review.zip"
        try:
            with archive.open("wb") as stream:
                subprocess.run(["gh", "api", f"repos/{REPOSITORY}/actions/artifacts/{matches[0]['id']}/zip"],
                               stdout=stream, stderr=subprocess.DEVNULL, timeout=90, check=True)
            if archive.stat().st_size > 5 * 1024 * 1024:
                raise ValueError("Download exceeds local size limit")
            return read_boards(archive)
        except (OSError, subprocess.SubprocessError, zipfile.BadZipFile):
            # gh may include the signed artifact URL in its own stderr.
            raise ValueError("GITHUB_ARCHIVE_UNAVAILABLE: download the review artifact from the signed-in GitHub browser") from None
