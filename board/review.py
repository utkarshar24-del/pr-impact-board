"""Puts it together: fetch, judge, then sort by fixed rules a person can check."""

import hashlib
import json
import os
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from board import ai, github

CACHE = Path(__file__).resolve().parent.parent / ".cache"
LANES = ("first", "quick", "next", "author", "unread")


def lane_for(pr):
    """The AI scores; these rules decide. Order matters."""
    if pr["checks"] == "failing" or pr["conflict"]:
        return "author"       # not mergeable yet, whatever its value
    if "impact" not in pr:
        return "unread"
    if pr["impact"] >= 4 or pr["risk"] >= 4:
        return "first"
    if pr["risk"] <= 2 and pr["confidence"] != "low":
        return "quick"
    return "next"


def order(prs):
    """Lane, then impact, then risk, then newest."""
    newest = sorted(prs, key=lambda p: p["updated_at"], reverse=True)
    return sorted(newest, key=lambda p: (LANES.index(p["lane"]), -p.get("impact", 0), -p.get("risk", 0)))


def _cache_file(repo, pr):
    model = os.environ.get("GEMINI_MODEL") or ai.DEFAULT_MODEL
    text = json.dumps([repo.lower(), model, ai.SYSTEM, ai.SCHEMA, ai.prompt_for(pr)])
    return CACHE / (hashlib.sha256(text.encode()).hexdigest()[:32] + ".json")


def assess(repo, number):
    """One PR, judged. An AI failure keeps the PR on the board with the reason."""
    pr = github.get_pr(repo, number)
    saved = _cache_file(repo, pr)
    try:
        judgement = json.loads(saved.read_text())
    except (OSError, ValueError):
        judgement = None
    try:
        if judgement is None:
            judgement = ai.judge(pr)
            CACHE.mkdir(exist_ok=True)
            saved.write_text(json.dumps(judgement))
        pr.update(judgement)
    except ai.AIError as e:
        pr["error"] = str(e)
    pr["lane"] = lane_for(pr)
    for k in ("diff", "body", "files"):
        pr.pop(k)
    return pr


def run(repo_text, days, limit):
    """Yield progress events, then one "done" event with the ranked list."""
    try:
        repo = github.clean_repo(repo_text)
        found, total = github.list_prs(repo, days, limit)
    except github.GitHubError as e:
        yield {"type": "error", "message": str(e)}
        return
    yield {"type": "start", "repo": repo, "count": len(found), "total": total}
    done, failed = [], []
    with ThreadPoolExecutor(2) as pool:
        jobs = {pool.submit(assess, repo, p["number"]): p for p in found}
        for job in as_completed(jobs):
            p = jobs[job]
            try:
                done.append(job.result())
            except github.GitHubError as e:
                failed.append({"number": p["number"], "message": str(e)})
            yield {"type": "progress", "finished": len(done) + len(failed), "title": p["title"]}
    yield {"type": "done", "repo": repo, "days": days, "total": total, "prs": order(done), "failed": failed}
