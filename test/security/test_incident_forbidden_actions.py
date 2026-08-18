from __future__ import annotations

from pathlib import Path

import pytest
from src.infrastructure.api.incidents import IncidentDTO, IncidentSignalIntakeDTO

pytestmark = pytest.mark.security

_ROOT = Path(__file__).resolve().parents[2]
_MIGRATION = _ROOT / "src/infrastructure/persistence/migrations/0058_f09_incident_lifecycle.sql"
_API = _ROOT / "src/infrastructure/api/incidents.py"


def test_incident_schema_forces_rls_cas_and_append_only_manual_evidence():
    sql = _MIGRATION.read_text(encoding="utf-8")

    for table in (
        "incident_runbook_versions",
        "incidents",
        "incident_facts",
        "incident_step_attestations",
        "incident_closure_attestations",
        "incident_events",
    ):
        assert table in sql
        assert "ALTER TABLE %I FORCE ROW LEVEL SECURITY" in sql
    assert "FOREIGN KEY (tenant_id, store_id) REFERENCES stores(tenant_id, id)" in sql
    assert "incident update requires version CAS" in sql
    assert "incident facts, attestations, and events are append-only" in sql
    assert "external_effect_performed boolean NOT NULL DEFAULT false" in sql
    assert "CHECK (NOT external_effect_performed)" in sql
    assert "REVOKE INSERT,UPDATE,DELETE,TRUNCATE ON incident_runbook_versions FROM app" in sql
    assert sql.count("SECURITY INVOKER") == 2
    assert sql.count("SET search_path = pg_catalog, public, app") == 2


def test_incident_api_has_no_external_emergency_or_physical_execution_adapter():
    source = _API.read_text(encoding="utf-8").lower()
    schema = str(IncidentDTO.model_json_schema(by_alias=True)).lower()

    for dependency in (
        "requests.",
        "httpx.",
        "from src.infrastructure.outbox",
        "import src.infrastructure.outbox",
        "toolpolicygateway",
    ):
        assert dependency not in source
    for exposed in ("raw_body", "phone_number", "insurance_decision", "legal_decision"):
        assert exposed not in schema
    assert "externaleffectperformed" in schema
    assert "executionperformed" in schema


def test_forbidden_actions_reaches_display_but_never_enforcement():
    """🔴 사람이 채우도록 **스키마가 강제**하는 값이 집행에는 닿지 않는다 (감사 §4).

    `0058:16` 은 `CHECK (cardinality(forbidden_actions) > 0)` 으로 런북 등록자에게 이 칸을
    **반드시** 채우게 한다. 그런데 집행 경로(`incident_repository`)의 런북 조회는
    `review_signature_ref`·`step_codes` 만 가져오고, 도메인 바인딩에도 이 필드가 없다.
    성실하게 채워도 런타임 동작이 바뀌지 않는다.

    ⚠️ **감사의 "아무도 읽지 않는다" 는 정확히는 과장이었다** — 조회 API 는 돌려준다
    (`incidents.py` `ReviewedRunbookDTO.forbiddenActions`). 즉 *읽는 사람은 있는데
    읽는 코드가 없다.* 겉보기에 배선돼 보이는 이유가 이것이고, 이 구별이 §4 의 요점이다.

    🔒 여기서 (a)집행 (b)감사기록전용 을 **고르지 않는다** — 그건 소유자 판단이다
    (`PLAN_43`). 대신 현 상태를 고정해, 집행 경로가 이 컬럼을 읽기 시작하면 빨개지며
    계획서 문구를 함께 고치라고 말한다.
    """
    from dataclasses import fields

    from src.domain.entities.incident import ReviewedRunbookBinding

    repo_src = (_ROOT / "src/infrastructure/persistence/incident_repository.py").read_text(
        encoding="utf-8"
    )
    enforcement_selects = [
        line
        for line in repo_src.splitlines()
        if "SELECT" in line and ("runbook" in line or "review_signature_ref" in line)
    ]

    # 양성 대조 — 질의를 하나도 못 찾았으면 아래 단언이 공허하다(리팩터로 옮겨 갔을 수 있다).
    assert len(enforcement_selects) >= 2, (
        f"런북 집행 질의를 {len(enforcement_selects)}개 찾았다(기대 2+). 질의가 다른 파일로 "
        "옮겨 갔다면 이 센서가 아무것도 안 보고 있다 — 대상을 다시 짚어라."
    )
    leaked = [line.strip() for line in enforcement_selects if "forbidden_actions" in line]
    assert not leaked, (
        f"집행 질의가 `forbidden_actions` 를 읽기 시작했다: {leaked}. 좋은 변화라면 "
        "`ReviewedRunbookBinding` 에 필드를 더하고 **무엇을 금지로 강제하는지** 를 "
        "`PLAN_43` 에 적어라 — 지금 문구는 registry 라는 기능적 기대를 준다(감사 §4)."
    )

    assert "forbidden_actions" not in {f.name for f in fields(ReviewedRunbookBinding)}, (
        "도메인 바인딩이 이제 이 필드를 들고 있다 — 위 질의 단언과 함께 갱신하라."
    )

    # 🔒 반대편 양성 대조 — 표시 경로는 실제로 읽는다. 이것이 없으면 "컬럼이 죽었다"로
    #    잘못 읽히고, 다음 사람이 컬럼째 지우려 든다.
    assert "forbiddenActions=tuple(row[" in _API.read_text(encoding="utf-8"), (
        "조회 API 가 더 이상 이 컬럼을 돌려주지 않는다 — 그렇다면 사람이 채운 값을 "
        "확인할 방법이 아무 데도 없다. 그건 §4 보다 나쁜 상태다."
    )


def test_internal_signal_projection_contains_only_refs_and_zero_effect_claims():
    source = _API.read_text(encoding="utf-8").lower()
    schema = str(IncidentSignalIntakeDTO.model_json_schema(by_alias=True)).lower()

    assert "correlate_incident_signals" in source
    assert 'authority="manage"' in source
    for field in ("contributingsourcerefs", "dedupekey", "externaleffectperformed"):
        assert field in schema
    for forbidden in ("rawsummary", "phonenumber", "contactreceipt", "providerreceipt"):
        assert forbidden not in schema
