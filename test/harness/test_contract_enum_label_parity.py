"""웹의 **라벨 표**가 백엔드 enum 정본과 같은 어휘를 쓰는지 고정한다 (PLAN_54 x3).

🔴 **왜 이 파일이 따로 생겼나** (2026-08-21). 아홉 묶음 중 다섯이 각자
   `test_feature_view_vocabulary_parity.py` 를 넓히겠다고 적었다. 그 파일은 웹이 **비교하는
   리터럴**(`data.x === '...'`)을 본다 — 다른 병이다. 여기서 보는 것은 웹이 **번역하는 키**
   (`const X_LABEL: Record<string, string>`)이고, 증상이 정반대다:

     비교 리터럴이 틀리면 → 분기가 한쪽으로 고정돼 **화면이 통째로** 빈다.
     라벨 키가 틀리면    → 그 값이 올 때만 **영문 은어가 한 줄** 샌다.

   뒤엣것은 화면이 정상으로 보이므로 아무도 모른다. 실측(2026-08-21):
   `LIST_STATE_LABEL` 이 `IncidentState` 6개 중 3개, `CustomerCaseState` 12개 중 2개만
   번역하고, 계약에 **없는 값 `mitigating` 을 지어냈다.**

🔒 **몫별로 센다.** 합계 하한(`len(all) >= 40`)은 한쪽이 늘고 한쪽이 줄면 상쇄되어
   무력하다 — 이 레포가 *"리팩터가 센서를 실명시킨다"* 에서 배운 것이다. 그래서 쌍마다
   백엔드 개수·웹 개수를 **정확히** 못박는다(`== N`). 계약이 늘면 이 숫자가 빨개지고,
   그때 **라벨과 숫자를 함께** 갱신하는 것이 그 작업의 일부가 된다.

🔒 **대조 대상을 센서가 재구성하지 않는다.** 백엔드는 AST 로, 웹은 소스 파일에서 읽는다.
   여기서 기대 목록을 손으로 적으면 검사가 아니라 정의가 된다.
"""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]

_MANAGER_VO = _ROOT / "src" / "domain" / "value_objects" / "manager.py"
_INCIDENT = _ROOT / "src" / "domain" / "entities" / "incident.py"
_CUSTOMER_CASE = _ROOT / "src" / "domain" / "entities" / "customer_case.py"
_RUNTIME_CONTROL = _ROOT / "src" / "domain" / "interfaces" / "ports" / "runtime_control.py"
_MANAGER_CONTRACTS = _ROOT / "src" / "infrastructure" / "api" / "manager_contracts.py"
_MANAGER_STOP_PROGRESS = _ROOT / "src/domain/services/manager_case_stop_progress.py"
_MANAGER_NEXT_CHECK_DISPLAY = _ROOT / "src/domain/services/manager_next_check_display.py"
_DELIVERY_STAGE = _ROOT / "src/domain/value_objects/delivery_stage.py"
_MANAGER_WORK_STATE = _ROOT / "web/lib/manager-work-state.ts"

_CASE_LABELS = _ROOT / "web" / "lib" / "case-labels.ts"
_MANAGER_CONVERSATION_CONTRACT_TS = _ROOT / "web" / "lib" / "manager-conversation-contract.ts"
_MANAGER_CONVERSATION_VIEW_TS = _ROOT / "web" / "lib" / "manager-conversation-view.ts"
_MANAGER_CONVERSATION_PY = _ROOT / "src" / "domain" / "entities" / "manager_conversation.py"
_MANAGER_INTENT_PY = _ROOT / "src" / "domain" / "entities" / "manager_intent.py"
_FEATURE_VIEWS = _ROOT / "web" / "lib" / "feature-views.ts"
_FEATURE_VOCAB = _ROOT / "web" / "lib" / "feature-vocab.ts"
_INCIDENT_CLOSURE_TS = _ROOT / "web" / "lib" / "incident-closure.ts"
_OPERATION_SESSION_TS = _ROOT / "web" / "lib" / "operation-session.ts"
_OPERATION_SESSION_PY = _ROOT / "src" / "domain" / "entities" / "operation_session.py"
_FINANCE = _ROOT / "src" / "infrastructure" / "api" / "finance.py"

# 매장·정산 (PLAN_54 C4 Phase 1)
_ONBOARDING = _ROOT / "src" / "domain" / "entities" / "onboarding.py"
_STORE_DETAIL = _ROOT / "web" / "lib" / "store-detail.ts"
_ONBOARDING_STATUS = _ROOT / "web" / "lib" / "onboarding-status.ts"
_REGISTRATION_BOARD = _ROOT / "web" / "components" / "StoreRegistrationBoard.tsx"
_BILLING_PANEL = _ROOT / "web" / "components" / "BillingPanel.tsx"
_BILLING_STATE = _ROOT / "web" / "lib" / "billing-state.ts"
# 🔴 2026-08-23: `ROLE_LABEL` 이 `shell-identity.ts` 에서 여기로 내려왔다. 이유는 스타일이
#    아니라 **번들 경계**다 — `shell-identity` 는 `auth` → `next/headers` 를 끌고 오므로
#    클라이언트 컴포넌트가 그 파일에서 무엇 하나만 가져와도 페이지가 500 이 된다(실측).
#    ⚠️ 이 경로가 틀리면 `_label_map` 이 조용히 `{}` 를 돌려준다 — 아래 테스트의
#       `assert labels` 가 그 침묵을 막는 가드다.
_ROLE_LABEL_TS = _ROOT / "web" / "lib" / "role-label.ts"
_AUTHZ = _ROOT / "src" / "infrastructure" / "api" / "authz.py"
# 업무 지시 (PLAN_54 C5 Phase 6)
_STAFF_TASKS_TS = _ROOT / "web" / "lib" / "staff-tasks.ts"
# 사람 관리 (PLAN_54 C6 Phase 1)
_ATTENDANCE_HISTORY_TS = _ROOT / "web" / "lib" / "attendance-history.ts"
_CHECKLIST_BOARD_TSX = _ROOT / "web" / "components" / "ChecklistJudgmentBoard.tsx"
_LABOR_CORRECTION_TSX = _ROOT / "web" / "components" / "LaborCorrectionSection.tsx"
_ATTENDANCE_VO = _ROOT / "src" / "domain" / "value_objects" / "attendance.py"
_SHIFT = _ROOT / "src" / "domain" / "entities" / "shift.py"
_OPS_DEEP_TS = _ROOT / "web" / "lib" / "ops-deep.ts"
_SCHEDULE_AUTHORING_TS = _ROOT / "web" / "lib" / "schedule-authoring.ts"
_SCHEDULE_APPROVAL_TS = _ROOT / "web" / "lib" / "schedule-approval.ts"
_SCHEDULES_PY = _ROOT / "src" / "infrastructure" / "api" / "schedules.py"
_WEB_LIB = _ROOT / "web" / "lib"
# 물건 — 재고·발주 (PLAN_54 C8 Phase 1)
_INTERNAL_OPS_PY = _ROOT / "src" / "infrastructure" / "api" / "internal_operations.py"
_PHASE2_OPS_PY = _ROOT / "src" / "application" / "use_cases" / "phase2_operations.py"
_WEB_COMPONENTS = _ROOT / "web" / "components"
_PHASE2_GROWTH = _ROOT / "src" / "domain" / "entities" / "phase2_growth.py"
_ECOUNT_EXPORT_MIGRATION = (
    _ROOT
    / "src"
    / "infrastructure"
    / "persistence"
    / "migrations"
    / "0273_p71_order_export_ecount_format.sql"
)
_F07_MIGRATION = (
    _ROOT
    / "src"
    / "infrastructure"
    / "persistence"
    / "migrations"
    / "0056_f07_inventory_proposals.sql"
)
#: import 로 읽는 어휘는 파일 경로가 필요 없다 — 그래도 `Pair` 모양을 지키려고 둔다.
_OPERATIONS_MODULE = "src.infrastructure.api.operations"
_OPERATIONS_PY = _ROOT / "src" / "infrastructure" / "api" / "operations.py"
_PAYROLL_GATE_PY = _ROOT / "src" / "domain" / "services" / "payroll_close_gate.py"
_PAYROLL_GATE_MODULE = "src.domain.services.payroll_close_gate"
_PAYROLL_LABELS_TS = _ROOT / "web" / "lib" / "payroll-labels.ts"
_CAMPAIGN_PY = _ROOT / "src" / "domain" / "services" / "campaign_opportunity.py"
_CAMPAIGN_MODULE = "src.domain.services.campaign_opportunity"
_GROWTH_PY = _ROOT / "src" / "infrastructure" / "api" / "growth.py"
_GROWTH_MODULE = "src.infrastructure.api.growth"
_INCIDENTS_PY = _ROOT / "src" / "infrastructure" / "api" / "incidents.py"
_INCIDENTS_MODULE = "src.infrastructure.api.incidents"
# 돈 — 지원사업 (PLAN_54 C9 Phase 2)
_GRANTS_PY = _ROOT / "src" / "infrastructure" / "api" / "grants.py"
_GRANT_MATCH_PY = _ROOT / "src" / "domain" / "services" / "grant_match.py"
_GRANT_ENTITY_PY = _ROOT / "src" / "domain" / "entities" / "grant.py"
_GRANT_DOSSIER_PY = _ROOT / "src" / "domain" / "entities" / "grant_dossier.py"
_DEEP_AGENT_JOBS_SQL = (
    _ROOT / "src" / "infrastructure" / "persistence" / "migrations" / "0033_deep_agent_jobs.sql"
)
_MEMBERSHIP_SQL = (
    _ROOT / "src" / "infrastructure" / "persistence" / "migrations" / "0015_phase2_platform.sql"
)


# ─────────────────────────────────────────────────────────────────────────────
# 정본 추출 — 백엔드 StrEnum 값
# ─────────────────────────────────────────────────────────────────────────────
def _enum_values(path: Path, class_name: str) -> set[str]:
    """`class X(StrEnum): A = "a"` 의 **값**을 AST 로 읽는다.

    `"클래스.필드"` 로 부르면 **pydantic `Literal` 필드**를 읽는다(PLAN_54 C5 Phase 6).
    모든 계약 어휘가 `StrEnum` 인 것은 아니다 — 업무 지시 상태는
    `StaffTaskStatusBody.status: Literal["todo", "in_progress", "done"]` 이 정본이고,
    그것을 못 읽으면 그 표만 감시 밖에 남는다. 🔒 **필드를 지정해서** 읽는다. 클래스의
    모든 `Literal` 을 합치면 무관한 필드의 값이 상태 어휘로 섞인다.

    🔒 정규식으로 긁지 않는다 — 이 레포는 주석·docstring 안의 같은 문자열에 헛맞는
       문자열 센서를 이미 여러 번 만들었다. AST 는 주석을 보지 않는다.
    """
    if class_name.startswith("literal:"):
        return _literal_alias(path, class_name.removeprefix("literal:"))
    if class_name.startswith("import:"):
        return _imported_values(class_name.removeprefix("import:"))
    class_name, _, field_name = class_name.partition(".")
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef) or node.name != class_name:
            continue
        values: set[str] = set()
        for stmt in node.body:
            if field_name:
                if (
                    isinstance(stmt, ast.AnnAssign)
                    and isinstance(stmt.target, ast.Name)
                    and stmt.target.id == field_name
                    and isinstance(stmt.annotation, ast.Subscript)
                ):
                    values |= {
                        element.value
                        for element in ast.walk(stmt.annotation)
                        if isinstance(element, ast.Constant) and isinstance(element.value, str)
                    }
            elif isinstance(stmt, ast.Assign) and isinstance(stmt.value, ast.Constant):
                if isinstance(stmt.value.value, str):
                    values.add(stmt.value.value)
        return values
    return set()


def _literal_alias(path: Path, name: str) -> set[str]:
    """모듈 수준 `X = Literal["a", "b"]` 의 값 (PLAN_54 C9 Phase 2).

    🔴 `_enum_values` 는 `ClassDef` 만 걷는다. 그런데 지원사업 **요건 판정**의 정본은
       클래스가 아니라 모듈 수준 별칭이다 — `MatchStatus = Literal["pass", …]`.
       클래스가 아니라는 이유 하나로 이 어휘만 감시 밖에 있었고, 화면은 그 값을
       **백엔드가 금지한 주장**으로 옮기고 있었다(`eligibility_confirmed`).
    """
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in tree.body:
        if not isinstance(node, ast.Assign) or not isinstance(node.value, ast.Subscript):
            continue
        if name not in [t.id for t in node.targets if isinstance(t, ast.Name)]:
            continue
        return {
            element.value
            for element in ast.walk(node.value)
            if isinstance(element, ast.Constant) and isinstance(element.value, str)
        }
    return set()


def _imported_values(dotted: str) -> set[str]:
    """`모듈:이름` 을 **실제로 import** 해서 그 안의 문자열들을 읽는다 (C6 Phase 1).

    🔒 **여기서만 AST 를 안 쓴다.** 계약 어휘가 항상 `StrEnum` 이나 `Literal` 인 것은
       아니다 — 일일 예외 kind 는 딕셔너리 값들과 상수 둘을 합친 `frozenset` 이고,
       그런 **계산된 값**은 AST 로 읽으면 내가 계산식을 재구현하는 꼴이 된다. 그것이
       바로 이 파일이 금하는 *"센서가 대상을 재구성하면 검사가 아니라 정의다"* 다.
       import 는 재구성이 아니라 **그 값 자체**라 더 정확하다.

    ⚠️ 대신 import 부작용을 진다. 이 모듈은 이미 다른 harness 센서가 import 하므로
       새로 지는 위험은 없다.
    """

    from importlib import import_module

    module_name, _, attribute = dotted.rpartition(":")
    value = getattr(import_module(module_name), attribute)
    return {str(item) for item in value}


# ─────────────────────────────────────────────────────────────────────────────
# 대조 대상 추출 — 웹 라벨 표
# ─────────────────────────────────────────────────────────────────────────────
def _strip_ts_comments(source: str) -> str:
    """⚠️ 주석을 먼저 걷어낸다 — 이 레포의 주석에는 **틀렸던 옛 값**이 설명으로 인용된다."""
    source = re.sub(r"/\*.*?\*/", "", source, flags=re.DOTALL)
    return re.sub(r"//[^\n]*", "", source)


def _strip_ts_imports(source: str) -> str:
    """🔴 **import 는 부르는 것이 아니다** (실측 2026-08-23).

    `이름 in 소스` 만 물으면 import 줄 하나가 *"부르는 곳이 있다"* 로 세어진다 — 실제로
    뮤테이션(라벨 함수를 원문으로 갈아치우기)에서 이 센서가 **초록으로 남았다.** 이
    레포가 이미 적어 둔 *"`in` 은 어딘가에 있다만 묻는다"* 의 같은 모양이다.
    """
    return re.sub(r"import\s[^;]*?from\s+'[^']*';", "", source, flags=re.DOTALL)


def _record_body(source: str, name: str) -> str:
    """`const NAME: Record<string, …> = { … }` 의 중괄호 안쪽."""

    # 🔴 `Record<string,` 만 찾고 있었다(2026-08-23). 그런데 키를 계약 union 으로 좁힌
    #    표(`Record<AttendanceStatus, string>`)는 **못 읽고 조용히 `{}` 를 돌려준다** —
    #    그러면 그 쌍은 등재해도 무의미하다. 키 타입을 좁히는 것은 더 엄격한 쪽이므로
    #    그것을 감시에서 빼는 것은 정확히 거꾸로다. 첫 타입 인자를 열어 둔다.
    match = re.search(rf"const\s+{name}(?:\s*:\s*Record<[^,<>]+,\s*[^>]+>)?\s*=\s*\{{", source)
    if match is None:
        return ""
    depth = 0
    start = match.end() - 1
    for index in range(start, len(source)):
        if source[index] == "{":
            depth += 1
        elif source[index] == "}":
            depth -= 1
            if depth == 0:
                return source[start + 1 : index]
    return ""


def _top_level_entries(body: str) -> dict[str, str]:
    """최상위 `KEY: <값>` 만 잘라 낸다 (PLAN_54 C4 Phase 1 에서 일반화).

    🔒 정규식 하나로 훑으면 **중첩 객체 안의 필드가 최상위 키로 잡힌다** —
       `{ MATCH_PENDING: { text: '…', tone: 'sys' } }` 에서 `text`·`tone` 이 상태 키로
       세어진다. 그러면 개수는 그럴듯한데 대조가 통째로 헛돈다.
    """

    entries: dict[str, str] = {}
    depth = 0
    key: str | None = None
    buffer = ""
    index = 0
    while index < len(body):
        if depth == 0 and key is None:
            head = re.match(r"\s*([A-Za-z_][A-Za-z0-9_]*)\s*:", body[index:])
            if head:
                key = head.group(1)
                index += head.end()
                buffer = ""
                continue
            index += 1
            continue
        char = body[index]
        if char in "{[":
            depth += 1
        elif char in "}]":
            depth -= 1
        elif char == "'":
            # 문자열 안의 중괄호·쉼표가 구조로 읽히면 안 된다.
            end = body.index("'", index + 1)
            buffer += body[index : end + 1]
            index = end + 1
            continue
        elif char == "," and depth == 0:
            entries[key or ""] = buffer.strip()
            key = None
            index += 1
            continue
        buffer += char
        index += 1
    if key is not None and buffer.strip():
        entries[key] = buffer.strip()
    return entries


def _label_map(path: Path, name: str, *, value_key: str | None = None) -> dict[str, str]:
    """`const NAME: Record<string, …> = { key: 라벨, … }` 를 읽는다.

    `value_key` 는 값이 객체일 때 사람 말이 담긴 필드다(`{ label: '…' }` / `{ text: '…' }`).
    """

    body = _record_body(_strip_ts_comments(path.read_text(encoding="utf-8")), name)
    if not body:
        return {}

    entries: dict[str, str] = {}
    for key, raw in _top_level_entries(body).items():
        if value_key is None:
            direct = re.match(r"'([^']*)'", raw)
            if direct:
                entries[key] = direct.group(1)
            continue
        nested = re.search(rf"\b{value_key}\s*:\s*'([^']*)'", raw)
        if nested:
            entries[key] = nested.group(1)
    return entries


def test_plain_constant_label_map_is_not_silently_omitted() -> None:
    source = "export const SAMPLE_LABELS = { sales: '매출' } as const;"
    assert _top_level_entries(_record_body(source, "SAMPLE_LABELS")) == {"sales": "'매출'"}
    assert _record_body(source, "OTHER_LABELS") == ""


def test_work_stop_labels_cover_every_current_stop_and_delivery_claim() -> None:
    states = _enum_values(_MANAGER_STOP_PROGRESS, "StopProgressState")
    deliveries = _enum_values(_MANAGER_STOP_PROGRESS, "literal:StopDelivery")
    assert len(states) == 4 and len(deliveries) == 5
    # none은 중단이 없다는 뜻이므로 기존 상태를 보이고 발송 알림은 숨긴다(Vitest 회귀).
    stop_labels = _label_map(_MANAGER_WORK_STATE, "STOP_LABEL")
    delivery_labels = _label_map(_MANAGER_WORK_STATE, "DELIVERY_LABEL")
    assert set(stop_labels) == states - {"none"}
    assert set(delivery_labels) == deliveries - {"none"}
    assert all(
        re.search("[가-힣]", value) for value in (*stop_labels.values(), *delivery_labels.values())
    )


def test_delivery_stage_labels_cover_every_stage_the_briefing_can_send() -> None:
    """알림 전달 단계(P71-F014, migration 0282)의 모든 값에 사람 말 라벨이 있습니다.

    라벨이 빠진 단계가 오면 알림함 카드에 `provider_accepted` 같은 원문이 그대로 보입니다.
    """
    stages = _enum_values(_DELIVERY_STAGE, "DeliveryStage")
    labels = _label_map(_CASE_LABELS, "DELIVERY_STAGE_LABEL")
    assert len(stages) == 6
    assert set(labels) == stages
    assert all(re.search("[가-힣]", value) for value in labels.values())


def test_next_check_labels_cover_the_ledger_and_consumer_display_contract() -> None:
    states = _enum_values(_MANAGER_NEXT_CHECK_DISPLAY, "NextCheckDisplay")
    labels = _label_map(_CASE_LABELS, "NEXT_CHECK_LABEL")
    assert len(states) == 8
    assert set(labels) == states
    assert labels.pop("none") == ""  # 약속 없음은 안내 문장을 표시하지 않는다.
    assert all(re.search("[가-힣]", value) for value in labels.values())


def _activity_web_labels() -> dict[str, dict[str, str]]:
    """`ACTIVITY_LABELS` 는 종류 -> 상태 -> 문장의 두 단계 표라 `Pair` 로 읽지 못한다."""
    source = _strip_ts_comments((_ROOT / "web/lib/manager-activity.ts").read_text(encoding="utf-8"))
    # `_record_body` 는 한 단계 `Record<…>` 타입만 읽는다. 중첩 Record 는 여기서 직접 연다.
    match = re.search(r"const\s+ACTIVITY_LABELS\s*:[^=]*=\s*\{(.*?)\n\};", source, re.S)
    assert match is not None, "ACTIVITY_LABELS 를 읽지 못했다"
    body = match.group(1)
    tables: dict[str, dict[str, str]] = {}
    for kind, inner in re.findall(r"(\w+):\s*\{([^{}]*)\}", body):
        tables[kind] = dict(re.findall(r"(\w+):\s*'([^']*)'", inner))
    return tables


def test_activity_labels_match_every_backend_activity_kind_and_status() -> None:
    """웹 활동 문장은 백엔드 `ActivityEntry.label` 과 종류·상태별로 같아야 한다."""
    from datetime import UTC, datetime, timedelta

    from src.domain.entities.manager_activity import ActivityEntry, ActivityKind
    from src.domain.value_objects.run_state import TERMINAL_STATES

    uid = "11111111-1111-4111-8111-111111111111"
    now = datetime(2026, 10, 10, tzinfo=UTC)
    candidates = (
        {"recorded", "active", "pending"}
        | {str(s) for s in TERMINAL_STATES}
        | {
            "detected",
            "assessing",
            "planned",
            "awaiting_approval",
            "executing",
            "monitoring",
            "needs_takeover",
        }
    )
    backend: dict[str, dict[str, str]] = {}
    for kind in ActivityKind:
        later = now + timedelta(hours=1) if kind is ActivityKind.FOLLOWUP_SCHEDULED else None
        approval = f"approval:{uid}" if kind is ActivityKind.APPROVAL_PENDING else None
        for status in sorted(candidates):
            try:
                entry = ActivityEntry(
                    entry_id=f"{kind.value}:{uid}",
                    kind=kind,
                    store_id=uid,
                    occurred_at=now,
                    status=status,
                    scheduled_for=later,
                    case_id=uid,
                    approval_id=approval,
                )
            except Exception:  # noqa: BLE001 - 이 종류의 실제 수명주기 밖 상태다.
                continue
            backend.setdefault(kind.value, {})[status] = entry.label
    web = _activity_web_labels()
    assert len(backend) == len(ActivityKind) and sum(map(len, backend.values())) >= 18
    assert web == backend


def test_return_kind_labels_match_only_verified_return_adapters() -> None:
    from src.infrastructure.governance.return_artifact import RETURN_SOURCES

    labels = _label_map(_ROOT / "web/lib/data-return.ts", "RETURN_KIND_LABELS")
    assert set(labels) == set(RETURN_SOURCES) | {"knowledge_original"}
    assert all(re.search("[가-힣]", value) for value in labels.values())


def test_hq_manual_missing_fields_have_korean_labels() -> None:
    """Translate every actual domain completeness key, including item fields."""
    from src.domain.entities.work_plan_draft import ManualItemDraft, ManualWorkPlanBody

    empty = ManualWorkPlanBody("open", None, None, ())
    partial = ManualWorkPlanBody("open", None, None, (ManualItemDraft(item_id="probe"),))
    required = set(empty.missing_fields()) | {
        field.rsplit(".", 1)[-1] for field in partial.missing_fields()
    }
    labels = _label_map(_WEB_COMPONENTS / "OperationStandardsAuthor.tsx", "FIELD_LABELS")
    assert required and set(labels) == required
    assert all(re.search(r"[가-힣]", value) for value in labels.values())


# ─────────────────────────────────────────────────────────────────────────────
# 쌍 정의
# ─────────────────────────────────────────────────────────────────────────────
@dataclass(frozen=True)
class Pair:
    """한 라벨 표와 그것이 번역해야 하는 백엔드 enum 들."""

    label: str
    web_file: Path
    web_map: str
    web_size: int
    """🔒 몫별 하한 — 정확히 이 개수여야 한다. 합계로 세면 상쇄되어 무력하다."""
    required: tuple[tuple[Path, str, int], ...]
    """(파일, enum 이름, **그 enum 의 값 개수**) — 전부 라벨이 있어야 한다."""
    permitted: tuple[tuple[Path, str, int], ...] = field(default=())
    """웹 표에 있어도 되지만 **없어도 되는** 출처(다른 봉투에서 흘러올 수 있는 값)."""
    web_value_key: str | None = None
    """값이 객체일 때 사람 말이 담긴 필드(`{ label: '…' }`). 문자열 표면 `None`."""


_PAIRS: tuple[Pair, ...] = (
    Pair(
        label="기존 증빙 지식 잡 상태 (IngestStatus)",
        web_file=_WEB_LIB / "tax-handoff.ts",
        web_map="TAX_UPLOAD_LABELS",
        web_size=9,
        required=((_ROOT / "src/domain/value_objects/knowledge.py", "IngestStatus", 9),),
    ),
    Pair(
        label="케이스 주의도 (UserAttention)",
        web_file=_CASE_LABELS,
        web_map="ATTENTION_LABEL",
        web_size=4,
        required=((_MANAGER_VO, "UserAttention", 4),),
    ),
    Pair(
        label="케이스 생애주기 (CaseLifecycle)",
        web_file=_CASE_LABELS,
        web_map="LIFECYCLE_LABEL",
        web_size=10,
        required=((_MANAGER_VO, "CaseLifecycle", 10),),
    ),
    Pair(
        label="실행 상태 (ExecutionStatus)",
        web_file=_CASE_LABELS,
        web_map="EXECUTION_LABEL",
        web_size=18,
        required=((_MANAGER_VO, "ExecutionStatus", 18),),
    ),
    Pair(
        label="상태 근거 (StatusBasis)",
        web_file=_CASE_LABELS,
        web_map="BASIS_LABEL",
        web_size=6,
        required=((_MANAGER_VO, "StatusBasis", 6),),
    ),
    Pair(
        label="행동 위험도 (ActionRiskTier)",
        web_file=_CASE_LABELS,
        web_map="RISK_TIER_LABEL",
        web_size=5,
        required=((_RUNTIME_CONTROL, "ActionRiskTier", 5),),
    ),
    Pair(
        label="목록 종류 (IncidentType · CustomerCaseType)",
        web_file=_FEATURE_VIEWS,
        web_map="LIST_KIND_LABEL",
        web_size=8,
        required=(
            (_INCIDENT, "IncidentType", 6),
            (_CUSTOMER_CASE, "CustomerCaseType", 2),
        ),
    ),
    Pair(
        # 🔴 실측으로 **여기서** 결함이 나왔다. 두 상태기계를 한 표가 번역하는데
        #    각각 절반도 못 덮고 있었고, 계약에 없는 `mitigating` 이 섞여 있었다.
        label="목록 상태 (IncidentState · CustomerCaseState)",
        web_file=_FEATURE_VIEWS,
        web_map="LIST_STATE_LABEL",
        web_size=21,
        required=(
            (_INCIDENT, "IncidentState", 6),
            (_CUSTOMER_CASE, "CustomerCaseState", 12),
        ),
        # `parseListView` 는 `state` 가 없으면 `severity` 로 떨어진다. 그 봉투도
        # 사람 말로 떨어져야 하지만, 두 요약 DTO 는 `state` 를 항상 실어 보내므로
        # **요구하지 않고 허용만** 한다.
        permitted=((_MANAGER_VO, "CaseSeverity", 5),),
    ),
    Pair(
        # 🔴 **표가 옮겨 다닌다.** 2026-08-25 에 `feature-views.ts` 에서
        #    `case-labels.ts` 로 내려갔다(알림함도 같은 enum 을 그려야 해서). 그러자 이
        #    센서가 **0개를 뽑았고**, 위반이 사라진 것이 아니라 눈이 감긴 것이었다 —
        #    짝인 `test_every_label_map_is_extracted` 가 그것을 잡았다.
        label="실행 범위 (EffectCapability)",
        web_file=_CASE_LABELS,
        web_map="EFFECT_LABEL",
        web_size=5,
        required=((_MANAGER_VO, "EffectCapability", 5),),
    ),
    # ── 매장·정산 (PLAN_54 C4 Phase 1) ──────────────────────────────────────
    Pair(
        label="매장 등록 단계 (StoreOnboardingState)",
        web_file=_STORE_DETAIL,
        web_map="ONBOARDING_STAGE",
        web_size=4,
        web_value_key="label",
        required=((_ONBOARDING, "StoreOnboardingState", 4),),
    ),
    Pair(
        # 🔴 2026-08-23 (C5 Phase 3): 이 두 표는 **웹에 아예 없었다.** F02 백엔드가 완비돼
        #    있고 BFF 도 7경로를 연결해 뒀는데 쓰는 화면이 0장이라, 번역할 자리 자체가
        #    없었던 것이다. 화면이 생기는 순간 영문 코드가 그대로 나갈 자리였다.
        label="점검 항목 판정 (OperationItemStatus)",
        web_file=_OPERATION_SESSION_TS,
        web_map="ITEM_STATUS_LABEL",
        web_size=5,
        required=((_OPERATION_SESSION_PY, "OperationItemStatus", 5),),
    ),
    Pair(
        label="점검 세션 단계 (OperationSessionState)",
        web_file=_OPERATION_SESSION_TS,
        web_map="SESSION_LIFECYCLE_LABEL",
        web_size=7,
        required=((_OPERATION_SESSION_PY, "OperationSessionState", 7),),
    ),
    Pair(
        # 🔴 2026-08-23 (C4 Phase 7): 이 표는 **감시 밖에 있었다.** 같은 enum 을 번역하는
        #    `ONBOARDING_STAGE` 만 등재돼 있었는데, 업장 관리 배지와 등록 이력이 쓰는 것은
        #    이쪽이다. 둘은 실제로 다른 말을 한다(`STORE_ACTIVE` → "운영 중" vs "등록 완료")
        #    — 한쪽만 갱신되는 것이 정확히 이 센서가 잡을 일이라 `MapState` 와 같은 이유로
        #    둘 다 등재한다.
        label="매장 등록 상태 (StoreOnboardingState · 업장 관리 배지·이력)",
        web_file=_ONBOARDING_STATUS,
        web_map="STORE_STATE_LABEL",
        web_size=4,
        required=((_ONBOARDING, "StoreOnboardingState", 4),),
    ),
    Pair(
        label="지도 매칭 단계 (MapState · 상세)",
        web_file=_STORE_DETAIL,
        web_map="MAP_STAGE",
        web_size=4,
        web_value_key="label",
        required=((_ONBOARDING, "MapState", 4),),
    ),
    Pair(
        # 🔴 이 쌍이 있기 전에는 **연체·해지·카드거절** 점주가 신규 점주와 같은 안내를
        #    받았다 — "결제를 등록하면 …" 은 그들에게 *이미 한 일을 하라는 말*이다.
        label="정산 상태 (BillingState)",
        web_file=_BILLING_STATE,
        web_map="BILLING_VIEW",
        web_size=5,
        web_value_key="label",
        required=((_ONBOARDING, "BillingState", 5),),
    ),
    Pair(
        label="Recurring collection state (ChargeLedgerStatus)",
        web_file=_WEB_LIB / "billing-details.ts",
        web_map="CHARGE_LABELS",
        web_size=5,
        required=((_ROOT / "src/infrastructure/billing/recurring.py", "ChargeLedgerStatus", 5),),
    ),
    Pair(
        # 🔴 2026-08-23 (C5 Phase 6): 상류에 3라우트가 다 있었는데 웹 소비자가 0건이라
        #    번역할 자리가 없었다. 이 어휘의 정본은 `StrEnum` 이 아니라 pydantic
        #    `Literal` 이다 — 그래서 추출기를 `"클래스.필드"` 로 넓혔다.
        label="업무 지시 상태 (StaffTaskStatusBody.status)",
        web_file=_STAFF_TASKS_TS,
        web_map="TASK_STATUS_LABEL",
        web_size=3,
        required=((_OPERATIONS_PY, "StaffTaskStatusBody.status", 3),),
    ),
    Pair(
        # 🔴 2026-08-23 (C6 Phase 1): 이 표는 **감시 밖에 있었다.** 7개를 정확히 번역하고
        #    있었지만 그것을 확인하는 것이 아무것도 없었고, 게다가 키 타입을
        #    `Record<AttendanceStatus, string>` 로 좁혀 둔 탓에 센서의 옛 정규식으로는
        #    **읽히지도 않았다**(더 엄격한 표가 감시에서 빠지는 정확히 거꾸로 된 상태).
        label="근태 상태 (AttendanceStatus)",
        web_file=_ATTENDANCE_HISTORY_TS,
        web_map="STATUS_LABEL",
        web_size=7,
        required=((_ATTENDANCE_VO, "AttendanceStatus", 7),),
    ),
    Pair(
        # 🔴 이 어휘의 정본이 **두 군데**였다 — 근태 6종은 딕셔너리, 나머지 2종은
        #    만들어지는 자리의 문자열 리터럴. 그래서 대조할 대상 자체가 없었다.
        #    C6 Phase 1 에서 `DAILY_EXCEPTION_KINDS` 하나로 모았다.
        label="일일 예외 종류 (DAILY_EXCEPTION_KINDS)",
        web_file=_CHECKLIST_BOARD_TSX,
        web_map="KIND_LABEL",
        web_size=8,
        required=((_ATTENDANCE_VO, f"import:{_OPERATIONS_MODULE}:DAILY_EXCEPTION_KINDS", 8),),
    ),
    Pair(
        # 정정이 이어지는 6종에 정정이 이어지지 않는 후보 전용 종류(퇴근 누락)를 더한 7종이다.
        label="근태 예외 종류 (ATTENDANCE_EXCEPTION_TYPES)",
        web_file=_LABOR_CORRECTION_TSX,
        web_map="TYPE_LABEL",
        web_size=7,
        required=((_ATTENDANCE_VO, f"import:{_OPERATIONS_MODULE}:ATTENDANCE_EXCEPTION_TYPES", 7),),
    ),
    Pair(
        # 직원이 본인 정정 요청 상태를 읽는 표(P71-F020). 값이 하나라도 빠지면 그 상태에서
        # 화면이 영문 상태 코드를 그대로 보인다.
        label="근태 정정 요청 상태 (AttendanceCorrectionState)",
        web_file=_WEB_LIB / "staff-correction-list.ts",
        web_map="STAFF_CORRECTION_STATE_LABEL",
        web_size=5,
        required=(
            (
                _ROOT / "src/domain/services/attendance_correction.py",
                "AttendanceCorrectionState",
                5,
            ),
        ),
    ),
    Pair(
        # 점주가 직원 이견에 남기는 답변 결과(P71-F022). 정본은 pydantic Literal이다.
        label="근무표 이견 답변 결과 (ScheduleObjectionResponseBody.outcome)",
        web_file=_WEB_LIB / "schedule-objections.ts",
        web_map="OBJECTION_OUTCOME_LABEL",
        web_size=2,
        required=((_SCHEDULES_PY, "ScheduleObjectionResponseBody.outcome", 2),),
    ),
    Pair(
        # 🔴 2026-08-23 (C6 Phase 1): 화면이 **원문 코드를 그대로** 띄우고 있었다 —
        #    `법정 제약 위반 · weekly_hours_exceeded`. 번역할 표가 아예 없었다.
        # ⚠️ 두 계약이 한 목록으로 합쳐진다. `insufficient_break` 가 양쪽에 다 있어
        #    합집합은 6종이다 — 한쪽만 보고 만들면 나머지가 영문으로 샌다.
        label="근무표 확정 요청의 실행 연결 상태",
        web_file=_SCHEDULE_APPROVAL_TS,
        web_map="RUNTIME_LINKAGE_LABEL",
        web_size=10,
        # 🔴 이 값이 번역되지 않으면 점주가 `awaiting_approval` 같은 영문 은어를 본다.
        #    승인 경계에서 그 한 줄이 *"됐다는 건가 안 됐다는 건가"* 를 가른다.
        required=((_SCHEDULES_PY, "ScheduleApprovalPreparationDTO.runtime_linkage_status", 10),),
    ),
    Pair(
        label="근무표 하드 위반 (ConstraintCode · ConflictCode)",
        web_file=_OPS_DEEP_TS,
        web_map="SCHEDULE_VIOLATION_LABEL",
        web_size=6,
        required=((_SHIFT, "ConstraintCode", 5), (_SHIFT, "ConflictCode", 2)),
    ),
    Pair(
        # 🔴 2026-08-25 (PLAN_56 Phase 7): 바로 위 짝을 고치면서 **옆 열을 안 봤다.**
        #    같은 화면 같은 표에서 점주가 읽던 줄: `입력 대기 · uncovered_slots`.
        #    게다가 세 사유가 전부 *"입력 대기"* 한 라벨이었다 — 위반은 입력이 아니다.
        label="근무표 확정을 막는 사유 (BlockingInputCode)",
        web_file=_OPS_DEEP_TS,
        web_map="SCHEDULE_BLOCKING_INPUT_LABEL",
        web_size=3,
        # 값이 `{ what, how }` 객체다 — 막는 것과 **푸는 법**을 함께 적는다.
        web_value_key="what",
        required=((_SHIFT, "BlockingInputCode", 3),),
    ),
    # ── F04 급여 마감 (C6 Phase 7) ──────────────────────────────────────────
    # 🔴 급여 화면이 네 갈래 어휘를 **전부 원문으로** 그리고 있었다. 점주가 읽던 줄:
    #    `blocked_pending_independent_review` · `attendance_correction_unresolved` ·
    #    `independent_lab01_ed25519_review_missing_or_invalid`. 급여는 점주가 가장
    #    불안해하는 화면이라, 금액이 가려진 이유를 못 읽으면 남는 인상은 "고장 났다" 다.
    # 🔒 상태(`state`)는 여기 없다 — 상류가 같은 응답에 `completion_language` 로 우리말을
    #    이미 싣고 있었고, 화면이 그것을 읽도록 고쳤다. 번역표를 하나 더 만들면 우리말이
    #    두 곳에서 따로 자란다.
    Pair(
        label="급여 초안 검토 상태 (PAYROLL_REVIEW_STATUSES)",
        web_file=_PAYROLL_LABELS_TS,
        web_map="PAYROLL_REVIEW_STATUS_LABEL",
        web_size=3,
        required=((_PAYROLL_GATE_PY, f"import:{_PAYROLL_GATE_MODULE}:PAYROLL_REVIEW_STATUSES", 3),),
    ),
    Pair(
        label="급여 초안 경고 (PAYSLIP_WARNING_CODES)",
        web_file=_PAYROLL_LABELS_TS,
        web_map="PAYROLL_WARNING_LABEL",
        web_size=2,
        required=((_PAYROLL_GATE_PY, f"import:{_PAYROLL_GATE_MODULE}:PAYSLIP_WARNING_CODES", 2),),
    ),
    Pair(
        label="급여 금액 차단 사유 (PAYROLL_CLOSE_BLOCKERS)",
        web_file=_PAYROLL_LABELS_TS,
        web_map="PAYROLL_BLOCKER_LABEL",
        web_size=4,
        required=((_OPERATIONS_PY, f"import:{_OPERATIONS_MODULE}:PAYROLL_CLOSE_BLOCKERS", 4),),
    ),
    Pair(
        # 🔴 이 어휘는 `available_actions` 로 계속 나가고 있었는데 **읽는 화면이 0건**
        #    이었다 — 상류는 "무엇을 하면 열리는지" 를 말해 왔고 점주는 "막혔다" 까지만
        #    봤다. 렌더를 붙였으니 어휘도 감시 안으로 들어온다.
        label="급여 차단 해제 방법 (PAYROLL_CLOSE_ACTIONS)",
        web_file=_PAYROLL_LABELS_TS,
        web_map="PAYROLL_ACTION_LABEL",
        web_size=3,
        required=((_OPERATIONS_PY, f"import:{_OPERATIONS_MODULE}:PAYROLL_CLOSE_ACTIONS", 3),),
    ),
    # ── F10 캐페인 (C7 Phase 1) ────────────────────────────────────
    Pair(
        # 🔴 화면이 넷 중 **셋을 한 문장으로** 접고 있었다 — `recommend_campaign` 이
        #    아니면 전부 *"근거가 부족합니다"*. 그 말이 참인 것은 `insufficient_data`
        #    하나뿐이고, 나머지 둘은 점주가 할 일이 서로 다르다.
        label="캐페인 판정 결과 (CampaignOutcome)",
        web_file=_FEATURE_VOCAB,
        web_map="CAMPAIGN_OUTCOME_HEADLINE",
        web_size=4,
        required=((_CAMPAIGN_PY, f"import:{_CAMPAIGN_MODULE}:CAMPAIGN_OUTCOMES", 4),),
    ),
    Pair(
        # 🔒 `사유`(추천 못 할 이유)와 `한계`(추천하되 이만큼만)는 다른 어휘다.
        #    사유는 계산된 코드라 이 표가 아니라 **행동 센서**가 대조한다
        #    (`test_campaign_vocabulary_parity.py` — 실제로 함수를 돌려 방출될 코드를 모은다).
        label="캠페인 한계 문구 (CAMPAIGN_LIMITATIONS)",
        web_file=_FEATURE_VOCAB,
        web_map="CAMPAIGN_LIMITATION_LABEL",
        web_size=4,
        required=((_GROWTH_PY, f"import:{_GROWTH_MODULE}:CAMPAIGN_LIMITATIONS", 4),),
    ),
    # ── 사고·문의 상세 (PLAN_54 C7 Phase 2) ────────────────────────────────
    Pair(
        label="사고 심각도 (IncidentSeverity)",
        web_file=_FEATURE_VOCAB,
        web_map="INCIDENT_SEVERITY_LABEL",
        web_size=4,
        required=((_INCIDENT, "IncidentSeverity", 4),),
    ),
    Pair(
        label="문의 민감도 (CustomerCaseSensitivity)",
        web_file=_FEATURE_VOCAB,
        web_map="CUSTOMER_SENSITIVITY_LABEL",
        web_size=3,
        required=((_CUSTOMER_CASE, "CustomerCaseSensitivity", 3),),
    ),
    Pair(
        # 🔒 정본이 `StrEnum` 이 아니라 **DTO 의 `Literal` 필드**다. 도메인에는 이 어휘가
        #    없고 API 경계에서만 산다 — 필드를 지정해 읽지 않으면 감시 밖에 남는다.
        label="대응 절차 상태 (IncidentSummaryDTO.runbook_status)",
        web_file=_FEATURE_VOCAB,
        web_map="RUNBOOK_STATUS_LABEL",
        web_size=2,
        required=((_INCIDENTS_PY, "IncidentSummaryDTO.runbook_status", 2),),
    ),
    Pair(
        # 🔴 백엔드가 **사람 수까지 세어** 보내는데 읽는 곳이 0건이던 세 코드다(C7 Phase 6).
        label="캠페인 제외 사유 (CAMPAIGN_AUDIENCE_EXCLUSIONS)",
        web_file=_FEATURE_VOCAB,
        web_map="AUDIENCE_EXCLUSION_LABEL",
        web_size=3,
        required=((_GROWTH_PY, f"import:{_GROWTH_MODULE}:CAMPAIGN_AUDIENCE_EXCLUSIONS", 3),),
    ),
    Pair(
        # 🔴 백엔드가 계산해 실어 보내지만 **읽는 곳이 0건**이던 세 줄이다(C7 Phase 2).
        label="사고 한계 문구 (INCIDENT_LIMITATIONS)",
        web_file=_FEATURE_VOCAB,
        web_map="INCIDENT_LIMITATION_LABEL",
        web_size=3,
        required=((_INCIDENTS_PY, f"import:{_INCIDENTS_MODULE}:INCIDENT_LIMITATIONS", 3),),
    ),
    Pair(
        # 🔴 상태 표와 **네 개가 겹친다.** 그래서 한 표로 넘겨도 돌아가고, 겹치지 않는
        #    셋만 조용히 영문으로 샌다 — 따로 등재하는 이유가 그것이다.
        label="사고 기록 사건 종류 (IncidentEventType)",
        web_file=_FEATURE_VOCAB,
        web_map="INCIDENT_EVENT_LABEL",
        web_size=7,
        required=((_INCIDENT, "IncidentEventType", 7),),
    ),
    Pair(
        # P71-F017: 점주가 사실을 더할 때 고르는 상태. 네 값 모두 화면의 선택지다.
        label="사고 사실 상태 (IncidentFactStatus)",
        web_file=_INCIDENT_CLOSURE_TS,
        web_map="INCIDENT_FACT_STATUS_LABEL",
        web_size=4,
        required=((_INCIDENT, "IncidentFactStatus", 4),),
    ),
    Pair(
        # 🔒 정본이 **두 곳**이다 — API 의 `MatchStatus` 와 도메인의
        #    `EligibilityRuleStatus`. 둘은 같은 값이어야 하고, 갈리면 여기서 터진다
        #    (합집합이 3개를 넘으면 `web_size` 와 안 맞는다).
        label="지원사업 요건 판정 (MatchStatus · EligibilityRuleStatus)",
        web_file=_FEATURE_VOCAB,
        web_map="GRANT_ELIGIBILITY_LABEL",
        web_size=3,
        required=(
            (_GRANTS_PY, "literal:MatchStatus", 3),
            (_GRANT_MATCH_PY, "literal:EligibilityRuleStatus", 3),
        ),
    ),
    Pair(
        # P71-F030 후보 3: 점주가 공고 원문을 읽고 고르는 결과. 세 값 모두 화면의 선택지다.
        # 정본이 두 곳이다 - 도메인 enum 과 API 별칭(본문과 응답 DTO 가 같은 별칭을 쓴다).
        # 어느 한쪽이 늘면 여기서 터진다.
        label="공고 요건 확인 결과 (RequirementOutcome)",
        web_file=_FEATURE_VOCAB,
        web_map="GRANT_REQUIREMENT_OUTCOME_LABEL",
        web_size=3,
        required=(
            (_GRANT_ENTITY_PY, "RequirementOutcome", 3),
            (_GRANTS_PY, "literal:ConfirmationOutcome", 3),
        ),
    ),
    Pair(
        label="준비실 상태 (DossierState)",
        web_file=_FEATURE_VOCAB,
        web_map="DOSSIER_STATE_LABEL",
        web_size=9,
        required=((_GRANT_DOSSIER_PY, "DossierState", 9),),
    ),
    Pair(
        label="지원 결과 (DossierResultDTO.outcome)",
        web_file=_FEATURE_VOCAB,
        web_map="DOSSIER_OUTCOME_LABEL",
        web_size=4,
        required=((_GRANTS_PY, "DossierResultDTO.outcome", 4),),
    ),
    Pair(
        # PLAN68 U03: 메시지 처리 상태는 업무 접수가 아니다. 문구는 U01 계약 함수가 소유한다.
        label="매니저 메시지 처리 (MessageProcessingStatus)",
        web_file=_MANAGER_CONVERSATION_CONTRACT_TS,
        web_map="MESSAGE_PROCESSING_LABELS",
        web_size=4,
        required=((_MANAGER_CONVERSATION_PY, "MessageProcessingStatus", 4),),
    ),
    Pair(
        label="매니저 검토 종류 (ManagerIntentKind + AutonomousIntentKind)",
        web_file=_MANAGER_CONVERSATION_VIEW_TS,
        web_map="INTENT_KIND_LABELS",
        web_size=6,
        required=(
            (_MANAGER_INTENT_PY, "ManagerIntentKind", 5),
            (
                _ROOT / "src/domain/entities/autonomous_manager_intents.py",
                "AutonomousIntentKind",
                3,
            ),
        ),
    ),
    Pair(
        label="매장 기억 종류 (MemoryCategory)",
        web_file=_ROOT / "web" / "lib" / "manager-memory.ts",
        web_map="MEMORY_CATEGORY_LABELS",
        web_size=3,
        required=((_ROOT / "src/domain/entities/manager_memory.py", "MemoryCategory", 3),),
    ),
    Pair(
        label="연결 공급자 (PosProvider)",
        web_file=_ROOT / "web" / "lib" / "manager-connections.ts",
        web_map="PROVIDER_LABEL",
        web_size=3,
        required=((_ROOT / "src/domain/entities/phase2_foundations.py", "literal:PosProvider", 3),),
    ),
    # P71-F049 L2: 연결 설정 화면의 상태, 리뷰 플랫폼, 종류, 다음 행동 라벨.
    Pair(
        label="연결 상태 (ConnectionStatus)",
        web_file=_ROOT / "web" / "lib" / "manager-connections.ts",
        web_map="CONNECTION_STATUS_LABEL",
        web_size=4,
        required=(
            (_ROOT / "src/domain/entities/provider_connection.py", "literal:ConnectionStatus", 4),
        ),
    ),
    Pair(
        label="리뷰 연결 플랫폼 (ReviewPlatform)",
        web_file=_ROOT / "web" / "lib" / "manager-connections.ts",
        web_map="REVIEW_PLATFORM_LABEL",
        web_size=4,
        required=((_PHASE2_GROWTH, "literal:ReviewPlatform", 4),),
    ),
    Pair(
        label="연결 종류 (ConnectorKind)",
        web_file=_ROOT / "web" / "lib" / "manager-connections.ts",
        web_map="CONNECTOR_KIND_LABEL",
        web_size=2,
        required=(
            (_ROOT / "src/domain/entities/provider_connection.py", "literal:ConnectorKind", 2),
        ),
    ),
    Pair(
        label="연결 상태별 다음 행동 (ConnectionNextAction)",
        web_file=_ROOT / "web" / "lib" / "manager-connections.ts",
        web_map="CONNECTION_NEXT_ACTION_LABEL",
        web_size=4,
        required=(
            (
                _ROOT / "src/domain/entities/provider_connection.py",
                "literal:ConnectionNextAction",
                4,
            ),
        ),
    ),
    # PLAN_70 Phase 7.6 반복 책임 화면.
    Pair(
        label="반복 책임 진행 단계 (ManagerResponsibilityDTO.phase)",
        web_file=_ROOT / "web" / "lib" / "manager-responsibilities.ts",
        web_map="PHASE_LABELS",
        web_size=3,
        required=(
            (
                _ROOT / "src/infrastructure/api/manager_responsibilities.py",
                "ManagerResponsibilityDTO.phase",
                3,
            ),
        ),
    ),
    Pair(
        label="반복 책임 완료 조건 종류 (NativeConditionKind)",
        web_file=_ROOT / "web" / "lib" / "manager-responsibilities.ts",
        web_map="CONDITION_LABELS",
        web_size=4,
        required=(
            (
                _ROOT / "src/domain/interfaces/ports/manager_native_responsibility.py",
                "literal:NativeConditionKind",
                4,
            ),
        ),
    ),
    Pair(
        # P71-F042: 입지 자료 행 중 기준일이 있는 범위. 서버가 계산해 `freshness.date_coverage`
        # 로 보내며, 화면은 이 표로만 번역한다(모르는 값은 '기준일 상태 미상').
        label="입지 자료 기준일 범위 (LocationDateCoverage)",
        web_file=_ROOT / "web" / "lib" / "location-freshness.ts",
        web_map="LOCATION_DATE_COVERAGE_LABEL",
        web_size=3,
        required=((_PHASE2_GROWTH, "literal:LocationDateCoverage", 3),),
    ),
    Pair(
        # PLAN71 R2: 목표 진행 화면이 저장된 판정을 번역한다. 모르는 판정은 화면을 만들지 않고
        # 버리지만, 계약에 새 판정이 생기면 이 표와 숫자를 함께 갱신해야 한다.
        label="목표 성공 판정 (OutcomeVerdict)",
        web_file=_ROOT / "web" / "lib" / "manager-goal-progress.ts",
        web_map="VERDICT_LABEL",
        web_size=4,
        required=((_ROOT / "src/domain/entities/manager_goal_criteria.py", "OutcomeVerdict", 4),),
    ),
    Pair(
        label="목표 지표 방향 (MetricDirection)",
        web_file=_ROOT / "web" / "lib" / "manager-goal-progress.ts",
        web_map="DIRECTION_LABEL",
        web_size=4,
        required=((_ROOT / "src/domain/entities/manager_goal_criteria.py", "MetricDirection", 4),),
    ),
)


def _required_values(pair: Pair) -> set[str]:
    values: set[str] = set()
    for path, name, expected in pair.required:
        members = _enum_values(path, name)
        assert len(members) == expected, (
            f"{pair.label}: 정본 {name} 이 {expected}개일 줄 알았는데 {len(members)}개다. "
            f"계약이 바뀌었으면 **라벨 표와 이 숫자를 함께** 갱신하라 — 숫자만 고치면 "
            f"새 값이 영문으로 샌다."
        )
        values |= members
    return values


def _allowed_values(pair: Pair) -> set[str]:
    values = _required_values(pair)
    for path, name, expected in pair.permitted:
        members = _enum_values(path, name)
        assert len(members) == expected, (
            f"{pair.label}: 허용 출처 {name} 이 {expected}개가 아니라 {len(members)}개다."
        )
        values |= members
    return values


# ─────────────────────────────────────────────────────────────────────────────
# 검사
# ─────────────────────────────────────────────────────────────────────────────
def test_registration_board_uses_the_shared_map_stage_labels() -> None:
    """등록 보드의 옛 MAP_LABEL은 mapStage 공통 표로 통합됐습니다."""
    source = _strip_ts_comments(_REGISTRATION_BOARD.read_text(encoding="utf-8"))
    imports = re.findall(r"import\s*\{([^}]+)\}\s*from\s*'@/lib/store-detail'", source, re.S)
    assert any(re.search(r"\bmapStage\b", names) for names in imports)
    assert re.search(r"\bconst\s+map\s*=\s*mapStage\(store\.mapState\)", source)
    assert "map.label" in source and "map.tone" in source
    assert not _record_body(source, "MAP_LABEL")


def test_every_label_map_is_extracted() -> None:
    """🔒 공허한 통과 방지 — 아래 두 검사는 집합 연산이라 추출이 0건이면 그냥 통과한다."""
    for pair in _PAIRS:
        entries = _label_map(pair.web_file, pair.web_map, value_key=pair.web_value_key)
        assert len(entries) == pair.web_size, (
            f"{pair.label}: `{pair.web_map}` 이 {pair.web_size}개일 줄 알았는데 "
            f"{len(entries)}개를 읽었다 ({sorted(entries)}). 표가 바뀌었으면 이 숫자도 "
            f"함께 바꾼다 — 몫별로 세지 않으면 한쪽이 줄어도 합계가 가려 준다."
        )


def test_web_does_not_invent_values_the_backend_never_sends() -> None:
    """지어낸 키는 **영원히 죽은 분기**다 — 그런 값은 오지 않으므로 아무도 못 알아챈다."""
    for pair in _PAIRS:
        web = set(_label_map(pair.web_file, pair.web_map, value_key=pair.web_value_key))
        invented = web - _allowed_values(pair)
        assert not invented, (
            f"{pair.label}: 웹 `{pair.web_map}` 에 계약에 없는 키가 있다: {sorted(invented)}. "
            f"이 키는 절대 매칭되지 않으므로 번역한 셈이 아니다."
        )


def test_every_contract_value_has_a_korean_label() -> None:
    """번역이 빠진 값은 **그 값이 올 때만** 영문 은어로 샌다 — 화면은 정상으로 보인다."""
    for pair in _PAIRS:
        entries = _label_map(pair.web_file, pair.web_map, value_key=pair.web_value_key)
        untranslated = _required_values(pair) - set(entries)
        assert not untranslated, (
            f"{pair.label}: 계약값 {sorted(untranslated)} 에 라벨이 없다. "
            f"이 값이 오는 순간 `{pair.web_map}` 은 원문을 그대로 화면에 흘린다."
        )


def test_labels_are_actually_korean() -> None:
    """라벨 자리에 원문을 복사해 두면 위 두 검사는 통과하고 화면은 그대로 영문이다."""
    hangul = re.compile(r"[가-힣]")
    for pair in _PAIRS:
        for key, value in _label_map(
            pair.web_file, pair.web_map, value_key=pair.web_value_key
        ).items():
            assert hangul.search(value), (
                f"{pair.label}: `{key}` 의 라벨 '{value}' 에 한글이 없다 — "
                f"키를 그대로 옮겨 적은 것이 아닌지 확인하라."
            )


def test_the_sensor_catches_an_invented_key_and_a_missing_label() -> None:
    """🔒 양성 대조 — 집합 차집합은 추출이 죽으면 조용히 통과한다. 두 방향 다 증명한다."""
    lifecycle = _enum_values(_MANAGER_VO, "CaseLifecycle")
    assert lifecycle, "정본 추출이 죽었다"

    # ① 지어낸 키 방향: 계약에 없는 값은 차집합에 남는다.
    assert {"mitigating"} - lifecycle == {"mitigating"}, (
        "'mitigating' 이 계약에 생겼다면 이 양성 대조를 다른 값으로 바꿔라"
    )
    # ② 빠진 라벨 방향: 라벨 표에서 하나를 빼면 차집합에 남는다.
    labels = set(_label_map(_CASE_LABELS, "LIFECYCLE_LABEL"))
    assert labels, "웹 추출이 죽었다"
    assert lifecycle - (labels - {"resolved"}) == {"resolved"}


def _inline_dict_key_values(path: Path, function: str, key: str) -> set[str]:
    """`def <function>(…): … {"<key>": "a" if c else "b"} …` 의 **문자열 값**을 AST 로 읽는다.

    ⚠️ 모든 계약값이 `StrEnum` 인 것은 아니다. 재고 품목 상태는 응답을 만드는 자리에서
       조건식으로 **인라인 생성**된다. 정본이 없다고 대조를 포기하면 그 표만 센서 밖에
       남는데, 하필 이 값은 *"판단 불가"* 와 *"발주 제안 가능"* 을 가르는 자리다.

    🔒 함수로 범위를 좁힌다 — 같은 파일의 다른 엔드포인트(`get_order_proposal`)가
       `proposal_ready` 를 **다른 뜻으로** 쓰고 `legacy_unversioned` 를 함께 낸다.
       파일 전체를 긁으면 그 값이 섞여 들어와 대조가 조용히 넓어진다.
    """
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not isinstance(node, ast.FunctionDef) or node.name != function:
            continue
        values: set[str] = set()
        for inner in ast.walk(node):
            if not isinstance(inner, ast.Dict):
                continue
            for dict_key, dict_value in zip(inner.keys, inner.values, strict=True):
                if not (isinstance(dict_key, ast.Constant) and dict_key.value == key):
                    continue
                for leaf in ast.walk(dict_value):
                    if isinstance(leaf, ast.Constant) and isinstance(leaf.value, str):
                        values.add(leaf.value)
        return values
    return set()


def test_inventory_item_state_labels_match_what_the_endpoint_emits() -> None:
    """재고 품목 상태는 `StrEnum` 이 아니라 응답 조립부에서 인라인으로 만들어진다."""
    backend = _inline_dict_key_values(
        _ROOT / "src" / "infrastructure" / "api" / "internal_operations.py",
        "inventory_status_from_cursor",
        "status",
    )
    assert backend == {"blocked", "proposal_ready"}, (
        f"`inventory_status()` 가 내는 상태가 {sorted(backend)} 로 바뀌었다. "
        f"`INVENTORY_STATE_LABEL` 을 함께 갱신하라."
    )

    web = _label_map(_FEATURE_VIEWS, "INVENTORY_STATE_LABEL")
    assert len(web) == 2, f"`INVENTORY_STATE_LABEL` 이 2개가 아니라 {len(web)}개다: {sorted(web)}"
    assert set(web) == backend, (
        f"재고 품목 상태 어휘가 어긋났다 — 웹 {sorted(web)} vs 백엔드 {sorted(backend)}"
    )


def test_interaction_labels_match_the_task_mode_contract() -> None:
    labels = _label_map(_ROOT / "web/lib/manager-interaction.ts", "INTERACTION_LABEL")
    modes = _literal_alias(_ROOT / "src/domain/entities/manager_interaction.py", "InteractionMode")
    assert len(modes) == 2
    assert set(labels) == modes
    assert all(re.search(r"[가-힣]", label) for label in labels.values())


def _finance_literal(name: str) -> set[str]:
    """`finance.py` 의 `field: Literal["a","b"]` 멤버를 AST 로 읽는다."""
    tree = ast.parse(_FINANCE.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not isinstance(node, ast.AnnAssign) or not isinstance(node.target, ast.Name):
            continue
        if node.target.id != name:
            continue
        annotation = node.annotation
        if not isinstance(annotation, ast.Subscript):
            continue
        base = annotation.value
        if not (isinstance(base, ast.Name) and base.id == "Literal"):
            continue
        members = annotation.slice
        elements = members.elts if isinstance(members, ast.Tuple) else [members]
        return {
            element.value
            for element in elements
            if isinstance(element, ast.Constant) and isinstance(element.value, str)
        }
    return set()


def test_margin_line_zone_labels_match_the_contract() -> None:
    """🔴 **어느 메뉴가 적자인가** — 점주가 마진 화면을 여는 이유다 (PLAN_54 C2 Phase 1).

    백엔드는 줄마다 `zone` 판정을 내는데 화면이 읽지 않아, 적자 메뉴를 찾으려면 금액을
    하나씩 눈으로 훑어야 했다.
    """
    backend = _finance_literal("zone")
    assert backend == {"loss", "thin", "healthy"}, f"zone 계약이 {sorted(backend)} 로 바뀌었다"

    web = _label_map(_FEATURE_VOCAB, "MARGIN_ZONE_LABEL")
    assert set(web) == backend, f"웹 {sorted(web)} vs 백엔드 {sorted(backend)}"


def test_totals_scope_labels_match_the_contract() -> None:
    """🔒 합계가 **일부만** 덮는데 말하지 않으면 점주는 부분 합계를 전체 매출로 읽는다."""
    backend = _finance_literal("totals_scope")
    assert backend == {"all_priced_sales", "included_lines_only", "unavailable"}, (
        f"totals_scope 계약이 {sorted(backend)} 로 바뀌었다"
    )

    web = _label_map(_FEATURE_VOCAB, "TOTALS_SCOPE_LABEL")
    assert set(web) == backend, f"웹 {sorted(web)} vs 백엔드 {sorted(backend)}"


def _warning_expressions(arg: ast.expr) -> list[ast.expr]:
    """`warnings.append(x)` 의 `x`, `warnings.extend(<gen>)` 의 원소 표현식."""
    if isinstance(arg, ast.GeneratorExp | ast.ListComp | ast.SetComp):
        return [arg.elt]
    if isinstance(arg, ast.List | ast.Tuple):
        return list(arg.elts)
    return [arg]


def test_accuracy_warning_vocabulary_covers_what_the_backend_emits() -> None:
    """정확도 경고는 `Literal` 이 아니라 `warnings.append(...)` 로 만들어진다.

    ⚠️ 한 형태는 메뉴 id 가 붙는다(`…:{menu_id}`). 통째로 대조하면 영원히 안 맞으므로
       접두사 표와 완전일치 표를 **각각** 대조한다.
    """
    tree = ast.parse(_FINANCE.read_text(encoding="utf-8"))
    emitted: set[str] = set()
    templated: set[str] = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
            continue
        # ⚠️ **`append` 만 읽으면 놓친다.** 첫 판이 그랬다 —
        #    `warnings.extend(f"stale_{kind}_input" for kind in …)` 로 만들어지는 두 값이
        #    센서 밖에 있었고, 하필 그 둘이 *"이 숫자 언제 것이냐"* 에 답하는 값이다.
        #    이 레포의 *"grep 모양의 결론"* 과 같은 모양이라 여기 적어 둔다.
        if node.func.attr not in {"append", "extend"} or not isinstance(node.func.value, ast.Name):
            continue
        if node.func.value.id != "warnings" or not node.args:
            continue
        # 🔒 `ast.walk` 로 상수를 전부 긁으면 **f-string 의 조각**(`stale_`·`_input`)까지
        #    완전일치 어휘로 들어온다(첫 판이 그랬다). 인자의 **모양**을 보고 가른다.
        for expression in _warning_expressions(node.args[0]):
            if isinstance(expression, ast.Constant) and isinstance(expression.value, str):
                emitted.add(expression.value)
            elif isinstance(expression, ast.JoinedStr):
                head = expression.values[0]
                if isinstance(head, ast.Constant) and isinstance(head.value, str):
                    templated.add(head.value)

    # `f"stale_{kind}_input"` → kind 는 `_source_evidence(kind=…)` 의 인자다. 그 값을
    # 여기서 지어내지 않고 소스에서 읽어 확장한다.
    kinds = set(re.findall(r'kind="([a-z_]+)"', _FINANCE.read_text(encoding="utf-8")))
    assert kinds == {"sales", "menu_costs"}, f"증거 종류가 {sorted(kinds)} 로 바뀌었다"
    # ⚠️ `f"stale_{kind}_input"` 은 **접두사가 완성형이 아니다** — `stale_` 로는 라벨을
    #    붙일 수 없다. 확장해서 완전일치로 대조한다. kind 값은 소스에서 읽는다.
    emitted |= {f"stale_{kind}_input" for kind in kinds}
    templated.discard("stale_")

    assert emitted, "완전일치 경고를 하나도 못 읽었다 — 센서가 공허하다"
    assert templated, "조립형 경고를 하나도 못 읽었다 — 센서가 공허하다"

    web_exact = set(_label_map(_FEATURE_VOCAB, "MARGIN_WARNING_LABEL"))
    assert emitted == web_exact, (
        f"완전일치 어휘 어긋남 — 웹 {sorted(web_exact)} vs 백엔드 {sorted(emitted)}"
    )

    vocab = _strip_ts_comments(_FEATURE_VOCAB.read_text(encoding="utf-8"))
    for prefix in templated:
        assert f"prefix: '{prefix}'" in vocab, (
            f"조립형 경고 `{prefix}` 에 접두사 라벨이 없다 — 그 경고가 오면 메뉴 id 가 "
            f"붙은 영문 문자열이 화면에 그대로 뜬다."
        )


def test_completion_status_gap_is_registered_not_forgotten() -> None:
    """🔒 **공백을 센서로 등재한다.** `completion_status` 는 계약이 `str` 이라 대조할 정본이
    없다 — 그래서 위 표에 넣지 못했다. 문서에 적으면 잊히므로 여기 단언으로 남긴다.

    누군가 `Literal[...]` 로 좁히는 날 이 검사가 빨개지고, 그때 `COMPLETION_LABEL` 을
    위 `_PAIRS` 로 옮기는 것이 그 작업의 일부가 된다.
    """
    tree = ast.parse(_MANAGER_CONTRACTS.read_text(encoding="utf-8"))
    annotations = [
        node.annotation
        for node in ast.walk(tree)
        if isinstance(node, ast.AnnAssign)
        and isinstance(node.target, ast.Name)
        and node.target.id == "completion_status"
    ]
    assert len(annotations) == 1, "completion_status 선언이 하나가 아니다 — 표면이 갈렸다"
    assert isinstance(annotations[0], ast.Name) and annotations[0].id == "str", (
        "completion_status 가 더 이상 맨 `str` 이 아니다. 정본이 생겼으니 "
        "`COMPLETION_LABEL` 을 `_PAIRS` 에 등재하고 이 검사를 지워라."
    )


# ─────────────────────────────────────────────────────────────────────────────
# 매장·정산 — 어휘·신원 (PLAN_54 C4 Phase 1)
# ─────────────────────────────────────────────────────────────────────────────
_BILLING_STATES = ("PAYMENT_PENDING", "PAYMENT_ACTIVE", "PAYMENT_DECLINED", "PAST_DUE", "CANCELLED")

# 🔒 제품 코드만 센다. 생성 타입(`generated.ts`)은 계약을 **적어 둔 것**이지 화면이 그
#    값을 다룬다는 뜻이 아니고, `*-e2e.ts` 픽스처는 백엔드가 하지 않는 말을 대신 할 수 있다
#    (C3 Phase 6 에서 실제로 그랬다 — 목이 진짜 문장을 넣어 결함을 가렸다).
_WEB_PRODUCT_DIRS = ("lib", "components", "app")
_WEB_EXCLUDED = ("generated.ts", "-e2e.ts", ".test.ts", ".test.tsx")


def _web_product_sources() -> list[Path]:
    web = _ROOT / "web"
    found: list[Path] = []
    for directory in _WEB_PRODUCT_DIRS:
        for path in (web / directory).rglob("*"):
            if path.suffix not in {".ts", ".tsx"} or not path.is_file():
                continue
            if any(token in path.name for token in _WEB_EXCLUDED):
                continue
            found.append(path)
    return found


# 🔒 **승격됨** (C4 Phase 1 → Phase 4). 여기 있던 것은 *"웹이 다섯 중 하나만 안다"* 는
#    공백 등재였다. 그 단언은 설계대로 Phase 4 에서 빨개졌고 — 라벨 표가 생겼으니 —
#    아래 `_PAIRS` 의 정식 쌍으로 옮겼다. 공백 등재보다 강하다: 다섯이 **전부 한국어
#    라벨을 갖는지**와 **계약에 없는 키를 지어내지 않았는지**를 함께 본다.


def _sql_role_vocabulary() -> set[str]:
    """`role text NOT NULL CHECK (role IN (…))` — 신원 어휘의 **정본은 스키마**다."""

    source = _MEMBERSHIP_SQL.read_text(encoding="utf-8")
    match = re.search(r"role text NOT NULL CHECK \(role IN \(([^)]*)\)\)", source)
    assert match is not None, (
        "`tenant_memberships.role` CHECK 를 찾지 못했다 — 신원 어휘의 정본이 옮겨졌다면 "
        "이 센서가 무엇을 대조하는지 다시 정해야 한다."
    )
    return set(re.findall(r"'([a-z_]+)'", match.group(1)))


#: 🔴 `ROLE_LABEL` 은 **멤버십 역할만** 담는 표가 아니다 (PLAN_59 Phase 8 · 리뷰 F-04).
#:
#:    역할 이름표가 다섯 벌로 흩어져 있었고 — 한 화면 안에서 같은 사람이 `매니저`
#:    이자 `매장 관리자` 였다 — 그것을 한 표로 모으면서 **다른 계약에서 오는 키**도
#:    같은 표가 이름을 대게 됐다. 그 키들을 화면 가까이에 따로 두면 그것이 곧 여섯
#:    번째 정본이 된다.
#:
#: 🔒 그래서 *죽은 분기가 아니라 다른 출처* 라는 것을 **등재**한다. 여집합으로 세므로
#:    새 키가 들어와도, 등재만 남고 키가 사라져도 빨개진다([[register-gaps-as-sensors]]).
_NON_MEMBERSHIP_ROLE_KEYS = {
    "store_mgr": "커널 RBAC 철자 — 승인 요청의 `required_role`",
    "proposal_reviewer": "제안 검토 전용 역할 — 멤버십이 아니다",
    "agent": "행위자 종류 — 사람이 아니다",
}


def test_non_membership_role_keys_say_where_they_come_from() -> None:
    """등재에 사유가 없으면 목록이 곧 면제 목록이 된다."""

    for key, why in _NON_MEMBERSHIP_ROLE_KEYS.items():
        assert len(why) > 5, f"{key} 의 출처가 비어 있다"


def test_every_membership_role_the_schema_accepts_has_a_korean_label() -> None:
    """🔴 역할은 셸 좌측 하단에 **항상** 보인다 — 번역이 빠지면 영문 코드가 상시 노출된다.

    ⚠️ 이 표의 라벨 **문구**는 제품 결정에 따라 바뀔 수 있다(예: `owner` 를 '본사 관리자'
       로 읽는다). 따라서 여기서는 문구가 아니라 **키 집합**만 본다. 프로즈를 지키는 센서는
       만들지 않는다.
    """

    roles = _sql_role_vocabulary()
    assert len(roles) == 5, f"스키마가 받는 역할이 {sorted(roles)} 로 바뀌었다"

    labels = set(_label_map(_ROLE_LABEL_TS, "ROLE_LABEL"))
    assert labels, "웹 역할 라벨 추출이 죽었다"
    missing = roles - labels
    assert not missing, (
        f"스키마가 받는 역할 {sorted(missing)} 에 라벨이 없다 — 그 역할로 로그인하면 "
        f"셸이 영문 코드를 그대로 보여 준다."
    )
    invented = labels - roles
    assert invented == set(_NON_MEMBERSHIP_ROLE_KEYS), (
        f"`ROLE_LABEL` 의 비-멤버십 키가 등재와 어긋난다: 실제 {sorted(invented)} · "
        f"등재 {sorted(_NON_MEMBERSHIP_ROLE_KEYS)}. 새 키면 **어느 계약에서 오는지** 를 "
        "등재하고, 사라진 키면 등재를 지워라."
    )


def test_tenant_wide_roles_are_a_subset_of_what_the_schema_accepts() -> None:
    """🔒 신원의 두 축이 어긋나면 **아무 매장도 못 보는 계정**이 생긴다.

    `owner` 가 여기 들어온 것이 2026-08-17 이다 — 그 전에는 가입한 점주가 자기 매장을
    보지 못했다(가입이 만드는 멤버십은 `store_id IS NULL` 인데 그때 tenant-wide 는
    `hq_admin` 뿐이었다). 오타 하나로 같은 상태가 다시 만들어질 수 있다.
    """

    tree = ast.parse(_AUTHZ.read_text(encoding="utf-8"))
    tenant_wide: set[str] = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assign):
            continue
        if not any(
            isinstance(target, ast.Name) and target.id == "TENANT_WIDE_ROLES_DEFAULT"
            for target in node.targets
        ):
            continue
        for literal in ast.walk(node.value):
            if isinstance(literal, ast.Constant) and isinstance(literal.value, str):
                tenant_wide.add(literal.value)

    assert tenant_wide == {"owner", "hq_admin"}, (
        f"테넌트 전역 역할이 {sorted(tenant_wide)} 로 바뀌었다 — 넓히면 매장 경계가 "
        f"그만큼 열리고, 좁히면 그 역할이 자기 매장을 못 본다."
    )
    assert tenant_wide <= _sql_role_vocabulary(), (
        "스키마가 받지 않는 역할이 테넌트 전역으로 선언됐다 — 그 값은 멤버십 행에 "
        "존재할 수 없으므로 영원히 죽은 분기다."
    )


def test_the_schedule_ruleset_version_has_one_source() -> None:
    """초안이 **어떤 규칙으로 평가됐는지** 기록하는 값이 한 곳에서만 온다 (C6 Phase 4).

    🔴 `CreateScheduleDraftBody.ruleset_version` 은 **호출자가 지어내는** 문자열이고
       서버는 그것을 그대로 저장한다(검증하지 않는다). 규칙을 실제로 적용하는 것은
       `labor_constraints` 인데 "무슨 규칙으로 봤는가" 를 클라이언트가 적으니, 기록이
       사실과 어긋날 수 있고 어긋나도 아무도 모른다.

    🔒 서버가 검증하지 않으므로 **이 센서가 대신 지킨다** — 제품 경로가 도메인 상수
       하나만 보내는지. 값 자체는 `labor_constraints` 를 import 해서 읽는다(재구성 금지).
    """

    from src.domain.services.labor_constraints import RULESET_VERSION

    source = _SCHEDULE_AUTHORING_TS.read_text(encoding="utf-8")
    mirrored = re.findall(r"export const SCHEDULE_RULESET_VERSION = '([^']+)'", source)
    assert mirrored == [RULESET_VERSION], (
        f"웹의 미러가 {mirrored} 인데 도메인 정본은 {RULESET_VERSION!r} 이다 — "
        f"둘이 갈리면 기록에 남는 규칙집합 이름이 실제로 적용된 규칙과 달라진다."
    )

    # 🔒 **웹 어디에서도 리터럴로 적지 않는다.** 미러가 있어도 다른 곳에서 문자열을
    #    직접 쓰면 그 경로만 조용히 갈린다 — 이 레포가 상한 숫자에서 이미 겪은 모양이다.
    literal_writers: list[str] = []
    for path in sorted(_WEB_LIB.rglob("*.ts")):
        if path.name.endswith(".test.ts"):
            continue
        for match in re.finditer(r"ruleset_version:\s*([^,\n]+)", path.read_text(encoding="utf-8")):
            if match.group(1).strip().startswith(("'", '"', "`")):
                literal_writers.append(f"{path.relative_to(_ROOT).as_posix()}: {match.group(1)}")
    assert literal_writers == [], "규칙집합 버전을 문자열 리터럴로 적는 곳이 있다: " + "; ".join(
        literal_writers
    )


# ─────────────────────────────────────────────────────────────────────────────
# 물건 — 재고 경고·계산 근거 (PLAN_54 C8 Phase 1)
# ─────────────────────────────────────────────────────────────────────────────
def _kwarg_dict_keys(path: Path, function: str, kwarg: str) -> set[str]:
    """`f(… <kwarg>={"a": …} …)` 의 **키**를 AST 로 읽는다.

    ⚠️ 여기서 기대 키를 손으로 적으면 검사가 아니라 정의가 된다. 계산식이 입력을
       하나 더 싣기 시작하면 그 순간 이 집합이 커지고, 라벨이 없으면 아래가 빨개진다.
    """

    def literal_keys(value: ast.expr) -> set[str]:
        if isinstance(value, ast.IfExp):
            return literal_keys(value.body) | literal_keys(value.orelse)
        if not isinstance(value, ast.Dict):
            return set()
        result = {
            k.value for k in value.keys if isinstance(k, ast.Constant) and isinstance(k.value, str)
        }
        for key, unpacked in zip(value.keys, value.values, strict=True):
            if key is None:
                result |= literal_keys(unpacked)
        return result

    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not isinstance(node, ast.FunctionDef) or node.name != function:
            continue
        keys: set[str] = set()
        for inner in ast.walk(node):
            if not isinstance(inner, ast.keyword) or inner.arg != kwarg:
                continue
            if not isinstance(inner.value, ast.Dict):
                continue
            keys |= literal_keys(inner.value)
        return keys
    return set()


def _rounding_reason_parts(path: Path, function: str) -> tuple[set[str], set[str]]:
    """`rounding_reason` 에 실리는 **조각 키**와 **통짜 코드**를 갈라 읽는다.

    🔴 이 값만 enum 이 아니라 `키=값;키=값` 문자열이다. 통째로 대조하면 값(`pack_size=10`)
       때문에 영원히 안 맞고, 반대로 라벨을 포기하면 *"왜 40개인가"* 에 답하는 유일한
       필드가 영문으로 샌다. 그래서 f-string 의 **리터럴 조각**에서 키만 뽑는다.
    """
    tree = ast.parse(path.read_text(encoding="utf-8"))
    factors: set[str] = set()
    whole: set[str] = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.FunctionDef) or node.name != function:
            continue
        for inner in ast.walk(node):
            target: ast.expr | None = None
            if isinstance(inner, ast.keyword) and inner.arg == "rounding_reason":
                target = inner.value
            elif isinstance(inner, ast.Assign) and any(
                isinstance(item, ast.Name) and item.id == "rounding_reason"
                for item in inner.targets
            ):
                target = inner.value
            if isinstance(target, ast.JoinedStr):
                for chunk in target.values:
                    if isinstance(chunk, ast.Constant) and isinstance(chunk.value, str):
                        factors |= set(re.findall(r"([a-z_]+)=", chunk.value))
            elif isinstance(target, ast.Constant) and isinstance(target.value, str):
                whole.add(target.value)
    return factors, whole


def _inventory_warning_literals() -> set[str]:
    """Read current warning assignments/appends and the stock-state contract."""
    tree = ast.parse(_INTERNAL_OPS_PY.read_text(encoding="utf-8"))
    reader = next(
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef) and node.name == "inventory_status_from_cursor"
    )

    def strings(value: ast.AST) -> set[str]:
        if isinstance(value, ast.Constant) and isinstance(value.value, str):
            return {value.value}
        return _literals_outside_subscripts(value)

    def warning_target(target: ast.AST) -> bool:
        return (
            isinstance(target, ast.Subscript)
            and isinstance(target.slice, ast.Constant)
            and target.slice.value == "warnings"
        )

    values = _literal_alias(_ROOT / "src/domain/entities/inventory_ledger.py", "StockState")
    for node in ast.walk(reader):
        if isinstance(node, ast.Dict):
            for key, value in zip(node.keys, node.values, strict=True):
                if isinstance(key, ast.Constant) and key.value == "warnings":
                    values |= strings(value)
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if warning_target(target) or (
                    isinstance(target, ast.Name) and target.id in {"state", "calculation_warning"}
                ):
                    values |= strings(node.value)
                elif (
                    isinstance(target, ast.Tuple)
                    and target.elts
                    and isinstance(target.elts[0], ast.Name)
                    and target.elts[0].id == "state"
                    and isinstance(node.value, ast.Tuple)
                ):
                    values |= strings(node.value.elts[0])
        elif (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "append"
            and warning_target(node.func.value)
        ):
            for argument in node.args:
                values |= strings(argument)
    return values - {"complete"}


def test_inventory_warning_vocabulary_covers_what_the_endpoint_emits() -> None:
    """🔴 `blocked` 한 칸이 서로 다른 **세 사정**을 덮고 있었다 (C8 Phase 1).

    상태 라벨은 *"판단 불가 — 발주 정책 없음"* 이었는데, 정책이 **있는데도** `blocked`
    이 되는 길이 둘 더 있다(단위 환산 불가 · 기록 노후). 그 둘에게 *"정책이 없다"* 고
    말하면 점주는 이미 있는 정책을 다시 만들러 간다 — 틀린 안내가 빈 화면보다 나쁘다.
    진짜 사정은 `warnings` 가 처음부터 싣고 있었고 **읽는 곳이 0장**이었다.
    """
    backend = _inventory_warning_literals()
    assert backend == {
        "policy_missing",
        "unit_conversion_unavailable",
        "inventory_stale",
        "supplier_confirmation_pending",
        "supply_unit_conversion_unavailable",
        "supplier_delivery_discrepancy",
        "supplier_delivery_timing_unverified",
        "forecast_horizon_unavailable",
        "inclusion_unknown",
        "negative_balance",
        "over_reserved",
        "future_snapshot",
        "movement_window_exceeded",
        "reservation_unit_unknown",
    }, (
        f"`inventory_status()` 가 내는 경고가 {sorted(backend)} 로 바뀌었다. "
        f"`INVENTORY_WARNING_LABEL` 을 함께 갱신하라."
    )

    web = _label_map(_FEATURE_VOCAB, "INVENTORY_WARNING_LABEL")
    assert len(web) == 14, (
        f"`INVENTORY_WARNING_LABEL` 이 14개가 아니라 {len(web)}개다: {sorted(web)}"
    )
    assert set(web) == backend, (
        f"재고 경고 어휘가 어긋났다 — 웹 {sorted(web)} vs 백엔드 {sorted(backend)}"
    )

    # 🔒 상태 한 칸이 **사정까지** 말하면 나머지 둘에게 거짓말이 된다.
    state = _label_map(_FEATURE_VIEWS, "INVENTORY_STATE_LABEL")
    assert state, "`INVENTORY_STATE_LABEL` 을 못 읽었다 — 공허한 통과다."
    assert "정책" not in state.get("blocked", ""), (
        f"`blocked` 라벨이 {state.get('blocked')!r} 로 한 가지 사정을 지목한다. "
        f"정책이 있어도 `blocked` 이 되는 길이 둘 더 있으므로 사정은 `warnings` 가 말한다."
    )


def test_order_formula_inputs_have_korean_labels() -> None:
    """기본 근거와 조건부 기간 배분 근거가 모두 한글로 표시됩니다."""
    backend = _kwarg_dict_keys(_PHASE2_OPS_PY, "recommend_order_with_policy", "formula_inputs")
    assert backend == {
        "target_period_demand",
        "safety_stock",
        "usable_on_hand",
        "confirmed_inbound",
        "supplier_confirmed_inbound",
        "potential_inbound",
        "recorded_order_balance_quantity",
        "uncovered_without_potential_inbound",
        "other_period_inbound_quantity",
        "period_confirmed_inbound_quantity",
        "period_potential_inbound_quantity",
        "period_occupied_inbound_quantity",
    }, f"계산 입력이 {sorted(backend)} 로 바뀌었다 — `FORMULA_INPUT_LABEL` 을 함께 갱신하라."

    web = _label_map(_FEATURE_VOCAB, "FORMULA_INPUT_LABEL")
    assert len(web) == 12, f"`FORMULA_INPUT_LABEL` 이 12개가 아니라 {len(web)}개다: {sorted(web)}"
    assert set(web) == backend, (
        f"계산 근거 어휘가 어긋났다 — 웹 {sorted(web)} vs 백엔드 {sorted(backend)}"
    )


def test_formula_label_scan_reads_conditional_unpacking_without_nested_value_keys(tmp_path):
    source = tmp_path / "formula.py"
    source.write_text(
        'def calculate():\n return result(formula_inputs={"base": {"private": 1}, '
        '**({"period": 2} if enabled else {})})\n',
        encoding="utf8",
    )
    assert _kwarg_dict_keys(source, "calculate", "formula_inputs") == {"base", "period"}


def test_rounding_reason_is_readable_in_both_shapes() -> None:
    """*"왜 40개인가"* 에 답하는 유일한 필드가 두 모양으로 온다 (C8 Phase 1)."""
    factors, whole = _rounding_reason_parts(_PHASE2_OPS_PY, "recommend_order_with_policy")
    assert factors == {"pack_size", "min_order_qty"}, (
        f"반올림 근거의 조각이 {sorted(factors)} 로 바뀌었다 — `ROUNDING_FACTOR_LABEL` 갱신."
    )
    assert whole == set(), "정책 경로는 조각만 보낸다 — 통짜 코드가 생겼으면 라벨이 필요하다."

    legacy_factors, legacy_whole = _rounding_reason_parts(
        _INTERNAL_OPS_PY, "create_order_recommendation"
    )
    assert legacy_whole == {"legacy_unpacked_recommendation"}, (
        f"옛 경로의 통짜 근거가 {sorted(legacy_whole)} 로 바뀌었다."
    )
    assert legacy_factors == set(), "옛 경로가 조각을 보내기 시작했다 — 대조를 넓혀라."

    web_factors = _label_map(_FEATURE_VOCAB, "ROUNDING_FACTOR_LABEL")
    web_whole = _label_map(_FEATURE_VOCAB, "ROUNDING_REASON_WHOLE")
    assert set(web_factors) == factors, (
        f"조각 어휘가 어긋났다 — 웹 {sorted(web_factors)} vs 백엔드 {sorted(factors)}"
    )
    assert set(web_whole) == legacy_whole, (
        f"통짜 어휘가 어긋났다 — 웹 {sorted(web_whole)} vs 백엔드 {sorted(legacy_whole)}"
    )


def test_inventory_reason_vocabulary_is_actually_rendered() -> None:
    """🔒 어휘가 **읽히는지** 고정한다 (C8 Phase 1 에 등재한 공백 → Phase 2 에서 뒤집음).

    Phase 1 은 라벨 세 벌을 만들고 `readers == []` 를 단언했다 — *"쓰는 곳은 있는데 읽는
    곳이 0"* 이라는 이 레포의 단골 결함을 문서가 아니라 스위트에 적어 두려는 것이었다.
    Phase 2 가 렌더를 배선했으므로 이제 반대를 고정한다. 라벨만 있고 아무도 안 부르는
    상태로 되돌아가면 **화면은 멀쩡히 렌더되면서** 사정이 다시 사라진다.
    """
    readers: dict[str, list[str]] = {}
    for root in (_WEB_LIB, _WEB_COMPONENTS):
        for path in sorted(root.rglob("*.ts")) + sorted(root.rglob("*.tsx")):
            if path.name.endswith((".test.ts", ".test.tsx")) or path.name == "feature-vocab.ts":
                continue
            source = _strip_ts_imports(_strip_ts_comments(path.read_text(encoding="utf-8")))
            for name in ("inventoryWarningLabel", "formulaInputLabel", "roundingReasonLabel"):
                if name in source:
                    readers.setdefault(name, []).append(path.relative_to(_ROOT).as_posix())

    missing = sorted(
        {"inventoryWarningLabel", "formulaInputLabel", "roundingReasonLabel"} - set(readers)
    )
    assert not missing, (
        f"재고 사정·계산 근거 라벨 {missing} 를 부르는 production 코드가 없다 — "
        f"라벨만 있고 읽는 곳이 없으면 화면은 정상으로 보이면서 근거가 사라진다."
    )

    # 🔒 **응답의 그 필드를 실제로 읽는가.** 라벨을 부르기만 하고 다른 값을 넘기면
    #    위 검사는 통과한다 — 그래서 파서가 무엇을 꺼내는지까지 못박는다.
    parser = _strip_ts_comments(_FEATURE_VIEWS.read_text(encoding="utf-8"))
    for read in ("row.warnings", "row.formula_inputs", "row.rounding_reason"):
        assert parser.count(read) >= 1, f"`parseInventoryView` 가 `{read}` 를 읽지 않는다."


def _sql_check_values(path: Path, column: str) -> set[str]:
    """`<column> text NOT NULL CHECK (<column> IN ('a','b'))` 의 값을 읽는다 (C8 Phase 5).

    🔒 어휘 정본이 파이썬이 아니라 **스키마**인 경우가 있다. 도착 사건 종류·내보내기
       형식·재고 출처가 그렇다 — 파이썬에는 그 목록이 없고 DB CHECK 제약이 정본이다.
       읽을 곳이 없다고 대조를 포기하면 그 표만 감시 밖에 남는다.
    """
    source = path.read_text(encoding="utf-8")
    pattern = (
        rf"\b{re.escape(column)}\s+text[^,]*?CHECK"
        rf"\s*\({re.escape(column)}\s+IN\s*\(([^)]*)\)"
    )
    match = re.search(pattern, source)
    return set(re.findall(r"'([^']+)'", match.group(1))) if match else set()


def _literals_outside_subscripts(node: ast.AST) -> set[str]:
    """문자열 상수 — **첨자 안쪽은 빼고** (C8 Phase 5).

    🔴 `_inline_dict_key_values` 로 `data_source_mode` 를 읽었더니
       `collections["versions"][-1]["data_source_mode"]` 의 **첨자 문자열 둘**이 어휘로
       섞여 들어왔다. 그대로 두면 라벨 표에 `versions` 같은 칸을 만들게 된다 —
       계약에 없는 값을 지어내는 정확히 그 실수다.
    """
    found: set[str] = set()
    for child in ast.iter_child_nodes(node):
        if isinstance(child, ast.Subscript):
            found |= _literals_outside_subscripts(child.value)
            continue
        if isinstance(child, ast.Constant) and isinstance(child.value, str):
            found.add(child.value)
        found |= _literals_outside_subscripts(child)
    return found


def _emitted_literals(path: Path, function: str, key: str) -> set[str]:
    """`{"<key>": …}` 에 **실제로 실리는** 문자열들."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not isinstance(node, ast.FunctionDef) or node.name != function:
            continue
        found: set[str] = set()
        for inner in ast.walk(node):
            if not isinstance(inner, ast.Dict):
                continue
            for dict_key, dict_value in zip(inner.keys, inner.values, strict=True):
                if isinstance(dict_key, ast.Constant) and dict_key.value == key:
                    if isinstance(dict_value, ast.Constant) and isinstance(dict_value.value, str):
                        found.add(dict_value.value)
                    found |= _literals_outside_subscripts(dict_value)
        return found
    return set()


def test_order_proposal_status_vocabulary_is_its_own() -> None:
    """🔴 **같은 이름의 두 어휘** — 재활용하면 세 값 다 영문으로 샌다 (C8 Phase 5).

    발주안 상세의 `execution_status`·`status_basis` 는 케이스 쪽 `ExecutionStatus`(18종)·
    `StatusBasis`(6종)와 **값이 하나도 겹치지 않는다.** 이름이 같아서 기존 표를 재활용하기
    쉬운데, 그러면 전부 fallback 으로 떨어지고 **화면은 정상으로 렌더된다.**
    """
    execution = _inline_dict_key_values(_INTERNAL_OPS_PY, "get_order_proposal", "execution_status")
    basis = _inline_dict_key_values(_INTERNAL_OPS_PY, "get_order_proposal", "status_basis")
    assert execution == {"manual_tracking", "proposal_ready", "legacy_unversioned"}, (
        f"발주안 진행 상태가 {sorted(execution)} 로 바뀌었다 — `PROPOSAL_EXECUTION_LABEL` 갱신."
    )
    assert basis == {"manual_attestation", "proposal_only", "legacy_unversioned"}, (
        f"발주안 상태 근거가 {sorted(basis)} 로 바뀌었다 — `PROPOSAL_BASIS_LABEL` 갱신."
    )

    web_execution = _label_map(_FEATURE_VOCAB, "PROPOSAL_EXECUTION_LABEL")
    web_basis = _label_map(_FEATURE_VOCAB, "PROPOSAL_BASIS_LABEL")
    assert set(web_execution) == execution, (
        f"진행 상태 어휘가 어긋났다 — 웹 {sorted(web_execution)} vs 백엔드 {sorted(execution)}"
    )
    assert set(web_basis) == basis, (
        f"상태 근거 어휘가 어긋났다 — 웹 {sorted(web_basis)} vs 백엔드 {sorted(basis)}"
    )

    # 🔒 **두 어휘가 겹치지 않는다는 사실 자체를 고정한다.** 겹치기 시작하면 "그냥 한
    #    표로 합치자" 가 맞는 말이 되고, 그때 이 테스트가 그 사실을 알려 준다.
    assert not (execution & _enum_values(_MANAGER_VO, "ExecutionStatus")), (
        "발주안 진행 상태가 `ExecutionStatus` 와 겹치기 시작했다 — 표를 합칠지 판단하라."
    )
    assert not (basis & _enum_values(_MANAGER_VO, "StatusBasis")), (
        "발주안 상태 근거가 `StatusBasis` 와 겹치기 시작했다 — 표를 합칠지 판단하라."
    )


def test_order_proposal_schema_vocabularies_have_labels() -> None:
    """어휘 정본이 **스키마 CHECK** 인 셋 (C8 Phase 5)."""

    arrival = _sql_check_values(_F07_MIGRATION, "event_type")
    export_format = _sql_check_values(_F07_MIGRATION, "format")
    # P71-F034: 0273이 제약을 넓혔다. 가장 나중 제약이 정본이다.
    widened = re.search(
        r"CHECK\s*\(format\s+IN\s*\(([^)]*)\)\)",
        _ECOUNT_EXPORT_MIGRATION.read_text(encoding="utf-8"),
    )
    assert widened is not None, "0273 마이그레이션에서 내보내기 형식 제약을 못 읽었다"
    export_format = set(re.findall(r"'([^']+)'", widened.group(1)))
    source_mode = _sql_check_values(_F07_MIGRATION, "data_source_mode")
    assert arrival == {"received", "partial", "discrepancy"}, (
        f"도착 사건 종류가 {sorted(arrival)} 로 바뀌었다 — `ARRIVAL_EVENT_LABEL` 갱신."
    )
    assert export_format == {"csv", "text", "ecount_csv"}, (
        f"내보내기 형식이 {sorted(export_format)} 로 바뀌었다 — `EXPORT_FORMAT_LABEL` 갱신."
    )
    assert source_mode == {"USER_INPUT", "CSV", "MIXED"}, (
        f"발주안 출처가 {sorted(source_mode)} 로 바뀌었다 — `ORDER_SOURCE_MODE_LABEL` 갱신."
    )

    assert set(_label_map(_FEATURE_VOCAB, "ARRIVAL_EVENT_LABEL")) == arrival
    assert set(_label_map(_FEATURE_VOCAB, "EXPORT_FORMAT_LABEL")) == export_format
    # 🔒 상세는 `MANUAL_ATTESTATION` 도 낸다(주문 기록이 있으면 그것으로 덮어쓴다).
    #    스키마에는 없는 값이라 **엔드포인트에서** 읽어 합친다.
    endpoint = _emitted_literals(_INTERNAL_OPS_PY, "get_order_proposal", "data_source_mode")
    assert endpoint == {"MANUAL_ATTESTATION"}, (
        f"상세가 내는 출처 리터럴이 {sorted(endpoint)} 로 바뀌었다."
    )
    web = _label_map(_FEATURE_VOCAB, "ORDER_SOURCE_MODE_LABEL")
    assert set(web) == source_mode | endpoint, (
        f"발주안 출처 어휘가 어긋났다 — 웹 {sorted(web)} vs 백엔드 {sorted(source_mode | endpoint)}"
    )


def test_forecast_source_labels_match_the_contract() -> None:
    """수요 예측을 **무엇으로 계산했는가** (C8 Phase 7).

    🔒 `user_input` 은 실패가 아니라 **대체 경로**다. 그것을 고장으로 읽히게 적으면
       점주가 손 입력을 멈추고, 그러면 예측이 아예 꺼진다(`disabled`).
    """
    source = _PHASE2_GROWTH.read_text(encoding="utf-8")
    match = re.search(r"ForecastSource = Literal\[([^\]]*)\]", source)
    assert match, "`ForecastSource` 를 못 찾았다 — 이름이 바뀌었으면 이 센서도 옮겨라."
    backend = set(re.findall(r'"([a-z_]+)"', match.group(1)))
    assert backend == {"pos", "user_input", "disabled"}, (
        f"예측 출처가 {sorted(backend)} 로 바뀌었다 — `FORECAST_SOURCE_LABEL` 갱신."
    )

    web = _label_map(_FEATURE_VOCAB, "FORECAST_SOURCE_LABEL")
    assert set(web) == backend, (
        f"예측 출처 어휘가 어긋났다 — 웹 {sorted(web)} vs 백엔드 {sorted(backend)}"
    )


def test_the_forecast_degradation_sentence_is_translated() -> None:
    """🔴 저하 사유가 **영문 한 문장**이다 — enum 이 아니라 접두사로 가른다 (C8 Phase 7)."""

    source = _PHASE2_GROWTH.read_text(encoding="utf-8")
    sentences = re.findall(r'"(POS quality[^"]*)"', source)
    assert sentences, "저하 사유 문장을 못 찾았다 — 문구가 바뀌었으면 접두사를 갱신하라."

    prefixes = re.findall(
        r"prefix: '([^']+)'",
        _record_body(
            _strip_ts_comments(_FEATURE_VOCAB.read_text(encoding="utf-8")),
            "FORECAST_REASON_PREFIX",
        )
        or _FEATURE_VOCAB.read_text(encoding="utf-8"),
    )
    covered = [
        sentence for sentence in sentences if any(sentence.startswith(item) for item in prefixes)
    ]
    assert len(covered) == len(sentences), (
        f"한글로 옮기지 못하는 저하 사유가 있다: {sorted(set(sentences) - set(covered))}"
    )


# ─────────────────────────────────────────────────────────────────────────────
# 지원사업 — 어휘가 **둘**이다 (PLAN_54 C9 Phase 2)
# ─────────────────────────────────────────────────────────────────────────────
def _appended_strings(path: Path, function: str, target: str) -> tuple[set[str], set[str]]:
    """`<target>.append(…)` · `.extend(…)` 에 실리는 **(완성된 값, f-string 접두사)**.

    지원사업의 준비 차단 사유는 enum 이 아니라 **함수가 붙여 만드는 목록**이다. 일부는
    통짜 문자열이고(`deadline_passed`), 일부는 접두사형이다(`f"missing_{field}"`).

    🔒 접두사를 **펼치지 않는다.** 펼치려면 어떤 접미사가 실제로 실리는지를 센서가
       판단해야 하는데, 그러면 검사가 아니라 정의가 된다(이 레포가 이미 겪은 실수).
       대신 ① 완성된 값은 라벨을 요구하고 ② 접두사는 *웹이 지어내지 않았는지*를 각
       접미사의 **정본 목록과 대조**한다.
    """
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not isinstance(node, ast.FunctionDef) or node.name != function:
            continue
        literals: set[str] = set()
        prefixes: set[str] = set()
        for inner in ast.walk(node):
            if (
                isinstance(inner, ast.Call)
                and isinstance(inner.func, ast.Attribute)
                and inner.func.attr in {"append", "extend"}
                and isinstance(inner.func.value, ast.Name)
                and inner.func.value.id == target
            ):
                for arg in inner.args:
                    _take_string(arg, literals, prefixes)
        return literals, prefixes
    return set(), set()


def _take_string(arg: ast.expr, literals: set[str], prefixes: set[str]) -> None:
    """인자 하나를 완성된 값 또는 접두사로 분류한다(`_appended_strings` 전용)."""
    if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
        literals.add(arg.value)
    elif isinstance(arg, ast.JoinedStr):
        head = arg.values[0] if arg.values else None
        if isinstance(head, ast.Constant) and isinstance(head.value, str):
            prefixes.add(head.value)
    elif isinstance(arg, ast.GeneratorExp | ast.ListComp):
        _take_string(arg.elt, literals, prefixes)


def _kwarg_expr(path: Path, function: str, kwarg: str) -> ast.expr | None:
    """`f(… <kwarg>=<식> …)` 의 **식 그대로**."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not isinstance(node, ast.FunctionDef) or node.name != function:
            continue
        for inner in ast.walk(node):
            if not isinstance(inner, ast.Call):
                continue
            for keyword in inner.keywords:
                if keyword.arg == kwarg:
                    return keyword.value
    return None


#: 준비 차단 사유를 만드는 **두 표면**. 둘 다 한 함수를 불러야 한다.
_GRANT_BLOCK_REASON_CALLERS = ("matches", "opportunity")


def _calls_named(path: Path, function: str, callee: str) -> int:
    """`function` 안에서 `callee(...)` 를 몇 번 부르는가."""

    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not isinstance(node, ast.FunctionDef) or node.name != function:
            continue
        return sum(
            1
            for inner in ast.walk(node)
            if isinstance(inner, ast.Call)
            and isinstance(inner.func, ast.Name)
            and inner.func.id == callee
        )
    raise AssertionError(f"`{function}()` 을 {path.name} 에서 찾지 못했다 — 이름이 바뀌었다.")


def test_grant_block_reasons_are_readable_from_one_producer() -> None:
    """🔴 **준비 차단 어휘가 화면에 통째로 없었다** (실측 2026-08-23).

    F06 목록은 `eligibility_status` 하나만 읽었다. 그래서 요건은 맞는데 공고 정보가
    오래됐거나(`source_stale_or_unversioned`) 해석 신뢰도가 낮아
    (`confidence_below_draft_threshold`) **서류 초안조차 만들 수 없는** 공고가 초록
    배지로 떴다. 점주는 그것을 *"지원할 수 있다"* 로 읽는다.

    🔴 **2026-08-27: 생산자가 둘이던 것이 이 검사의 전제였고, 그 둘이 실제로 갈렸다.**
       목록은 자격을 세고 상세는 세지 않아, 같은 공고를 두고 *"조건에 맞지 않음"* 과
       *"만들 수 있습니다"* 를 동시에 말했다. 그래서 사유 계산을
       `_preparation_block_reasons` 하나로 합쳤다 — 이 센서도 *"둘을 각각 훑는다"* 에서
       *"하나가 만들고 둘이 그것을 쓴다"* 로 **사실을 다시 적는다**.
       ⚠️ 이름만 갈아 끼우면 안 된다: 합친 뒤에도 누가 그 함수를 쓰는지 세지 않으면,
          다음에 한쪽이 자기 계산으로 돌아가는 것을 이 검사가 못 본다
          ([[refactor-blinds-the-sensor]]).
    """
    labels = _label_map(_FEATURE_VOCAB, "GRANT_BLOCK_REASON_LABEL")
    assert labels, "라벨 표를 못 읽었다 — 이름이 바뀌었으면 이 센서도 따라가야 한다."

    literals, prefixes = _appended_strings(_GRANTS_PY, "_preparation_block_reasons", "reasons")
    assert literals, "사유를 0건 읽었다 — 추출이 헛돌면 이 검사는 공허하다."

    # 🔒 **합쳤다는 것을 증명한다.** 두 표면이 이 함수를 부르지 않으면 위에서 읽은 목록은
    #    그 표면이 실제로 내는 값이 아니다 — 검사가 조용히 다른 것을 재게 된다.
    for surface in _GRANT_BLOCK_REASON_CALLERS:
        assert _calls_named(_GRANTS_PY, surface, "_preparation_block_reasons") == 1, (
            f"`{surface}()` 가 `_preparation_block_reasons` 를 정확히 한 번 부르지 않는다 — "
            "사유 계산이 다시 두 벌이 됐다면 목록과 상세가 반대로 말하기 시작한다."
        )

    missing = literals - set(labels)
    assert not missing, (
        f"준비 차단 사유에 한국어 라벨이 없다: {sorted(missing)}. "
        f"라벨 없이 두면 점주 화면에 영문 코드가 그대로 나간다."
    )

    # 접두사형 — 웹이 **지어내지 않았는지**를 각 접미사의 정본과 대조한다.
    suffix_source = {
        "eligibility_": _literal_alias(_GRANT_MATCH_PY, "EligibilityRuleStatus"),
        "missing_": _appended_strings(_GRANTS_PY, "_freshness", "missing")[0],
    }
    assert prefixes == set(suffix_source), (
        f"생산자가 붙이는 접두사가 {sorted(prefixes)} 로 바뀌었다 — 접미사 정본을 함께 정하라."
    )
    # 🔒 몫별 하한. 정본이 넓어지면(예: 판정에 값이 하나 늘면) 여기서 먼저 빨개진다.
    assert suffix_source["eligibility_"] == {"pass", "fail", "unknown"}
    assert suffix_source["missing_"] == {"extracted_at", "ttl_days"}

    for prefix, suffixes in suffix_source.items():
        keys = {key for key in labels if key.startswith(prefix)}
        assert keys, f"`{prefix}*` 사유에 라벨이 하나도 없다 — 접두사형이 통째로 샌다."
        invented = {key for key in keys if key.removeprefix(prefix) not in suffixes}
        assert not invented, (
            f"계약이 보내지 않는 값에 라벨을 달았다: {sorted(invented)}. "
            f"`{prefix}` 뒤에 올 수 있는 것은 {sorted(suffixes)} 뿐이다."
        )


def test_the_eligibility_label_does_not_make_the_claim_the_envelope_forbids() -> None:
    """🔴 화면이 **백엔드가 금지한 주장**을 하고 있었다 (실측 2026-08-23).

    같은 봉투가 `forbidden_claims` 에 `eligibility_confirmed` 를 실어 보내는데, 목록은
    `pass` 를 **'요건 충족'** 이라 적고 초록 완료 배지를 달았다. `pass` 가 그 주장을
    뒷받침하지 못하는 이유는 `test/unit/mon/test_grant_eligibility_honesty.py` 가 고정한다
    (조건 미기재 = pass, 판정 대상은 네 항목뿐).

    🔒 **양쪽을 읽어서** 묶는다 — 금지 목록이 사라지면 이 검사도 함께 다시 판단해야 한다.
    """
    forbidden = _kwarg_expr(_GRANTS_PY, "matches", "forbidden_claims")
    assert forbidden is not None, "`forbidden_claims` 를 못 찾았다 — 계약이 바뀌었다."
    claims = {
        node.value
        for node in ast.walk(forbidden)
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    }
    assert "eligibility_confirmed" in claims, (
        f"봉투가 더 이상 적격 확정을 금지하지 않는다({sorted(claims)}) — 화면 문구를 다시 판단하라."
    )

    labels = _label_map(_FEATURE_VOCAB, "GRANT_ELIGIBILITY_LABEL")
    assert "충족" not in labels["pass"], (
        f"'{labels['pass']}' 는 적격이 확인됐다는 뜻으로 읽힌다 — 봉투가 금지한 주장이다."
    )


def test_the_second_name_for_the_same_verdict_is_still_derived() -> None:
    """🔒 **등재된 공백** — `likelihood_label` 은 화면이 읽지 않는다. 왜 괜찮은가.

    이 계약에는 같은 판정을 부르는 이름이 둘 있다: `eligibility_status`(pass/fail/unknown)
    와 `likelihood_label`(candidate/uncertain/not_matched). 뒤엣것은 앞엣것에서 **기계적으로
    파생**되므로 둘 다 그리면 같은 사실이 두 배지로 나온다. 그래서 화면은 앞엣것만 읽는다.

    🔴 그 판단은 *"지금은 파생이다"* 에 기대고 있다. 파생이 아니게 되는 순간(신뢰도나
       마감이 섞이면) 화면은 **말하지 않는 사실**을 갖게 되고, 그 침묵은 아무 신호도 내지
       않는다. 이 테스트가 그때 빨개지는 자리다.
    """
    expression = _kwarg_expr(_GRANTS_PY, "matches", "likelihood_label")
    assert expression is not None, "`likelihood_label` 을 못 찾았다 — 계약이 바뀌었다."
    read = {
        ast.unparse(node)
        for node in ast.walk(expression)
        if isinstance(node, ast.Attribute | ast.Name)
    }
    assert read <= {"assessment", "assessment.status"}, (
        f"`likelihood_label` 이 이제 {sorted(read)} 를 본다 — 더 이상 요건 판정의 다른 이름이 "
        f"아니다. F06 화면이 이 값을 **따로** 읽어야 한다."
    )
    values = _enum_values(_GRANTS_PY, "GrantMatchDTO.likelihood_label")
    assert values == {"candidate", "uncertain", "not_matched"}, values


def test_dossier_job_status_labels_match_the_schema() -> None:
    """자료 수집 작업의 상태 — 정본이 **스키마**다(`0033_deep_agent_jobs.sql`).

    🔴 이 값은 사람이 고친 것이 아니라 기계가 남긴 것이다. 라벨이 없으면 점주 화면에
       `budget_exhausted` 같은 글자가 그대로 뜬다 — 그리고 그런 상태는 드물어서 오래
       안 들킨다.
    🔒 `failed`·`timed_out`·`budget_exhausted` 를 한 단어로 뭉치지 않는지도 본다.
       점주가 다시 시도하면 되는지, 기다려야 하는지, 우리에게 말해야 하는지가 갈린다.
    """
    schema = _sql_check_values(_DEEP_AGENT_JOBS_SQL, "status")
    assert schema == {
        "queued",
        "running",
        "completed",
        "failed",
        "cancelled",
        "timed_out",
        "budget_exhausted",
    }, f"작업 상태 어휘가 {sorted(schema)} 로 바뀌었다 — 라벨 표를 함께 갱신하라."

    labels = _label_map(_FEATURE_VOCAB, "DOSSIER_JOB_STATUS_LABEL")
    assert set(labels) == schema, (
        f"라벨 없음: {sorted(schema - set(labels))} · "
        f"계약에 없는 라벨: {sorted(set(labels) - schema)}"
    )
    hard = {labels[key] for key in ("failed", "timed_out", "budget_exhausted")}
    assert len(hard) == 3, f"세 가지 실패를 같은 말로 접었다: {sorted(hard)}"


def test_dossier_fact_input_labels_match_the_admitted_value_fields() -> None:
    fields = _imported_values("src.domain.services.grant_answer_facts:GRANT_FACT_FIELDS")
    labels = _label_map(_ROOT / "web/lib/dossier-actions.ts", "DOSSIER_FACT_INPUT_LABEL")
    assert len(fields) == 4
    assert set(labels) == fields
    assert all(re.search("[가-힣]", label) for label in labels.values())


def test_dossier_rejection_labels_match_the_recorded_reason_contract() -> None:
    reasons = _literal_alias(
        _ROOT / "src/domain/services/dossier_result_contract.py", "DossierRejectionReason"
    )
    labels = _label_map(_FEATURE_VOCAB, "DOSSIER_REJECTION_REASON_LABEL")
    assert len(reasons) == 6
    assert set(labels) == reasons
    assert all(re.search("[가-힣]", label) for label in labels.values())


def test_dossier_attachment_confirmation_labels_match_the_download_contract() -> None:
    values = _enum_values(_GRANTS_PY, "GrantDossierAttachmentDownloadBody.acknowledgements")
    labels = _label_map(_ROOT / "web/lib/dossier-attachments.ts", "ATTACHMENT_ACK_LABELS")
    assert len(values) == len(labels) == 4
    assert values == set(labels)


def test_dossier_action_labels_match_what_the_envelope_offers() -> None:
    """봉투의 `available_actions` — **백엔드가 계산해서** 보내는 목록.

    🔴 화면이 상태를 보고 스스로 버튼을 정하면, 판단이 갈리는 순간 100% 실패하는 버튼이
       생긴다(이 레포는 동의 철회에서 이미 겪었다). 그래서 화면은 이 목록을 그대로 옮기고,
       그러려면 **모든 값에 라벨이 있어야** 한다.
    """
    offered, prefixes = _appended_strings(_GRANTS_PY, "_dossier_envelope", "actions")
    assert offered, "`actions.append(...)` 를 0건 읽었다 — 추출이 헛돌면 이 검사는 공허하다."
    assert not prefixes, f"조치 이름이 조립형이 됐다({sorted(prefixes)}) — 대조 방법을 바꿔야 한다."

    labels = _label_map(_FEATURE_VOCAB, "DOSSIER_ACTION_LABEL")
    assert set(labels) == offered, (
        f"라벨 없음: {sorted(offered - set(labels))} · "
        f"백엔드가 주지 않는 조치에 라벨: {sorted(set(labels) - offered)}"
    )


# ─────────────────────────────────────────────────────────────────────────────
# 정산 — **해지에 도달할 수 있는가** (2026-08-27 리메디에이션)
# ─────────────────────────────────────────────────────────────────────────────
#
# 🔴 라이브 실측: `/settings/billing` 의 버튼이 **0개**였다. 백엔드 라우트도 BFF 허용목록도
#    확인 2단계 UI 도 전부 서 있었고, 없는 것은 **도달 조건 한 줄**이었다 — 해지 블록이
#    `view.canRegister`(= *"결제수단을 등록·교체할 일이 있는가"*)로 감싸여 있어서,
#    구독이 살아 있는 `PAYMENT_ACTIVE` 에서만 정확히 사라졌다.
#
# 🔒 **이 검사는 Python 에 있어야 한다.** 무엇을 해지할 수 있는지는 도메인 전이표가 정하고
#    화면은 TypeScript 다 — 한쪽 언어에 두면 경계를 못 넘는다
#    ([[sensor-cannot-reach-across-the-boundary]]). 행동(버튼이 실제로 뜨는가)은
#    `web/components/BillingPanel.test.tsx` 가 렌더해서 잰다. 여기서는 **집합의 일치**만 본다.


def _domain_cancellable_states() -> set[str]:
    """`CANCEL_SUBSCRIPTION` 을 받는 출발 상태 — 정본은 전이표 그 자체다.

    🔒 파일을 다시 파싱하지 않고 표를 **그대로 읽는다.** 여기서 목록을 손으로 적으면
       검사가 아니라 정의가 된다([[register-gaps-as-sensors]]).
    """
    from src.domain.entities.onboarding import TRANSITION_TABLES, BillingEvent, BillingState

    states = {
        key[0].value
        for table in TRANSITION_TABLES
        for key in table
        if key[1] is BillingEvent.CANCEL
    }
    # 🔒 열거 0건이면 아래 단언이 전부 공허하다 — 양성 대조를 먼저 세운다.
    assert states, "전이표에서 CANCEL 을 0건 읽었다 — 표가 옮겨졌다면 이 센서를 고쳐라."
    assert states <= {state.value for state in BillingState}, (
        f"CANCEL 출발 상태에 `BillingState` 밖의 값이 있다: {sorted(states)}"
    )
    return states


def _strip_ts_comments(source: str) -> str:
    """🔴 설명은 대상 안에 산다 — 주석의 옛 문구가 문자열 검사를 헛맞힌다."""

    return re.sub(r"//[^\n]*", "", re.sub(r"/\*.*?\*/", "", source, flags=re.S))


def _ts_cancellable_exclusions() -> set[str]:
    """웹의 `CANCELLABLE_STATES` 가 **무엇을 빼서** 만들어지는가."""

    source = _strip_ts_comments(_BILLING_STATE.read_text(encoding="utf-8"))
    match = re.search(r"CANCELLABLE_STATES[^=]*=\s*BILLING_STATES\.filter\((.*?)\);", source, re.S)
    assert match is not None, (
        "`CANCELLABLE_STATES` 를 `BILLING_STATES.filter(...)` 형태로 읽지 못했다. "
        "목록을 손으로 나열하도록 바뀌었다면 새 상태가 조용히 빠질 수 있다 — "
        "여집합 파생을 유지하거나, 이 센서가 무엇을 대조하는지 다시 정해라."
    )
    excluded = set(re.findall(r"!==\s*'([A-Z_]+)'", match.group(1)))
    assert excluded, (
        f"제외 상태를 0건 읽었다 — 추출이 헛돌면 이 검사는 공허하다: {match.group(1)!r}"
    )
    return excluded


def test_web_cancel_gate_matches_the_domain_transition_table() -> None:
    """화면이 여는 해지 = 도메인이 받는 해지."""

    from src.domain.entities.onboarding import BillingState

    cancellable = _domain_cancellable_states()
    expected_excluded = {state.value for state in BillingState} - cancellable
    # 🔒 전부 해지 가능해지면 웹의 여집합 파생이 무의미해진다 — 그때는 이 센서도 함께 고친다.
    assert expected_excluded, (
        "이제 모든 상태에서 해지할 수 있다면 `CANCELLABLE_STATES` 의 여집합 파생이 "
        "빈 필터가 된다 — 웹과 이 센서를 함께 갱신하라."
    )
    assert _ts_cancellable_exclusions() == expected_excluded, (
        f"웹이 해지에서 빼는 상태 {sorted(_ts_cancellable_exclusions())} 와 "
        f"도메인이 CANCEL 을 받지 않는 상태 {sorted(expected_excluded)} 가 다르다. "
        "둘이 갈리면 점주가 못 끊거나, 눌러도 409 인 버튼을 본다."
    )


def test_billing_panel_does_not_judge_billing_state_by_itself() -> None:
    """🔒 **화면은 상태 문자열로 판정하지 않는다.**

    🔴 원래 결함이 정확히 이 모양이었다 — 패널이 `state !== 'CANCELLED'` 를 직접 세고
       그것을 엉뚱한 필드와 묶었다. 판정이 두 곳이 되면 한쪽만 고쳐지는 날이 온다.
       어휘와 가능 여부는 `lib/billing-state.ts` 가 소유하고 패널은 그 값을 쓴다.
    """
    source = _strip_ts_comments(_BILLING_PANEL.read_text(encoding="utf-8"))
    from src.domain.entities.onboarding import BillingState

    leaked = sorted(state.value for state in BillingState if f"'{state.value}'" in source)
    assert not leaked, (
        f"`BillingPanel` 이 정산 상태를 직접 비교한다: {leaked}. "
        "판정은 `billingView(...)` 가 돌려주는 필드로만 하라."
    )
    assert "canCancel" in source, (
        "`BillingPanel` 이 `canCancel` 을 쓰지 않는다 — 해지 도달 조건이 다시 다른 "
        "필드에서 나오고 있다면 그것이 이 결함의 재발이다."
    )
