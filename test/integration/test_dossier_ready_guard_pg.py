"""준비 완료 전이는 최신 산출물에 대한 검토에만 열린다 (P71-F031).

DB 가드는 같은 사건에 승인 검토 행이 '있기만 하면' 준비 완료를 허용했다. 보완 요청 뒤 새 산출물이
붙어도 옛 산출물의 검토 행으로 통과할 수 있었다는 뜻이다. 앱 경로는 매번 새 검토 행을 넣지만, 다른
작성자는 이 허점을 우회할 수 있다. 이 파일은 같은 가드를 직접 SQL로 시험한다.
"""

from __future__ import annotations

from datetime import UTC, datetime

import psycopg
import pytest
from psycopg.types.json import Jsonb

from test.conftest import DB_TENANT_A
from test.integration.test_dossier_transition_currency_pg import (
    Env,
    _draft_ready_case,
)
from test.integration.test_dossier_transition_currency_pg import env as env  # noqa: F401

pytestmark = pytest.mark.integration


def _adapt(value: object) -> object:
    if isinstance(value, dict):
        return Jsonb(value)
    return list(value) if isinstance(value, list) else value


def _add_artifact_version(env: Env, case_id: str, version: int) -> None:
    first = env.admin.execute(
        "SELECT * FROM grant_dossier_artifacts WHERE tenant_id=%s AND case_id=%s "
        "ORDER BY artifact_version LIMIT 1",
        (DB_TENANT_A, case_id),
    ).fetchone()
    row = {**first, "artifact_version": version, "content_ref": f"artifact:dossier:newer-{version}"}
    env.admin.execute(
        f"INSERT INTO grant_dossier_artifacts({','.join(row)}) "
        f"VALUES ({','.join(['%s'] * len(row))})",
        [_adapt(value) for value in row.values()],
    )


def _add_review(env: Env, case_id: str, artifact_version: int) -> None:
    case = env.admin.execute(
        "SELECT store_id FROM grant_dossier_cases WHERE tenant_id=%s AND case_id=%s",
        (DB_TENANT_A, case_id),
    ).fetchone()
    # The review insert trigger binds the row to the session's verified actor.
    env.admin.execute(
        "SELECT set_config('request.jwt.claims', '{\"sub\": \"direct-writer\"}', false)"
    )
    env.admin.execute(
        "INSERT INTO grant_dossier_reviews(tenant_id,store_id,case_id,artifact_version,decision,"
        "review_ref,reviewed_by,reviewed_at) VALUES (%s,%s,%s,%s,'approved_for_manual_submission',"
        "%s,'direct-writer',%s)",
        (
            DB_TENANT_A,
            case["store_id"],
            case_id,
            artifact_version,
            f"review:direct-{artifact_version}",
            datetime.now(UTC),
        ),
    )


def _mark_ready(env: Env, case_id: str) -> None:
    env.admin.execute(
        "UPDATE grant_dossier_cases SET state='ready_for_user_submission', version=version+1, "
        "updated_at=now() WHERE tenant_id=%s AND case_id=%s",
        (DB_TENANT_A, case_id),
    )


def test_a_review_of_an_older_artifact_cannot_make_the_dossier_ready(env: Env) -> None:
    case_id = _draft_ready_case(env, "stale-review")
    _add_review(env, case_id, 1)
    _add_artifact_version(env, case_id, 2)

    with pytest.raises(psycopg.errors.CheckViolation):
        _mark_ready(env, case_id)
    assert env.case(case_id)["state"] == "draft_ready"

    # Control: the same dossier becomes ready once the newest artifact has its own review,
    # so the refusal above is about the stale review and not about the dossier or the update.
    _add_review(env, case_id, 2)
    _mark_ready(env, case_id)
    assert env.case(case_id)["state"] == "ready_for_user_submission"


def test_a_review_of_the_only_artifact_still_makes_the_dossier_ready(env: Env) -> None:
    case_id = _draft_ready_case(env, "current-review")
    _add_review(env, case_id, 1)
    _mark_ready(env, case_id)
    assert env.case(case_id)["state"] == "ready_for_user_submission"
