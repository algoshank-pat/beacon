from unittest.mock import Mock

from click.testing import CliRunner

from app.cli import cli
from app.ingest import upsert_job
from app.sources import thejobsapi


POSTING = {
    "id": 42,
    "title": "Software Engineer",
    "organization": "Example",
    "url": "https://example.org/jobs/42",
    "locations": [{"label": "Houston, TX"}],
    "description_text": "Visa sponsorship is not available.",
    "posted_at": "2026-12-21T02:03:04Z",
}


def test_preview_ignores_account_key_and_never_opens_db(monkeypatch):
    monkeypatch.setenv("THEJOBSAPI_KEY", "unused")
    get = Mock(return_value={"jobs": [POSTING]})
    db = Mock()
    monkeypatch.setattr(thejobsapi, "get_json", get)
    monkeypatch.setattr("app.cli.get_connection", db)
    result = CliRunner().invoke(cli, ["thejobsapi", "--title", "engineer"])
    assert result.exit_code == 0
    assert "Houston, TX" in result.output
    db.assert_not_called()
    get.assert_called_once_with(
        "https://api.thejobsapi.com/v1/demo/jobs",
        params={"title": "engineer", "limit": 5}, headers={},
    )


def test_import_requires_key_and_title(monkeypatch):
    monkeypatch.delenv("THEJOBSAPI_KEY", raising=False)
    get = Mock()
    monkeypatch.setattr(thejobsapi, "get_json", get)
    args = ["thejobsapi", "--import-jobs"]
    result = CliRunner().invoke(cli, [*args, "--title", "engineer"])
    assert result.exit_code == 1 and "THEJOBSAPI_KEY" in result.output
    monkeypatch.setenv("THEJOBSAPI_KEY", "test")
    result = CliRunner().invoke(cli, args)
    assert result.exit_code == 1 and "--title" in result.output
    get.assert_not_called()


def test_account_preserves_visa_text_and_uses_existing_dedup(monkeypatch, db_conn):
    get = Mock(side_effect=[{"jobs": [], "next_cursor": "more"}, {"jobs": [POSTING]}])
    monkeypatch.setattr(thejobsapi, "get_json", get)
    job, = thejobsapi.fetch_jobs("engineer", 1, preview=False, api_key="test")
    first, second = get.call_args_list
    assert first.args[0] == "https://api.thejobsapi.com/v1/jobs"
    assert first.kwargs["headers"] == {"Authorization": "Bearer test"}
    assert "cursor" not in first.kwargs["params"]
    assert second.kwargs["params"] == {
        "title": "engineer", "description": "text", "country": "US", "limit": 1, "cursor": "more",
    }
    job_id, outcome = upsert_job(db_conn, job)
    assert outcome == "inserted"
    assert upsert_job(db_conn, job) == (job_id, "duplicate_url")
    row = db_conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    assert row["description"] == POSTING["description_text"]
    assert row["source_type"] == "thejobsapi"
    assert row["status"] == "new"
