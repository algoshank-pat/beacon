"""On-demand US discovery. Preview uses the shared sample, import uses an account."""
from __future__ import annotations

from html import escape

from app.http_client import get_json

BASE_URL = "https://api.thejobsapi.com/v1"


def fetch_jobs(title: str, limit: int, *, preview: bool, api_key: str | None = None) -> list[dict]:
    params = {"title": title} if title else {}
    headers = {}
    url = BASE_URL + "/demo/jobs"
    if not preview:
        if not api_key or not api_key.isascii() or not api_key.isprintable():
            raise ValueError("Set THEJOBSAPI_KEY in .env before importing jobs.")
        if not title.strip():
            raise ValueError("Choose a job title with --title before importing jobs.")
        url = BASE_URL + "/jobs"
        headers["Authorization"] = f"Bearer {api_key}"
        params.update(country="US", description="text")

    jobs = []
    cursors = set()
    for _ in range(5):
        params = {**params, "limit": limit - len(jobs)}
        page = get_json(url, params=params, headers=headers)
        for item in page["jobs"]:
            company = (item.get("organization") or "").strip()
            link = item.get("url") or item.get("apply_url")
            if not company or not item.get("title") or not link:
                continue
            places = [loc["label"] for loc in item.get("locations") or [] if loc.get("label")]
            if item.get("remote"):
                places.append("Remote")
            jobs.append({
                "company_name": company,
                "title": item["title"].strip(),
                "url": link,
                "apply_url": item.get("apply_url") or link,
                "location": "; ".join(places),
                "posted_at": item.get("posted_at"),
                # upsert_job strips HTML, so protect plain-text requirements like "<5 years".
                "description_html": escape(item.get("description_text") or ""),
                "source_type": "thejobsapi",
            })
        cursor = page.get("next_cursor")
        if len(jobs) >= limit or not cursor or cursor in cursors:
            break
        cursors.add(cursor)
        params = {**params, "cursor": cursor}
    return jobs[:limit]
