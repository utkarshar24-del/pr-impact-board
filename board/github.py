"""Read-only GitHub lookups. Works without a token on public repos (60 requests an hour).

The urgent-label and title rules are adapted from ai_pr_review_agent_team in
Shubhamsaboo/awesome-llm-apps (Apache 2.0). See NOTICE.
"""

import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

API = "https://api.github.com"
REPO_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9._-]{1,100}$")

URGENT_LABELS = {"security", "vulnerability", "bug", "critical", "regression", "hotfix",
                 "high-priority", "priority: high", "p0"}
URGENT_TITLE = re.compile(
    r"^\s*(?:\[(?:security|hotfix|regression)\]"
    r"|(?:security|hotfix|regression|vuln(?:erability)?)(?:\([^)]*\))?!?:"
    r"|fix\((?:security|regression|cve)[^)]*\)!?:)", re.IGNORECASE)
CVE_ID = re.compile(r"\bCVE-\d{4}-\d{4,}\b", re.IGNORECASE)
FIX_TITLE = re.compile(r"^\s*(?:fix(?:es|ed)?|bug(?:fix)?)\b", re.IGNORECASE)

# Files whose diff says little about the change. They are counted, but not sent to the AI.
NOISE = re.compile(r"(^|/)(package-lock\.json|yarn\.lock|pnpm-lock\.yaml|uv\.lock|poetry\.lock|"
                   r"Cargo\.lock|go\.sum)$|\.(min\.js|min\.css|map|svg|snap)$", re.IGNORECASE)


class GitHubError(Exception):
    """A failed GitHub call, worded for the person using the board."""


def clean_repo(text):
    """Accept "owner/name" or a github.com link, and return "owner/name"."""
    text = (text or "").strip()
    text = re.sub(r"^(https?://)?(www\.)?github\.com/", "", text, flags=re.IGNORECASE)
    text = "/".join(text.split("?")[0].split("#")[0].strip("/").split("/")[:2])
    if text.endswith(".git"):
        text = text[:-4]
    if not REPO_NAME.match(text) or text.split("/")[1] in (".", ".."):
        raise GitHubError("Enter a repo as owner/name, or paste its GitHub link.")
    return text


def _get(path, **params):
    url = API + path + ("?" + urllib.parse.urlencode(params) if params else "")
    headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28",
               "User-Agent": "pr-impact-board"}
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if token:
        headers["Authorization"] = "Bearer " + token
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=20) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        raise GitHubError({
            401: "GitHub refused the token in GITHUB_TOKEN.",
            403: "GitHub's request limit is used up. Wait up to an hour, or add a GITHUB_TOKEN.",
            404: "GitHub can't find that repo. Check the name; private repos aren't supported.",
            429: "GitHub's request limit is used up. Wait a while, or add a GITHUB_TOKEN.",
        }.get(e.code, "GitHub returned an error (%d). Try again shortly." % e.code)) from None
    except (OSError, ValueError):
        raise GitHubError("Couldn't reach GitHub. Check your connection and try again.") from None


def first_guess(pr):
    """Which PRs to spend AI calls on first: 0 urgent, 1 other fixes, 2 the rest."""
    title = pr.get("title") or ""
    labels = {l["name"].strip().lower() for l in pr.get("labels", [])}
    if labels & URGENT_LABELS or URGENT_TITLE.search(title) or CVE_ID.search(title):
        return 0
    return 1 if FIX_TITLE.search(title) else 2


def list_prs(repo, days, limit, now=None):
    """Open, non-draft PRs updated in the last `days` days, likely-urgent ones first."""
    since = (now or datetime.now(timezone.utc)) - timedelta(days=days)
    found = _get("/repos/%s/pulls" % repo, state="open", sort="updated", direction="desc", per_page=100)
    recent = [p for p in found if not p.get("draft")
              and datetime.fromisoformat(p["updated_at"].replace("Z", "+00:00")) >= since]
    return sorted(recent, key=first_guess)[:limit], len(recent)


def summarise_checks(runs):
    if any(r.get("conclusion") in ("failure", "timed_out", "startup_failure") for r in runs):
        return "failing"
    if any(r.get("status") != "completed" for r in runs):
        return "running"
    return "passing" if any(r.get("conclusion") == "success" for r in runs) else "none"


def build_diff(files, budget):
    """Join file patches up to `budget` characters. Returns the text and the files it covers."""
    parts, covered = [], []
    useful = [f for f in files if f.get("patch") and not NOISE.search(f["filename"])]
    for i, f in enumerate(useful):
        share = (budget - sum(map(len, parts))) // (len(useful) - i)  # unused room rolls forward
        if share < 200:
            break
        patch = f["patch"]
        cut = len(patch) > share
        parts.append("--- %s\n%s%s\n" % (f["filename"], patch[:share], "\n[cut short]" if cut else ""))
        covered.append({"name": f["filename"], "cut": cut})
    return "\n".join(parts), covered


def get_pr(repo, number, budget=24000):
    """One PR's facts, its check results and as much of its diff as fits the budget."""
    pr = _get("/repos/%s/pulls/%d" % (repo, number))
    files = _get("/repos/%s/pulls/%d/files" % (repo, number), per_page=100)
    try:
        checks = summarise_checks(_get("/repos/%s/commits/%s/check-runs" % (repo, pr["head"]["sha"]),
                                       per_page=100).get("check_runs", []))
    except GitHubError:
        checks = "unknown"
    diff, covered = build_diff(files, budget)
    return {
        "number": number, "title": pr["title"], "author": (pr.get("user") or {}).get("login", "unknown"),
        "url": "https://github.com/%s/pull/%d" % (repo, number), "sha": pr["head"]["sha"],
        "updated_at": pr["updated_at"], "body": (pr.get("body") or "")[:3000],
        "additions": pr["additions"], "deletions": pr["deletions"], "changed_files": pr["changed_files"],
        "files": [f["filename"] for f in files][:60], "checks": checks,
        "conflict": pr.get("mergeable_state") == "dirty", "diff": diff,
        "files_read": len(covered), "files_cut": sum(c["cut"] for c in covered),
    }
