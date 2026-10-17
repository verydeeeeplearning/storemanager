"""선언된 표면에 **런타임 경로**가 있는가 - use case 와 포트 (2026-09-04, ARCH-1·ARCH-4).

## 🔴 무엇이 어긋나 있었나

두 자리에서 같은 모양이 나온다. 선언은 늘었는데 그것을 부르는 경로가 없다.

| 표면 | 실측 (2026-09-04) |
|---|---|
| `src/application/use_cases/` 모듈 45개 | **21개**를 `src/` 안의 어떤 파일도 import 하지 않는다 |
| `ports/` 의 Protocol 46개 | **5개**가 infrastructure 참조 0 |
| 그중 `IdGen`·`InquiryPort` | 소비자도 0 (2026-10-07 PLAN_70 Phase 2 에서 둘 다 지웠다) |

21개 전부 테스트에서는 이름이 나온다. 즉 구현도 있고 검증도 있는데 **제품 표면이 부르지
않는다.** 테스트만 보면 초록이라 이 공백은 어떤 게이트에서도 드러나지 않는다.

## 🔒 이 센서가 하는 일

**지금 값을 고정하고 4번째(use case)와 3번째(포트)를 막는다.** 다만 사전에 이름을 더하면
시험은 통과하므로, 늘어남은 diff 로만 드러난다.

⚠️ 등재된 항목의 소유 계획을 적지 않았다. `docs/plans/PLAN_00_index.md` §1.1 표에 capability
   열이 없어서 use case 이름에서 소유 PLAN 을 기계적으로 끌어낼 수 없고, 손으로 21개를
   추정해 적으면 그것은 근거가 아니라 지어낸 귀속이다. 대신 **측정된 사실**만 적는다.

🔴 **`test_donor_reachability.py` 의 `_DONOR_TREES` 를 넓히는 방식은 쓰지 않는다.** 그쪽
   판정 함수는 `".agents" in node.module` 로 하드코딩돼 있어서, 트리만 더하면 그 트리의
   모듈이 전부 **거짓 미도달**로 잡힌다(실측: use case 를 더하면 미도달이 29 → 75 로 뛴다).
   게다가 그 센서의 규칙은 *"도너 트리로 들어가는 문은 composition 하나"* 인데, 같은 규칙을
   use case 에 적용하면 라우터가 use case 를 부르는 것 자체가 위반이 된다 - 그것은 Clean
   Architecture 가 요구하는 정상 경로다. 질문이 다르므로 센서를 따로 둔다.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
_SRC = _ROOT / "src"
_TEST = _ROOT / "test"
_USE_CASE_PREFIX = "src.application.use_cases."
_PORTS_DIR = "src/domain/interfaces/ports"


# ---------------------------------------------------------------------------
# ARCH-1. 제품 표면이 부르지 않는 use case
# ---------------------------------------------------------------------------

_UNWIRED_USE_CASES: dict[str, str] = {
    # ── ① 제품 API 가 **같은 판정을 이미 다른 경로로** 한다 (1건) ────────────────────
    #    배선하면 도는 경로를 갈아 끼우는 것이고, 그것은 리팩터가 아니라 제품 판정이다.
    "confirm_schedule": "api/schedules.py 가 확정 전이를 소유한다",
    # ── ② 제품 표면이 **아직 없다** (0건; 2026-10-07 PLAN_70 Phase 2 후) ──────────
    #    이 사유로 등재했던 `distribute_declaration`, `draft_declaration_from_document`,
    #    `notify_payment_obligation` 은 PLAN_70 Phase 2 에서 지웠다. 배선하려면 라우트·인가·화면을
    #    새로 만들어야 하는 use case 는 지금 `src/` 에 없다.
    #
    #    🔴 이 센서는 **모듈 단위**로 소비를 센다. 모듈이 import 되면 그 안의 함수가 전부
    #       도달 가능한 것처럼 보이지만 실제로는 아닐 수 있다.
    # HQ01 manual authoring review now calls resolve_work_plan through
    # work_plan_authoring.py; real two-store preview/publication is verified.
    # ── ③ 게이트에 막혀 있다 (2건) ────────────────────────────────────────────────
    "channel_publishing": (
        "🔒 방치가 아니라 **공급자 승인 대기**다. Google 사업 프로필 API 접근 승인과 Meta 앱 "
        "심사 전에는 실제 공급자 어댑터를 만들지 않아 `channel_publishing_stub.py` 의 대역만 "
        "있다. 라우트나 작업 실행기를 붙이면 대역이 '게시됨'을 기록하는 길이 열려, 점주가 "
        "올라가지 않은 글을 올라갔다고 믿게 된다. 그래서 승인 뒤에 실제 어댑터와 함께 "
        "배선한다. 그때까지 대체 경로는 초안 작성과 점주의 직접 게시다"
    ),
    "run_labor_eligibility": (
        "🔒 방치가 아니라 **거버넌스**다. `lab01_rules.py` 의 `LAB01_REVIEW_PATHS` 에 들어 "
        "있어 노무사 Ed25519 서명 검토를 통과해야 열린다. 형제인 `run_payroll` 은 같은 "
        "목록에 있으면서 이미 배선돼 있으므로, 표면이 없는 것이 아니라 이 판정만 잠겨 있다"
    ),
    "tax_invoice": (
        "🔒 방치가 아니라 **공급자 계약 대기**다. 전자세금계산서 공급자(팝빌)의 계약·요금제·상품별 "
        "API가 확정되지 않았고(연동 백로그 CONN-KR-09) 실제 어댑터는 만들지 않는다. 호출자는 "
        "HTTP 라우트가 아니라 **점주 승인 뒤의 전달 작업**이어야 한다. 승인 필드를 요청 본문으로 "
        "받는 라우트를 열면 호출자가 승인을 위조할 수 있다. `tax_invoice.py` 는 승인 없이 "
        "보내지 않는 규칙과 같은 승인은 한 번만 보내는 규칙을 고정하고, "
        "대역 시험이 그것을 확인한다. "
        "대체 경로는 세무 담당자 전달 파일(F027)과 점주의 직접 발행이다"
    ),
    # ── ④ 소비자가 정해지지 않았다 (0건; 2026-10-08 PLAN_70 Phase 3 D-03 후) ──────
    #    도메인 로직은 있는데 그것을 **언제 누가 부르는가**가 제품에서 정해지지 않았다.
    #    주기 Job 인지 라우트인지 에이전트 도구인지가 갈래이고, 그 선택이 인가 경계를 바꾼다.
    #
    #    🔒 **2026-09-05 에 여기 있던 여덟을 하나씩 확인했다.** 이름이 아니라 **도메인 기호**
    #       (쓰는 이벤트·엔티티·도메인 서비스)로 지문을 뜬 뒤, 그 기호를 use case 밖에서
    #       소비하는 곳을 읽었다. 이름 유사도로는 안 걸린다 - `ingest_sales` 와
    #       `ingest_pos_webhook` 은 명사가 다르다.
    #
    #       ✅ `notify_deadline` 은 여기서 지웠다(2026-10-08 PLAN_70 Phase 3 D-03). 소비자는
    #          `runtime/grant_deadline_sweep.py` 의 점검기이고, `/tick` 이 하루 1회 부른다.
    #          (`api/grants.py` 는 `days_to_deadline` 을 **표시**하고, 이 use case 는 D-7/D-3
    #          앱 안 알림을 **만든다**. 둘은 다른 일이다.)
    #
    #       ✅ 남은 넷도 후보 라우터를 열어 확인했다(제자리):
    #          `flag_revised_standards` - 이 제자리 판정은 2026-10-08 PLAN_70 Phase 3 에서 철회했다.
    #                               persistence/document_revisions.py 가 부르므로 미배선이 아니다
    #                               (test_distribution_engine_gaps.py 가 호출처를 단언한다).
    #          (`distribute_manual` 과 Learn 루프 셋, `detect_repeat_miss`·`improve_matching`·
    #           `improve_scheduling` 은 PLAN_70 Phase 2 에서 지웠다.
    #           `src/infrastructure/runtime/` 에 `automation_scheduler`·`tick` 은 있지만
    #           **Learn 루프를 도는 것은 없었다.**)
}
"""`src/` 안의 어떤 파일도 import 하지 않는 use case 모듈 → **왜 안 불리는가** (실측 2026-09-05).

🔒 면제가 아니라 **현재값 고정**이다. 늘리려면 이 사전을 직접 고쳐야 하므로 diff 에
   드러난다. 시험은 늘어남 자체는 막지 않는다. 배선이 끝나면 이름을 지우는 것이 곧
   진척의 기록이다.

🔴 **사유를 넷으로 갈라 두는 것이 요점이다.** 21개를 한 덩어리로 두면 *"배선하면 되는 일"*
   로 읽히는데, 실측하면 넷 다 다른 결정을 요구한다.

   ① 제품 API 가 같은 판정을 이미 한다(1) - 배선은 **도는 경로를 갈아 끼우는 것**이다
   ② 제품 표면이 없다(0) - 배선이 아니라 **기능 신설**이다. 항목은 PLAN_70 Phase 2 에서 모두 지웠다
   ③ 게이트에 막혀 있다(2) - 노무사 서명이나 공급자 승인이 오면 열린다
   ④ 소비자가 미정이다(0) - 마지막 항목 `notify_deadline` 은 D-03 에서 `/tick` 점검기로 배선했다

   ⚠️ 어느 것도 *"부를 곳을 하나 더하면 되는 일"* 이 아니다. 특히 ①을 그대로 배선하면
      기능이 **줄어든다** - 동료 기준선 같은 것이 새 경로에는 없다.
"""


def _module_name(path: Path) -> str:
    return ".".join(path.relative_to(_ROOT).with_suffix("").parts)


def _src_modules() -> dict[str, Path]:
    return {
        _module_name(path): path
        for path in sorted(_SRC.rglob("*.py"))
        if "__pycache__" not in path.parts
    }


def _imported_modules(path: Path, known: set[str]) -> set[str]:
    """이 파일이 import 하는 `known` 안의 모듈들.

    `from pkg import name` 은 `pkg.name` 이 모듈일 수도 패키지 안의 심볼일 수도 있으므로
    둘 다 후보로 넣고 실재하는 것만 남긴다.
    """
    found: set[str] = set()
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            for candidate in (node.module, f"{node.module}.__init__"):
                if candidate in known:
                    found.add(candidate)
            for alias in node.names:
                candidate = f"{node.module}.{alias.name}"
                if candidate in known:
                    found.add(candidate)
        elif isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names if alias.name in known)
    return found


def _use_case_modules(modules: dict[str, Path]) -> list[str]:
    return sorted(
        name
        for name in modules
        if name.startswith(_USE_CASE_PREFIX) and not name.endswith(".__init__")
    )


def _unwired_use_cases() -> set[str]:
    """`use_cases/` 밖의 `src/` 파일 중 아무도 import 하지 않는 use case 의 **짧은 이름**.

    🔒 `use_cases/` 끼리의 import 는 세지 않는다. use case 가 서로를 부르는 것은 제품
       표면에 닿았다는 증거가 아니다 - 그 묶음 전체가 미도달일 수 있다.
    """
    modules = _src_modules()
    use_cases = set(_use_case_modules(modules))
    consumed: set[str] = set()
    for name, path in modules.items():
        if name.startswith(_USE_CASE_PREFIX):
            continue
        consumed |= _imported_modules(path, set(modules)) & use_cases
    return {name[len(_USE_CASE_PREFIX) :] for name in use_cases - consumed}


def test_the_use_case_import_graph_is_not_empty() -> None:
    """🔒 양성 대조. 그래프를 못 읽으면 아래 규칙이 *"전부 미배선"* 이라고 말한다."""
    modules = _src_modules()
    use_cases = _use_case_modules(modules)
    assert len(use_cases) >= 30, f"use case 모듈을 {len(use_cases)}개만 읽었다"

    unwired = _unwired_use_cases()
    assert len(unwired) < len(use_cases), (
        "use case 전부가 미배선으로 잡힌다 - import 판정이 깨졌다. "
        "실제로는 라우터가 use case 를 직접 부른다."
    )
    assert "product_actions" not in unwired, (
        "`product_actions` 는 여러 라우터가 부르는데 미배선으로 잡힌다 - 판정이 깨졌다."
    )


def test_no_new_use_case_is_left_without_a_caller() -> None:
    """🚨 **정본 RED**: 부르는 곳 없는 use case 를 새로 더하지 않는다.

    선언만 늘면 테스트는 초록인 채로 제품 표면과 코드가 벌어진다. 그 벌어짐은
    *"기능이 없다"* 가 아니라 **"기능이 있는데 도달할 길이 없다"** 이고, 둘은 겉으로
    구별되지 않는다.
    """
    surprises = sorted(_unwired_use_cases() - set(_UNWIRED_USE_CASES))
    assert not surprises, (
        f"부르는 곳이 없는 use case 가 새로 생겼다: {surprises}. "
        "라우터나 다른 use case 소비자에 배선하라. 지금 배선할 수 없다면 "
        "`_UNWIRED_USE_CASES` 에 더하지 말고 왜 지금 배선할 수 없는지부터 정하라 - "
        "이 집합은 늘리라고 있는 것이 아니라 줄이라고 있다."
    )


def test_the_unwired_list_does_not_outlive_the_problem() -> None:
    """🔒 배선이 끝난 이름이 목록에 남으면, 다음에 같은 이름이 다시 고아가 돼도 조용하다."""
    stale = sorted(set(_UNWIRED_USE_CASES) - _unwired_use_cases())
    assert not stale, (
        f"등재된 미배선 use case 가 이미 배선됐다: {stale}. "
        "`_UNWIRED_USE_CASES` 에서 지워라 - 그것이 진척의 기록이다."
    )


def test_an_unwired_use_case_is_still_verified_somewhere() -> None:
    """🔒 "배선 안 됨" 이 "검증 안 됨" 과 같은 뜻이 되지 않게 한다.

    실측(2026-09-04) 21개 전부 테스트에서 모듈 경로가 나온다. 그 성질이 깨지면 그 use case
    는 부르는 곳도 없고 확인하는 곳도 없는 상태이므로, 미배선이 아니라 **방치**다.
    """
    sources = [
        path.read_text(encoding="utf-8")
        for path in sorted(_TEST.rglob("*.py"))
        if "__pycache__" not in path.parts
    ]
    blob = "\n".join(sources)
    unverified = sorted(
        name for name in _UNWIRED_USE_CASES if f"{_USE_CASE_PREFIX}{name}" not in blob
    )
    assert not unverified, (
        f"부르는 곳도 없고 테스트도 이름을 모르는 use case: {unverified}. "
        "미배선인 것까지는 등재로 견디지만, 검증까지 없으면 그것은 방치다."
    )


# ---------------------------------------------------------------------------
# ARCH-4. 어댑터가 없는 포트
# ---------------------------------------------------------------------------

_PORTS_WITHOUT_AN_ADAPTER = {
    "LaborerOutsourcingPort": (
        "`run_labor_eligibility`·`run_payroll`·`domain/services/labor_eligibility` 가 쓰지만 "
        "infrastructure 구현이 없다. R4 외부 위임 경로라 어댑터가 외부 계약에 달려 있다. "
        "🔒 `PLAN_36`·`PLAN_28` 레지스트리 행이 `gate=Blocking` 이고 차단 사유가 독립 노무 "
        "사인오프다. 계약 없이 어댑터를 쓰면 그 코드가 곧 계약의 추정이 된다."
    ),
    "TaxInvoiceProvider": (
        "전자세금계산서 공급자(팝빌) 계약 전이라 어댑터를 만들지 않았다(연동 백로그 CONN-KR-09). "
        "계약 없이 어댑터를 쓰면 그 코드가 곧 계약의 추정이 된다. 계약은 발행과 상태 조회 둘뿐이고 "
        "`test_tax_invoice_issuer.py` 의 고정 응답 대역이 그것을 고정한다. "
        "홈택스 수집은 계약에 없다"
    ),
    "QueryIntentClassifierPort": (
        "`answer_store_query.py` 가 받는 분류 포트다. 질문 패널의 규칙·모델·Decision 분류기를 "
        "PLAN70 Phase 8 8.7 2단계에서 지웠고, 지금 소비자 `manager_store_query.py` 는 "
        "모델이 고른 조회 종류를 그대로 돌려주는 응용 계층의 고정 분류기(`_FixedIntent`)를 넣는다. "
        "infrastructure 구현은 없다. 포트를 지우면 `AnswerStoreQueryUseCase` 의 시그니처가 "
        "바뀌므로 이번 단계에서는 남겼다"
    ),
    "AnswerPhrasingPort": (
        "`answer_store_query.py` 의 선택 인자(`phrasing`)다. 질문 패널의 문장 다시 쓰기 어댑터를 "
        "PLAN70 Phase 8 8.7 2단계에서 지웠고 `manager_store_query.py` 는 이 인자를 넘기지 않아 "
        "결정론적 문장이 그대로 나간다. 구현과 호출처가 모두 없다. 포트를 지우면 use case 와 "
        "`test_answer_numbers_stay_computed.py` 의 허용 포트 목록을 함께 고쳐야 하므로 남겼다"
    ),
    "TaxInvoiceLedger": (
        "발행 요청 원장은 공급자 어댑터와 같이 쓰일 때만 의미가 있어 구현을 미뤘다. "
        "영속 원장은 표, 행 수준 보안, 반환·파기 분류가 함께 필요하며 "
        "`test_tax_invoice_issuer.py` 의 메모리 원장이 "
        "같은 점유(claim)와 재점유(reclaim) 계약을 시험한다"
    ),
}
"""infrastructure 구현·참조가 0인 포트 (2026-09-04 실측 5개 → 2026-09-05 3개 →
2026-10-07 1개 → 같은 날 B5 에서 2개 → 2026-10-08 D-13 에서 `Outbox` 가 더해져 3개 →
같은 날 PLAN_70 4.14 에서 `Outbox` 와 `PolicyProviderPort` 가 빠져 1개).

🔒 현재값 고정이다. 등재 없이 3번째가 생기면 실패하지만, 사전에 이름을 더하는 것은 막지
   않는다. 각 항목은 **측정된 사실**을 적는다 -
   추정한 소유 계획을 적지 않는다.

✅ **2026-09-05 에 둘이 빠졌다(ARCH-4).**

`VisionEvaluator` 는 어댑터가 처음부터 있었다(`infrastructure/drivers/vision.py` 의
`VisionDriver`). 다만 **포트 이름을 어디에서도 부르지 않아** 적합을 아무도 재지 않았고,
`evaluate` 시그니처가 갈라져도 조립 시점까지 조용했다. `TYPE_CHECKING` 아래에 적합 확인
함수를 두어 mypy 가 그 어긋남을 잡게 했다. (2026-10-08 PLAN_70 Phase 3 D-23 에서 `VisionEvaluator`
포트와 `VisionDriver` 를 사진 판정 사슬과 함께 지웠다.)

`IdGen` 은 어댑터가 정말 없었다. `infrastructure/runtime/id_gen.py` 의 `UuidIdGen` 을
만들고 `propose_write` 에 주입을 열었다. 그전에는 `uuid4()` 를 함수 안에서 직접 불러
승인 요청 id 를 테스트가 고정할 수 없었다.

✅ **2026-10-07 PLAN_70 Phase 2 에서 `ApprovalGate` 가 빠졌다.** 소비자인 `propose_write`·
`approve_request` 를 부르는 곳이 `src/` 안에 끝내 생기지 않아, 두 도구와 포트 자신을 지웠다.
`IdGen` 도 어댑터 `UuidIdGen` 과 함께 지웠다.

✅ **2026-10-07 PLAN_70 Phase 2 에서 `InquiryPort` 도 빠졌다.** 구현과 소비자가 모두 0이었고, 실제
문의 기능은 `domain/services/support_inquiry.py`, `api/internal_operations.py`,
`web/components/SupportInquiry.tsx` 가 다른 설계로 수행하므로 포트를 지웠다(`InquiryThread`,
`InquiryResult` 별칭 포함). 그때 남은 하나가 `LaborerOutsourcingPort` 였다.

✅ **2026-10-08 PLAN_70 4.14 에서 `PolicyProviderPort` 와 `Outbox` 가 빠졌다.**

`PolicyProviderPort` 는 포트를 운영 시그니처 `snapshot_for(identity, *, capability)` 로 고쳤다
(제품 SPEC 이 이 포트를 MUST 로 정하므로 지우지 않았다). `PostgresPolicyProvider` 옆에
`TYPE_CHECKING` 적합 확인 함수를 두어 mypy 가 증명하고, 소비자 `capability_sensors.py` 는 `Any`
대신 포트 타입으로 받는다.

`Outbox` 는 쓰기 포트를 없앴다. 업무 엔진은 outbox 에 쓰지 않고, 승인 트랜잭션이 만든 행을
조회만 하는 읽기 전용 포트 `ApprovedOutboxRef` 로 id 를 받는다. 운영 구현은 이미 있던
`PostgresApprovalOutboxRef` 이고 `kernel/approval_reader.py` 옆에 적합 확인 함수를 두었다.
"""


def _declared_ports() -> dict[str, str]:
    """`ports/` 가 선언한 Protocol·ABC 이름 → 선언 파일."""
    found: dict[str, str] = {}
    for path in sorted((_ROOT / _PORTS_DIR).rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        for node in ast.parse(path.read_text(encoding="utf-8")).body:
            if not isinstance(node, ast.ClassDef):
                continue
            bases = {ast.unparse(base) for base in node.bases}
            if any("Protocol" in base or base == "ABC" for base in bases):
                found[node.name] = path.relative_to(_ROOT).as_posix()
    return found


_PORTS_NEEDING_A_TYPE_CHECKED_PROOF = frozenset(
    {
        "ApprovedOutboxRef",
        "PolicyProviderPort",
        "AutonomousManagerIntentsPort",
        "ManagerAgentMessageProcessingPort",
        "ManagerMemoryRepositoryPort",
    }
)
"""이름이 `src/infrastructure/` 에 나와도 '어댑터 있음' 으로 세지 않는 포트 (D-13, 2026-10-08).

🔴 이름 일치는 주석·docstring·소비자 쪽 타입 표기도 같은 한 표로 센다. 실측으로 두 포트가 이
때문에 어댑터가 있는 것처럼 계산됐다.

  · `Checkpointer` - 어댑터 docstring 한 줄(`run_state_store.py:1`)만이 이름을 불렀다. 실제
    메서드는 포트와 시그니처가 맞지 않았고 소비자도 `src/` 에 없었다. 같은 날 포트를 지웠다.
    이 목록에 올려 센서가 그 미탐을 잡는 것을 확인한 뒤(`새로 생겼다: ['Checkpointer']`) 지웠다.
  · `Outbox` - 소비자(`work_engine.py`)의 타입 표기만이 이름을 불렀다. 운영 구현
    `OutboxService.enqueue` 는 포트와 시그니처가 맞지 않았다(D-55). 2026-10-08 PLAN_70 4.14 에서
    쓰기 포트를 지우고 읽기 전용 `ApprovedOutboxRef` 로 바꿨다. 같은 모양의 실수를 막으려고
    후속 포트도 이 목록에 올린다.
  · `PolicyProviderPort` - 소비자 쪽 타입 표기가 이름을 부르게 되었으므로, 운영 구현 옆의 증명이
    사라져도 이름만으로 어댑터가 있는 것으로 세지 않게 한다(4.14).

이 포트들은 `TYPE_CHECKING` 적합 확인 방식으로만 어댑터를 인정한다(첫 선례 `VisionDriver` 는
PLAN_70 Phase 3 D-23 에서 지웠다). `if TYPE_CHECKING:` 아래에서 어댑터를 인자로 받아 포트
타입으로 돌려주는 함수가 있으면, `uv run mypy` 가 적합을 증명한다.
`_type_checked_proofs_in` 이 그 모양을 센다.

🔒 목록을 넓히지 않는다. 모든 포트에 요구하면 구조적 타이핑으로 구현된 포트 28개가 한꺼번에
'어댑터 없음' 이 돼 소음이 된다(D-13 실측). 이름 일치가 실제로 틀린 것으로 확인된 포트만 올린다.
"""


def _is_type_checking_guard(test: ast.expr) -> bool:
    return (isinstance(test, ast.Name) and test.id == "TYPE_CHECKING") or (
        isinstance(test, ast.Attribute) and test.attr == "TYPE_CHECKING"
    )


def _type_checked_proofs_in(source: str) -> set[str]:
    """`if TYPE_CHECKING:` 아래 적합 확인 함수가 반환 타입으로 지목하는 이름들.

    적합 확인 함수의 모양만 센다: `def f(driver: Impl) -> Port: return driver`. 인자를 그대로
    돌려줘야 mypy 가 `Impl` 이 `Port` 를 만족하는지 본다. 본문이 `...` 이면 아무것도 재지
    않으므로 세지 않는다. import 도 세지 않는다 - 이름을 불러올 뿐 적합을 재지 않는다.
    """
    found: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if not (isinstance(node, ast.If) and _is_type_checking_guard(node.test)):
            continue
        for stmt in node.body:  # `else` 갈래는 런타임에도 도는 코드라 증거가 아니다.
            for fn in ast.walk(stmt):
                if not isinstance(fn, ast.FunctionDef) or fn.returns is None:
                    continue
                params = {arg.arg for arg in fn.args.args}
                if any(
                    isinstance(ret, ast.Return)
                    and isinstance(ret.value, ast.Name)
                    and ret.value.id in params
                    for ret in ast.walk(fn)
                ):
                    found |= {n.id for n in ast.walk(fn.returns) if isinstance(n, ast.Name)}
    return found


def _type_checked_proofs() -> set[str]:
    """`src/infrastructure/` 전체에서 mypy 가 적합을 증명하는 포트 이름들."""
    proofs: set[str] = set()
    for path in sorted((_SRC / "infrastructure").rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        text = path.read_text(encoding="utf-8")
        if "TYPE_CHECKING" in text:
            proofs |= _type_checked_proofs_in(text)
    return proofs


def _ports_without_an_infrastructure_reference() -> set[str]:
    """infrastructure 어디에서도 이름이 나오지 않는 포트.

    🔒 `ports/` 패키지 안의 재수출은 소비로 세지 않는다. `__init__.py` 가 이름을 다시
       내보내는 것은 누군가 그 포트를 **쓴다**는 뜻이 아니다. 처음에 그것을 소비로 셌다가
       `InquiryPort` 를 놓쳤다.

    🔒 단어 경계로 맞춘다. 부분문자열로 세면 `IdGen` 이 `PinnedIdGenerator` 에 걸려
       살아 있는 것처럼 보인다 - 실제로 그렇게 한 번 틀렸다.
    """
    sources = {
        path.relative_to(_ROOT).as_posix(): path.read_text(encoding="utf-8")
        for path in sorted(_SRC.rglob("*.py"))
        if "__pycache__" not in path.parts
    }
    proofs = _type_checked_proofs()
    orphans: set[str] = set()
    for name in _declared_ports():
        if name in _PORTS_NEEDING_A_TYPE_CHECKED_PROOF:
            # 🔒 이 포트들은 이름이 나오는 것으로는 어댑터가 아니다 - mypy 의 증명이 있어야 한다.
            if name not in proofs:
                orphans.add(name)
            continue
        pattern = re.compile(rf"\b{re.escape(name)}\b")
        if not any(
            rel.startswith("src/infrastructure/") and pattern.search(text)
            for rel, text in sources.items()
        ):
            orphans.add(name)
    return orphans


def test_the_port_scan_actually_finds_ports() -> None:
    """🔒 양성·음성 대조. 선언을 못 읽으면 아래 규칙이 공허하게 통과한다."""
    ports = _declared_ports()
    assert len(ports) >= 40, f"포트 선언을 {len(ports)}개만 읽었다"
    assert "StateRepository" in ports, "실재하는 포트 하나조차 못 읽는다 - 파서가 깨졌다."

    orphans = _ports_without_an_infrastructure_reference()
    assert len(orphans) < len(ports), (
        "포트 전부가 어댑터 없음으로 잡힌다 - infrastructure 탐색이 깨졌다."
    )
    assert "StateRepository" not in orphans, (
        "`StateRepository` 는 Postgres 어댑터가 있는데 어댑터 없음으로 잡힌다 - 판정이 깨졌다."
    )


def test_the_type_checked_proof_scan_reads_a_real_precedent() -> None:
    """🔒 양성·음성 대조. 증명 스캔이 비어 있으면 증명이 필요한 포트가 전부 '어댑터 없음' 이다.

    첫 선례였던 `VisionDriver` 의 적합 확인은 사진 판정 사슬과 함께 지웠다(PLAN_70 Phase 3
    D-23). 지금은 `persistence/document_revisions.py` 의 `StandardRevisionReviewPort` 확인이
    같은 모양의 실물이다.
    """
    proofs = _type_checked_proofs()
    assert "StandardRevisionReviewPort" in proofs, (
        "`document_revisions.py` 의 `TYPE_CHECKING` 적합 확인을 못 읽는다 - 증명 스캔이 깨졌다."
    )
    # 이름이 나오는 것과 증명은 다르다. `ImageSanitizerPort` 는 구현이 있지만 증명은 없다.
    assert "ImageSanitizerPort" not in proofs


_PROOF_SHAPE = """
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    def _fits(driver: Impl) -> Port:
        return driver
"""


@pytest.mark.parametrize(
    ("source", "counted"),
    [
        (_PROOF_SHAPE, True),
        (
            _PROOF_SHAPE.replace("from typing import TYPE_CHECKING", "import typing").replace(
                "if TYPE_CHECKING:", "if typing.TYPE_CHECKING:"
            ),
            True,
        ),
        # 런타임에도 도는 함수는 mypy 가 이 모양으로 재지 않는다 - 증거가 아니다.
        (_PROOF_SHAPE.replace("if TYPE_CHECKING:", "if True:"), False),
        # 인자를 돌려주지 않는 본문(`...`)은 아무것도 재지 않는다.
        (_PROOF_SHAPE.replace("return driver", "..."), False),
        # `else` 갈래는 런타임에 도는 코드다.
        (
            "from typing import TYPE_CHECKING\n"
            "if TYPE_CHECKING:\n    pass\nelse:\n"
            "    def _fits(driver: Impl) -> Port:\n        return driver\n",
            False,
        ),
        # 주석·docstring·import 는 이름을 부를 뿐 적합을 재지 않는다.
        ('"""Port 를 구현한다."""\n# Port\nfrom x import Port\n', False),
        (
            "from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    from x import Port\n",
            False,
        ),
    ],
    ids=[
        "vision_shape",
        "attribute_guard",
        "not_under_type_checking",
        "ellipsis_body",
        "else_branch",
        "docstring_comment_import",
        "type_checking_import_only",
    ],
)
def test_the_type_checked_proof_scan_counts_only_the_vision_shape(
    source: str, counted: bool
) -> None:
    assert ("Port" in _type_checked_proofs_in(source)) is counted


def test_ports_that_need_a_proof_are_declared_ports() -> None:
    """🔒 포트를 지우면 이 목록의 이름도 함께 지워야 한다 - 없는 포트가 목록에 남지 않게 한다."""
    undeclared = sorted(_PORTS_NEEDING_A_TYPE_CHECKED_PROOF - set(_declared_ports()))
    assert not undeclared, (
        f"선언되지 않은 포트가 `_PORTS_NEEDING_A_TYPE_CHECKED_PROOF` 에 남았다: {undeclared}. "
        "포트를 지웠다면 이 목록에서도 지워라."
    )


def test_no_new_port_is_declared_without_an_adapter() -> None:
    """🚨 **정본 RED**: 구현이 없는 포트를 새로 선언하지 않는다.

    포트는 계약이고 계약은 지킬 쪽이 있어야 성립한다. 구현 없는 포트는 use case 가 기대는
    지점처럼 보이지만 실행하면 조립 시점에 아무것도 꽂히지 않는다.
    """
    registered = set(_PORTS_WITHOUT_AN_ADAPTER)
    surprises = sorted(_ports_without_an_infrastructure_reference() - registered)
    assert not surprises, (
        f"infrastructure 구현이 없는 포트가 새로 생겼다: {surprises}. "
        "어댑터를 붙이거나, 왜 지금 붙일 수 없는지 측정된 사실과 함께 "
        "`_PORTS_WITHOUT_AN_ADAPTER` 에 등재하라."
    )


def test_the_adapterless_port_register_does_not_outlive_the_problem() -> None:
    """🔒 어댑터가 붙었는데 등재가 남으면, 다음에 같은 포트가 다시 비어도 조용히 면제된다."""
    stale = sorted(set(_PORTS_WITHOUT_AN_ADAPTER) - _ports_without_an_infrastructure_reference())
    assert not stale, (
        f"등재된 포트에 이미 어댑터가 붙었다: {stale}. "
        "`_PORTS_WITHOUT_AN_ADAPTER` 에서 지워라 - 그것이 진척의 기록이다."
    )


def test_every_adapterless_port_records_a_measured_reason() -> None:
    """🔒 사유가 비어 있으면 그것은 등재가 아니라 은폐다."""
    empty = sorted(name for name, why in _PORTS_WITHOUT_AN_ADAPTER.items() if not why.strip())
    assert empty == [], f"사유가 비어 있는 항목: {empty}"


def test_every_unwired_use_case_says_why_it_is_not_wired() -> None:
    """🔒 사유가 비면 등재가 아니라 은폐다.

    🔴 이 목록이 21개의 **이름만** 들고 있던 동안, 그것은 *"배선하면 되는 일 21건"* 으로
       읽혔다. 2026-09-04 실측 당시에는 넷 다 다른 결정을 요구했다 - 도는 경로를 갈아
       끼우는 것(8), 기능 신설(5), 노무사 서명 대기(1), 소비자 미정(7). 현재는 ①1
       ②0 ③2 ④0 이다. 사유가 있어야 다음 사람이 **재조사 없이** 판단할 수 있다.
    """
    thin = sorted(name for name, why in _UNWIRED_USE_CASES.items() if len(why.strip()) < 15)
    assert not thin, f"사유가 비었거나 너무 짧은 등재: {thin}. 왜 지금 배선할 수 없는지 적어라."


#: 사유가 지목하는 것들. 이 셋은 실물이라 **존재 여부를 물을 수 있다.**
_CITED_API_FILE = re.compile(r"\bapi/(\w+)\.py\b")
_CITED_PY_FILE = re.compile(r"\b(\w+)\.py\b")
_CITED_ROUTE = re.compile(r"\b(v1/[\w/\-]+)\b")


def test_every_reason_cites_something_that_exists() -> None:
    """🚨 **정본 RED**: 사유가 지목한 파일·라우트·게이트가 실재해야 한다.

    🔴 실측 2026-09-05. 같은 세션에서 만든 **다른** 등재 대장
       (`test_verify_declares_what_it_does_not_run.py`)이 네 항목 전부 거짓 사유를 달고도
       초록이었다. 그쪽 규칙도 여기와 똑같이 **사유의 길이**만 쟀기 때문이다. 길이는
       사유가 참인지 묻지 않는다([[register-is-not-falsifiable]]).

    🔒 그래서 사유가 이름을 대는 것만이라도 **실물과 대조한다.** *"`api/finance.py` 가
       `GET /v1/finance/margins` 에서 직접 계산한다"* 는 문장은 그 파일과 그 라우트가
       있을 때만 말이 된다. 라우트가 사라지면 그 항목은 *"이미 다른 경로가 한다"* 가
       아니게 되므로 다시 판단해야 한다.

    ⚠️ 이 대조는 *"사유가 옳은가"* 까지는 못 본다. ④묶음(소비자 미정)은 D-03 에서 비었다.
       다시 생기면 지목할 실물이 없어 여기서 아무것도 검사되지 않는다 - 그 사유는
       **결정의 부재**이기 때문이다.
    """
    api_dir = _SRC / "infrastructure" / "api"
    api_source = " ".join(
        path.read_text(encoding="utf-8") for path in sorted(api_dir.rglob("*.py"))
    )
    known_py = {path.name for path in _SRC.rglob("*.py") if "__pycache__" not in path.parts}

    problems: list[str] = []
    for name, why in _UNWIRED_USE_CASES.items():
        for stem in _CITED_API_FILE.findall(why):
            if not (api_dir / f"{stem}.py").is_file():
                problems.append(f"{name}: `api/{stem}.py` 가 없다")
        for basename in _CITED_PY_FILE.findall(why):
            if f"{basename}.py" not in known_py:
                problems.append(f"{name}: `{basename}.py` 가 `src/` 에 없다")
        for route in _CITED_ROUTE.findall(why):
            if route not in api_source:
                problems.append(f"{name}: 라우트 `{route}` 가 어느 라우터에도 없다")

    assert not problems, (
        f"사유가 실재하지 않는 것을 지목한다: {problems}. 지목한 표면이 사라졌다면 그 항목의 "
        "분류가 바뀐 것이므로, 사유를 고치는 것으로 끝내지 말고 **다시 판단하라**."
    )


def test_every_adapterless_port_reason_cites_files_that_exist() -> None:
    """🔒 `_PORTS_WITHOUT_AN_ADAPTER` 의 사유가 지목한 파일이 실재해야 한다 (D-13).

    위 `test_every_reason_cites_something_that_exists` 는 `_UNWIRED_USE_CASES` 만 본다. 이쪽 사유는
    파일명으로 *"왜 어댑터가 없는가"* 를 설명하므로, 그 파일이 사라지거나 이름이 바뀌면 사유가
    근거를 잃는다. 길이만 재면 사유가 거짓이어도 초록이다.
    """
    known_py = {
        path.name
        for root in (_SRC, _TEST)
        for path in root.rglob("*.py")
        if "__pycache__" not in path.parts
    }
    # 양성 대조: 이 정규식이 사유에서 파일명을 실제로 뽑는다. 못 뽑으면 아래 단언은 공짜다.
    # 장부에 남은 항목은 파일명을 인용하지 않으므로, 정규식 자체는 합성 사유로 대조한다.
    assert _CITED_PY_FILE.findall("`work_engine.py` 가 쓰고 `worker.py` 가 만족한다") == [
        "work_engine",
        "worker",
    ]

    problems = [
        f"{port}: `{basename}.py` 가 `src/`·`test/` 에 없다"
        for port, why in _PORTS_WITHOUT_AN_ADAPTER.items()
        for basename in _CITED_PY_FILE.findall(why)
        if f"{basename}.py" not in known_py
    ]
    assert not problems, (
        f"사유가 실재하지 않는 파일을 지목한다: {problems}. 파일이 사라졌거나 이름이 바뀌었다면 "
        "그 항목의 분류가 바뀐 것이므로, 사유를 고치는 것으로 끝내지 말고 **다시 판단하라**."
    )


def test_the_gated_use_case_is_really_in_the_gate() -> None:
    """🚨 **정본 RED**: 게이트에 막혔다는 사유는 그 게이트가 실제로 잡고 있어야 한다.

    ③묶음의 `run_labor_eligibility` 는 *"`LAB01_REVIEW_PATHS` 에 있어 노무사 서명을
    기다린다"* 고 주장한다. 그 주장의 실물은 `lab01_rules.py` 의 튜플 하나뿐이므로 직접
    확인한다. 목록에서 빠지면 그것은 **잠금이 풀린 것**이고, 그때 이 항목은 거버넌스 대기가
    아니라 그냥 미배선이 된다 - 두 상태는 사람이 할 일이 다르다.

    🔒 형제 대조도 함께 본다. `run_payroll` 은 같은 목록에 있으면서 **이미 배선돼 있다.**
       그 둘이 갈리므로 *"목록에 있으면 배선할 수 없다"* 가 아니라 *"이 판정만 잠겨 있다"*
       가 맞는 설명이다. 형제가 목록에서 빠지면 그 대조가 성립하지 않는다.
    """
    from src.infrastructure.persistence.lab01_rules import LAB01_REVIEW_PATHS

    for use_case in ("run_labor_eligibility", "run_payroll"):
        expected = f"src/application/use_cases/{use_case}.py"
        assert expected in LAB01_REVIEW_PATHS, (
            f"`{use_case}` 가 `LAB01_REVIEW_PATHS` 에 없다. `_UNWIRED_USE_CASES` 의 "
            "③묶음 사유가 근거를 잃었으므로 그 항목을 다시 판단하라."
        )

    assert "run_labor_eligibility" in _UNWIRED_USE_CASES, (
        "③묶음의 전제가 바뀌었다. 배선됐다면 등재에서 지우고 이 대조도 함께 고쳐라."
    )
    assert "run_payroll" not in _UNWIRED_USE_CASES, (
        "형제 대조가 깨졌다. `run_payroll` 이 미배선이 되면 *'이 판정만 잠겨 있다'* 는 "
        "설명이 성립하지 않는다 - 목록 전체가 잠긴 것일 수 있다."
    )
