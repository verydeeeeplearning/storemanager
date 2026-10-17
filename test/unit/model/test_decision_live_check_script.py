"""`scripts/dev/decision_live_check.py` — 키 없이 스크립트 자체를 점검한다 (dm1).

`--dry-run` 은 실제 openai SDK 직렬화를 거치되 서버는 합성 대역이다. 이 시험은 `.env` 를 읽지 않는다
(`load_env` 를 비워서 넘긴다).
"""

from __future__ import annotations

import pytest
from scripts.dev import decision_live_check as script


def _noop() -> None:
    return None


def test_dry_run_asks_each_question_type_once_and_passes(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("APP_ENV", raising=False)
    code = script.main(["--dry-run"], load_env=_noop)
    out = capsys.readouterr().out

    assert code == 0, out
    assert "mode=dry-run (no network)" in out and "requests=1" in out
    assert "predicate is_polite probability=" in out
    assert "choice topic choice='schedule'" in out
    assert "score reply_quality score=" in out
    assert "ledger_records=1 settled=1" in out
    assert "audit_events=1 ['decision']" in out
    assert "RESULT=PASS" in out
    assert "dry-run-key" not in out and script.SYNTHETIC_TEXT not in out


def test_split_sends_three_requests_each_settled_once(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("APP_ENV", raising=False)
    code = script.main(["--dry-run", "--split"], load_env=_noop)
    out = capsys.readouterr().out
    assert code == 0, out
    assert "requests=3" in out and "ledger_records=3 settled=3" in out


def test_a_live_run_without_a_key_is_refused_before_any_call(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("APP_ENV", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    assert script.main([], load_env=_noop) == 2
    assert "closed: OPENAI_API_KEY is not set" in capsys.readouterr().out


def test_production_is_refused(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("APP_ENV", "prod")
    assert script.main(["--dry-run"], load_env=_noop) == 2
    assert "refused: APP_ENV=prod" in capsys.readouterr().out
