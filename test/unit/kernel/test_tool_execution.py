"""Real capability tool adapters: scope, validation and replay safety."""

from datetime import date, datetime

from src.application.use_cases.okf_retrieval import RetrieveKnowledgeUseCase
from src.domain.interfaces.ports import ActionRiskTier, OKFSearchResult
from src.infrastructure.runtime.tool_execution import ToolExecutionRegistry
from test.builders import make_identity, make_sync_decision, make_tool_call
from test.fakes import FakeTenantScope, InMemoryStateRepository


class _OKF:
    def __init__(self, *results: OKFSearchResult) -> None:
        self.results = list(results)

    def search(self, query, type, tags, scope):  # noqa: ANN001, A002
        return list(self.results)

    def view(self, concept_id, scope):  # noqa: ANN001
        return None

    def propose_patch(self, concept_id, patch, rationale):  # noqa: ANN001
        return "pending"


def _okf_result(**overrides) -> OKFSearchResult:
    values = {
        "concept_id": "grant-1",
        "tenant_id": None,
        "scope": "global",
        "title": "Safe grant",
        "snippet": "Applications close this month.",
        "citation_ref": "https://example.test/grant-1",
        "source_url": "https://example.test/grant-1",
        "source_type": "official_api",
        "trust_level": "official",
        "review_status": "approved",
        "sensitivity": "public",
        "injection_policy": "allow",
        "ttl_days": 30,
        "stale": False,
        "score": 0.9,
    }
    values.update(overrides)
    return OKFSearchResult(**values)  # type: ignore[arg-type]


def _grant_repo() -> InMemoryStateRepository:
    repo = InMemoryStateRepository()
    repo.rows.extend(
        [
            {
                "_entity": "stores",
                "id": "s1",
                "tenant_id": "t1",
                "biz_type": "음식점",
                "region": "서울",
                "annual_revenue_krw": 50_000_000,
                "employee_count": 3,
            },
            {
                "_entity": "grants_catalog",
                "id": "catalog-1",
                "tenant_id": None,
                "external_id": "g1",
                "title": "소상공인 지원",
                "region": "서울",
                "apply_end": "20260731",
                "source_url": "https://example.test/g1",
                "confidence": 0.9,
                "ttl_days": 30,
                "extracted_at": "2026-07-01T00:00:00Z",
                # Every requirement axis was read from the notice (the region is stated, the
                # others are read as unrestricted), so the tool may judge the store against it.
                "requirement_axes_extracted": [
                    "biz_type",
                    "region",
                    "annual_revenue_krw",
                    "employee_count",
                ],
            },
        ]
    )
    return repo


def _grant_call():
    identity = make_identity(tenant_id="t1", store_id="s1", run_id="run-1")
    return make_tool_call(
        "draft_grant_match",
        category="domain",
        tier=ActionRiskTier.R2,
        identity=identity,
        arguments={
            "grant_external_id": "g1",
            "draft_fields": {
                "summary": "지원 가능성 검토 초안",
                "eligibility_basis": "공개 공고와 매장 프로필 일치",
                "next_steps": "점주가 원문을 확인",
            },
        },
        evidence_refs=("grant:g1",),
    )


def test_mon03_retry_is_one_reversible_draft_with_immutable_hashes():
    repo = _grant_repo()
    registry = ToolExecutionRegistry(repo, today=lambda: date(2026, 7, 13))
    scope = FakeTenantScope("t1")

    first = registry.execute(_grant_call(), scope, decision=make_sync_decision())
    second = registry.execute(_grant_call(), scope, decision=make_sync_decision())

    assert first.success and second.success
    assert first.payload_ref == second.payload_ref
    rows = repo.query("grant_applications", {}, scope)
    assert len(rows) == 1
    assert rows[0]["status"] == "draft"
    assert len(rows[0]["input_hash"]) == len(rows[0]["preview_hash"]) == 64
    assert "submit" not in repr(rows[0]).lower()
    assert "qualified" not in repr(rows[0]).lower()


def test_a_grant_whose_requirements_were_not_read_is_never_drafted_as_eligible():
    """The driver rows carry no requirements, and an empty restriction is not 'no restriction'.
    Drafting needs every requirement axis read from the notice, so the tool refuses until then."""
    repo = _grant_repo()
    unread = next(row for row in repo.rows if row.get("_entity") == "grants_catalog")
    unread.pop("requirement_axes_extracted", None)
    registry = ToolExecutionRegistry(repo, today=lambda: date(2026, 7, 13))
    scope = FakeTenantScope("t1")

    result = registry.execute(_grant_call(), scope, decision=make_sync_decision())

    assert not result.success
    assert repo.query("grant_applications", {}, scope) == []


def test_a_grant_whose_notice_restricts_the_store_out_is_not_drafted():
    repo = _grant_repo()
    notice = next(row for row in repo.rows if row.get("_entity") == "grants_catalog")
    notice["biz_type"] = "제조업"
    registry = ToolExecutionRegistry(repo, today=lambda: date(2026, 7, 13))
    scope = FakeTenantScope("t1")

    result = registry.execute(_grant_call(), scope, decision=make_sync_decision())

    assert not result.success
    assert repo.query("grant_applications", {}, scope) == []


def test_a_grant_with_only_some_requirement_axes_read_is_not_drafted():
    repo = _grant_repo()
    notice = next(row for row in repo.rows if row.get("_entity") == "grants_catalog")
    notice["requirement_axes_extracted"] = ["region"]
    registry = ToolExecutionRegistry(repo, today=lambda: date(2026, 7, 13))
    scope = FakeTenantScope("t1")

    result = registry.execute(_grant_call(), scope, decision=make_sync_decision())

    assert not result.success
    assert repo.query("grant_applications", {}, scope) == []


def test_a_grant_that_needs_more_employees_than_the_store_has_is_not_drafted():
    repo = _grant_repo()
    notice = next(row for row in repo.rows if row.get("_entity") == "grants_catalog")
    notice["min_employee_count"] = 10
    registry = ToolExecutionRegistry(repo, today=lambda: date(2026, 7, 13))
    scope = FakeTenantScope("t1")

    result = registry.execute(_grant_call(), scope, decision=make_sync_decision())

    assert not result.success
    assert repo.query("grant_applications", {}, scope) == []


def test_unknown_and_invalid_tool_calls_fail_closed_without_write():
    repo = _grant_repo()
    registry = ToolExecutionRegistry(repo, today=lambda: date(2026, 7, 13))
    scope = FakeTenantScope("t1")
    unknown = make_tool_call(
        "auto_submit_grant",
        category="commit",
        tier=ActionRiskTier.R4,
        identity=make_identity(tenant_id="t1", store_id="s1"),
    )
    bad = make_tool_call(
        "draft_grant_match",
        category="domain",
        tier=ActionRiskTier.R2,
        identity=make_identity(tenant_id="t1", store_id="s1"),
        arguments={"grant_external_id": "g1", "draft_fields": {"summary": "missing"}},
    )

    assert registry.execute(unknown, scope, decision=make_sync_decision()).error == "unknown_tool"
    assert not registry.execute(bad, scope, decision=make_sync_decision()).success
    assert repo.query("grant_applications", {}, scope) == []


def test_okf_read_returns_only_bounded_allowlisted_projection_and_opaque_citations():
    raw_secret = "nvapi-this-must-never-leave-storage"
    okf = RetrieveKnowledgeUseCase(
        _OKF(_okf_result(source_url=f"https://example.test/?token={raw_secret}"))
    )
    call = make_tool_call(
        "okf_search",
        category="context",
        tier=ActionRiskTier.R1,
        identity=make_identity(tenant_id="t1", store_id="s1"),
        arguments={"query": "grant"},
    )

    result = ToolExecutionRegistry(_grant_repo(), okf=okf).execute(
        call, FakeTenantScope("t1"), decision=make_sync_decision()
    )

    assert result.success
    assert result.payload_ref and result.payload_ref.startswith("okf-search:sha256:")
    assert result.trusted_projection is not None
    assert result.trusted_projection["hits"][0] == {
        "concept_ref": result.trusted_projection["hits"][0]["concept_ref"],
        "title": "Safe grant",
        "snippet": "Applications close this month.",
        "citation_ref": result.trusted_projection["citations"][0],
        "source_type": "official_api",
        "trust_level": "official",
        "stale": False,
        "score": 0.9,
    }
    assert raw_secret not in repr(result)
    assert result.trusted_projection["citations"][0].startswith("ref:okf/citation/")
    assert set(result.provenance_refs).issuperset(
        {result.payload_ref, result.trusted_projection["citations"][0]}
    )


def test_okf_search_tool_drops_quarantined_and_blocked_concepts_before_the_agent_sees_them():
    """특성화 시험(PLAN_70 D-07): `okf_search` 도구 경로가 injection 필터를 끝까지 지난다.

    세 결과는 injection_policy 말고는 전부 허용 조건이다. 도구 쪽 화이트리스트(sensitivity,
    review_status, trust_level, source_type)가 아니라 `RetrieveKnowledgeUseCase` 의 도메인
    필터가 둘을 걸러야 `blocked_count` 가 2가 된다.
    """
    okf = RetrieveKnowledgeUseCase(
        _OKF(
            _okf_result(concept_id="c-allow", title="Allowed concept", injection_policy="allow"),
            _okf_result(
                concept_id="c-quarantine",
                title="Quarantined concept",
                injection_policy="quarantine",
            ),
            _okf_result(concept_id="c-block", title="Blocked concept", injection_policy="block"),
        )
    )
    call = make_tool_call(
        "okf_search",
        category="context",
        tier=ActionRiskTier.R1,
        identity=make_identity(tenant_id="t1", store_id="s1"),
        arguments={"query": "grant"},
    )

    result = ToolExecutionRegistry(_grant_repo(), okf=okf).execute(
        call, FakeTenantScope("t1"), decision=make_sync_decision()
    )

    assert result.success
    assert result.trusted_projection is not None
    assert [hit["title"] for hit in result.trusted_projection["hits"]] == ["Allowed concept"]
    assert result.trusted_projection["blocked_count"] == 2
    assert "Quarantined concept" not in repr(result)
    assert "Blocked concept" not in repr(result)


def test_manual_read_returns_real_scoped_state_ref():
    repo = _grant_repo()
    repo.rows.append(
        {
            "_entity": "manual_checks",
            "id": "m1",
            "tenant_id": "t1",
            "store_id": "s1",
            "status": "received",
            "submitted_by": "person@example.test",
            "photo_object_path": "private/t1/m1.jpg",
        }
    )
    call = make_tool_call(
        "check_manual_submission",
        category="read",
        tier=ActionRiskTier.R1,
        identity=make_identity(tenant_id="t1", store_id="s1"),
        arguments={"check_id": "m1"},
    )
    result = ToolExecutionRegistry(repo).execute(
        call, FakeTenantScope("t1"), decision=make_sync_decision()
    )
    assert result.success
    assert result.payload_ref == "state:manual_checks:m1"
    assert result.trusted_projection == {
        "schema_version": "manual-check.v1",
        "authority": "tenant_scoped_state",
        "check": {
            "check_ref": "state:manual_checks:m1",
            "content_verified": False,
            "status": "received",
        },
    }
    assert "person@example.test" not in repr(result)
    assert "private/t1/m1.jpg" not in repr(result)


def test_labor_review_reads_only_the_identity_store_and_returns_opaque_ref():
    repo = _grant_repo()
    repo.rows.extend(
        [
            {
                "_entity": "labor_calcs",
                "id": "lc-s1",
                "tenant_id": "t1",
                "store_id": "s1",
                "gross": 120_000,
            },
            {
                "_entity": "labor_calcs",
                "id": "lc-s2",
                "tenant_id": "t1",
                "store_id": "s2",
                "gross": 900_000,
            },
        ]
    )
    identity = make_identity(tenant_id="t1", store_id="s1")
    registry = ToolExecutionRegistry(repo)
    allowed = make_tool_call(
        "review_labor_calculation",
        category="read",
        tier=ActionRiskTier.R1,
        identity=identity,
        arguments={"calculation_id": "lc-s1"},
    )
    other_store = make_tool_call(
        "review_labor_calculation",
        category="read",
        tier=ActionRiskTier.R1,
        identity=identity,
        arguments={"calculation_id": "lc-s2"},
    )

    result = registry.execute(allowed, FakeTenantScope("t1"), decision=make_sync_decision())
    denied = registry.execute(other_store, FakeTenantScope("t1"), decision=make_sync_decision())

    assert result.success and result.payload_ref == "state:labor_calcs:lc-s1"
    assert result.trusted_projection == {
        "schema_version": "labor-calculation.v1",
        "authority": "tenant_scoped_state",
        "calculation": {
            "calculation_ref": "state:labor_calcs:lc-s1",
            "gross_recorded": True,
            "allowances_recorded": False,
            "insurance_recorded": False,
        },
    }
    assert "120000" not in repr(result.trusted_projection)
    assert "900000" not in repr(result.trusted_projection)
    assert not denied.success
    assert denied.error and "exactly one row" in denied.error


def test_schedule_generation_is_real_and_retry_safe():
    repo = _grant_repo()
    repo.rows.append(
        {
            "_entity": "staff",
            "id": "staff-row",
            "tenant_id": "t1",
            "staff_id": "staff-a",
            "is_minor": False,
        }
    )
    arguments = {
        "profiles": [{"staff_id": "staff-a"}],
        "availabilities": [
            {
                "staff_id": "staff-a",
                "windows": [{"start_at": "2026-07-14T09:00:00", "end_at": "2026-07-14T17:00:00"}],
            }
        ],
        "demands": [
            {
                "start_at": "2026-07-14T09:00:00",
                "end_at": "2026-07-14T17:00:00",
                "required_headcount": 1,
            }
        ],
        "peak_from_pos": True,
        "store_rules_loaded": True,
    }
    call = make_tool_call(
        "propose_schedule",
        category="propose",
        tier=ActionRiskTier.R2,
        identity=make_identity(tenant_id="t1", store_id="s1"),
        arguments=arguments,
    )
    registry = ToolExecutionRegistry(repo)
    first = registry.execute(call, FakeTenantScope("t1"), decision=make_sync_decision())
    second = registry.execute(call, FakeTenantScope("t1"), decision=make_sync_decision())
    assert first.success and first.payload_ref == second.payload_ref
    assert len(repo.query("pending_writes", {}, FakeTenantScope("t1"))) == 1
    assert not first.payload_ref.startswith("sync:")


def test_attendance_notification_queues_once_for_authorized_store_target():
    repo = _grant_repo()
    work_date = date(2026, 7, 13)
    repo.rows.extend(
        [
            {
                "_entity": "work_sessions",
                "id": "ws-row",
                "tenant_id": "t1",
                "store_id": "s1",
                "session_id": "ws1",
                "staff_id": "staff-a",
                "work_date": work_date,
                "actual_in": datetime(2026, 7, 13, 9),
                "actual_out": datetime(2026, 7, 13, 18),
                "break_minutes": 60,
                "source": "self_report",
            },
            {
                "_entity": "attendance_records",
                "id": "ar-row",
                "tenant_id": "t1",
                "store_id": "s1",
                "staff_id": "staff-a",
                "work_date": work_date,
                "status": "on_time",
                "worked_hours": 8,
                "planned_hours": 8,
            },
            {
                "_entity": "users",
                "id": "mgr-1",
                "tenant_id": "t1",
                "store_id": "s1",
                "role": "store_mgr",
            },
        ]
    )
    call = make_tool_call(
        "notify_attendance",
        category="notify",
        tier=ActionRiskTier.R2,
        identity=make_identity(tenant_id="t1", store_id="s1"),
        arguments={"session_id": "ws1"},
    )
    registry = ToolExecutionRegistry(repo)
    assert registry.execute(call, FakeTenantScope("t1"), decision=make_sync_decision()).success
    assert registry.execute(call, FakeTenantScope("t1"), decision=make_sync_decision()).success
    assert len(repo.query("notification_deliveries", {}, FakeTenantScope("t1"))) == 1


def test_registry_declares_all_required_real_handlers():
    assert set(ToolExecutionRegistry(_grant_repo()).supported_tools) == {
        "okf_search",
        "draft_grant_match",
        "check_manual_submission",
        "propose_schedule",
        "notify_attendance",
        "review_labor_calculation",
    }
