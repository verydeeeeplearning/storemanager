"""선언된 표면에 **런타임 경로**가 있는가 - use case 와 포트 (2026-09-04, ARCH-1·ARCH-4).

## 🔴 무엇이 어긋나 있었나

두 자리에서 같은 모양이 나온다. 선언은 늘었는데 그것을 부르는 경로가 없다.

| 표면 | 실측 (2026-09-04) |
|---|---|
| `src/application/use_cases/` 모듈 45개 | **21개**를 `src/` 안의 어떤 파일도 import 하지 않는다 |
| `ports/` 의 Protocol 46개 | **5개**가 infrastructure 참조 0 |
| 그중 `IdGen`·`InquiryPort` | 소비자도 0 |

21개 전부 테스트에서는 이름이 나온다. 즉 구현도 있고 검증도 있는데 **제품 표면이 부르지
않는다.** 테스트만 보면 초록이라 이 공백은 어떤 게이트에서도 드러나지 않는다.

## 🔒 이 센서가 하는 일

**지금 값을 고정하고 22번째·6번째를 막는다.** 상한은 한 방향으로만 내려간다.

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

_ROOT = Path(__file__).resolve().parents[2]
_SRC = _ROOT / "src"
_TEST = _ROOT / "test"
_USE_CASE_PREFIX = "src.application.use_cases."
_PORTS_DIR = "src/domain/interfaces/ports"


# ---------------------------------------------------------------------------
# ARCH-1. 제품 표면이 부르지 않는 use case
# ---------------------------------------------------------------------------

_UNWIRED_USE_CASES: dict[str, str] = {
    # ── ① 제품 API 가 **같은 판정을 이미 다른 경로로** 한다 (8건) ────────────────────
    #    배선하면 도는 경로를 갈아 끼우는 것이고, 그것은 리팩터가 아니라 제품 판정이다.
    #    예: `api/finance.py` 는 원시 SQL + RLS GUC 로 마진을 계산하는데(동료 기준선 포함)
    #    `compute_margin` 은 `StateRepository` 로 읽는다. 두 경로는 같은 답을 주지 않는다.
    "compute_margin": "api/finance.py 가 GET /v1/finance/margins 에서 직접 계산한다",
    "alert_loss": "같은 마진 경로. 손실 경보도 finance 라우터가 소유한다",
    "emit_margin_signal": "같은 마진 경로. 신호 방출도 finance 라우터가 소유한다",
    "register_recipe": "api/finance.py 의 POST /v1/finance/menu-costs 가 소유한다",
    "register_staff": "api/onboarding.py·operations.py 가 직원 등록 표면을 소유한다",
    "confirm_schedule": "api/schedules.py 가 확정 전이를 소유한다",
    "grade_manual_check": (
        "🔴 2026-09-05 재분류(④→①). 종전 사유는 *'평가 파이프라인 소유가 미정'* 이었지만 "
        "`judge_against_standard._escalate` 가 **이미 에스컬레이션을 소유한다**"
        "(`judge_against_standard.py:149`). 게다가 그 함수의 주석(`:78~86`)이 M1 을 이중으로 "
        "올리면 *'알림이 두 번 간다 - 점주는 같은 건을 두 번 보고, 둘 중 하나를 처리하면 "
        "나머지가 유령으로 남는다'* 고 못박고 있다. 즉 이 루프를 배선하는 것은 소비자를 "
        "고르는 일이 아니라 **이중 알림을 만드는 일**이다. `work_engine_judges.py:120` 은 "
        "그 결과의 `escalated` 를 읽어 투영만 한다"
    ),
    "ingest_sales": (
        "🔴 2026-09-05 재분류(④→①). 종전 사유는 *'POS 웹훅과 배치 중 어느 쪽이 소유할지 "
        "미정'* 이었지만 실측하면 **이미 정해져 있다** - api/pos_webhooks.py 가 매출 인입을 "
        "소유하고, 그 라우터는 이 모듈이 아니라 `phase2_foundations.ingest_pos_webhook` 을 "
        "부른다. 즉 소비자 미정이 아니라 **같은 관심사의 구현이 둘**이고, 이 쪽이 안 불리는 "
        "쪽이다. 배선하면 도는 경로를 갈아 끼우게 되므로 제품 판정이다"
    ),
    # ── ② 제품 표면이 **아직 없다** (4건; 2026-09-10 HQ resolver 연결 후) ─────────
    #    실측 2026-09-05: 이 개념으로 열린 라우트가 0개다. 배선하려면 라우트·인가·화면을
    #    새로 만들어야 하므로 그것은 배선이 아니라 **기능 신설**이다.
    #
    #    🔒 다섯의 도메인 기호(`ParkingReserve`·`WorkPlanRepositoryPort`·`entities.work_plan`·
    #       `declaration_draft`·`PaymentObligationForecast`)를 `src/` 전체에서 찾아 **api/ 에
    #       걸리는 것이 하나도 없음**을 확인했다.
    #
    #    ⚠️ `suggest_parking_reserve` 는 한 칸 더 파야 했다. `phase2_operations.py:269`
    #       (`prepare_tax_review_package`)가 `inputs.parking_reserve` 를 **요구**하고 그
    #       모듈은 `api/internal_operations.py` 가 import 하므로, 얼핏 살아 있는 소비자가
    #       있는 것처럼 보인다. 그런데 그 라우터가 가져가는 것은
    #       `build_franchise_roadmap`·`recommend_order`·`recommend_order_with_policy` 셋뿐이고
    #       `prepare_tax_review_package` 는 **가져가지 않는다.** 즉 적립을 요구하는 함수
    #       자체가 어느 라우터에도 닿지 않는다.
    #       🔴 이 센서는 **모듈 단위**로 소비를 센다. 모듈이 import 되면 그 안의 함수가
    #          전부 도달 가능한 것처럼 보이지만 실제로는 아닐 수 있다 - 위가 그 예다.
    "suggest_parking_reserve": "라우트 0개. 주차 적립 표면이 제품에 없다",
    # HQ01 manual authoring review now calls resolve_work_plan through
    # work_plan_authoring.py; real two-store preview/publication is verified.
    "distribute_declaration": "라우트 0개. 신고 배포 표면이 제품에 없다",
    "draft_declaration_from_document": "라우트 0개. 문서→신고 초안 표면이 제품에 없다",
    "notify_payment_obligation": "라우트 0개. 지급의무 통지 표면이 제품에 없다",
    # ── ③ 게이트에 막혀 있다 (1건) ────────────────────────────────────────────────
    "run_labor_eligibility": (
        "🔒 방치가 아니라 **거버넌스**다. `lab01_rules.py` 의 `LAB01_REVIEW_PATHS` 에 들어 "
        "있어 노무사 Ed25519 서명 검토를 통과해야 열린다. 형제인 `run_payroll` 은 같은 "
        "목록에 있으면서 이미 배선돼 있으므로, 표면이 없는 것이 아니라 이 판정만 잠겨 있다"
    ),
    # ── ④ 소비자가 정해지지 않았다 (7건) ──────────────────────────────────────────
    #    도메인 로직은 있는데 그것을 **언제 누가 부르는가**가 제품에서 정해지지 않았다.
    #    주기 Job 인지 라우트인지 에이전트 도구인지가 갈래이고, 그 선택이 인가 경계를 바꾼다.
    #
    #    🔒 **2026-09-05 에 여기 있던 여덟을 하나씩 확인했다.** 이름이 아니라 **도메인 기호**
    #       (쓰는 이벤트·엔티티·도메인 서비스)로 지문을 뜬 뒤, 그 기호를 use case 밖에서
    #       소비하는 곳을 읽었다. 이름 유사도로는 안 걸린다 - `ingest_sales` 와
    #       `ingest_pos_webhook` 은 명사가 다르다.
    #
    #       ✅ 확인 결과 제자리인 셋(라우터가 **다른 일**을 한다):
    #          `notify_deadline`  - `api/grants.py` 는 `days_to_deadline` 을 **표시**하고,
    #                               이 use case 는 D-7/D-3 **발송**과 EXPIRED 전이를 한다.
    #          `improve_scheduling` - `api/schedules.py` 는 초안을 읽고 확정할 뿐이고,
    #                               이 use case 는 telemetry 를 모아 **규칙 개선을 제안**한다.
    #          `notify_missing`   - 마감 cron 이 미수신을 찾아 관리자·직원에 알린다.
    #                               라우터들은 알림 **환경설정**을 다룬다.
    #       🔴 옮긴 하나: `grade_manual_check` → ①(아래 사유 참조).
    #
    #       ✅ 남은 넷도 후보 라우터를 열어 확인했다(제자리):
    #          `flag_revised_standards` - 이름이 겹치는 `api/standards.py` 는 `GET
    #                               /v1/standards` **읽기 하나뿐**이다. 개정→재승인 경로가 없다.
    #          `distribute_manual`  - `api/knowledge.py` 의 `_SOURCE_TYPE = "manual"` 은
    #                               *"손으로 올렸다"* 는 **출처 어휘**이고 `Manual` 엔티티를
    #                               import 하지 않는다. 이름이 같아 보이지만 다른 개념이다.
    #          `detect_repeat_miss`·`improve_matching` - 둘 다 telemetry 를 모아 제안을
    #                               만드는 Learn 루프다. `src/infrastructure/runtime/` 에
    #                               `automation_scheduler`·`tick` 은 있지만 **Learn 루프를
    #                               도는 것은 없다.** 그래서 automation 으로 걸지 라우트로
    #                               열지가 남은 갈래이고, 그것이 곧 ④의 정의다.
    "detect_repeat_miss": "반복 누락 판정. 주기 Job / 라우트 갈래 미정",
    "distribute_manual": "매뉴얼 배포. 부르는 주기 Job 이 아직 정해지지 않았다",
    "improve_matching": "지원사업 매칭 개선. 배치 학습 주기 미정",
    "improve_scheduling": "스케줄 개선. 배치 학습 주기가 정해지지 않았다",
    "notify_deadline": "마감 통지. 알림 주기 Job 소유 미정",
    "notify_missing": "누락 통지. 알림 주기 Job 소유가 정해지지 않았다",
}
"""`src/` 안의 어떤 파일도 import 하지 않는 use case 모듈 → **왜 안 불리는가** (실측 2026-09-05).

🔒 면제가 아니라 **현재값 고정**이다. 이 집합은 늘 수 없고 줄기만 한다. 배선이 끝나면
   이름을 지우는 것이 곧 진척의 기록이다.

🔴 **사유를 넷으로 갈라 두는 것이 요점이다.** 21개를 한 덩어리로 두면 *"배선하면 되는 일"*
   로 읽히는데, 실측하면 넷 다 다른 결정을 요구한다.

   ① 제품 API 가 같은 판정을 이미 한다(8) - 배선은 **도는 경로를 갈아 끼우는 것**이다
   ② 제품 표면이 없다(4) - 배선이 아니라 **기능 신설**이다. HQ resolver는 연결됨
   ③ 게이트에 막혀 있다(1) - 노무사 서명이 오면 열린다
   ④ 소비자가 미정이다(7) - 주기 Job·라우트·에이전트 도구 중 무엇이 부를지가 제품 판정이다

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
    assert len(use_cases) >= 40, f"use case 모듈을 {len(use_cases)}개만 읽었다"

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
    "InquiryPort": (
        "구현 0·소비자 0. 포트 선언(`ports/__init__.py`·`ports/adapters.py`) 밖에서 이름을 "
        "아는 곳은 계약 parity 테스트(`test/unit/domain/test_runtime_contracts.py`) 하나뿐이다"
        "(이 센서의 등재는 세지 않는다). 🔒 어댑터를 지금 붙이지 "
        "않는 이유는 부를 표면이 없기 때문이다 - 이 포트가 그리는 문의 라인(PLAN_37 §2)의 "
        "웹 화면이 아직 없다. 소비자 없는 어댑터는 죽은 코드이고, 죽은 코드는 뒤에 "
        "생길 실제 요구와 어긋난 채로 굳는다."
    ),
    "ApprovalGate": (
        "`src/application/tools/commit.py`·`propose.py` 가 쓰지만 infrastructure 구현이 없다. "
        "🔴 실측 2026-09-05: 막힌 것은 어댑터가 아니라 **그 두 도구 자신**이다. "
        "`propose_write` 를 부르는 곳이 `src/` 안에 0개(정의 자신은 제외)이고 `test/` "
        "둘뿐이다(`test_approval_model.py`·`test_id_gen_port_adapter.py`). 즉 "
        "어댑터를 붙여도 그것을 지나는 요청 경로가 없다. 제품 승인 표면은 별도로 "
        "`src/infrastructure/api/product_approvals.py` 가 다른 시그니처로 이미 돌고 있어서, "
        "둘을 합칠지 한쪽을 접을지가 먼저 정해져야 한다."
    ),
    "LaborerOutsourcingPort": (
        "`run_labor_eligibility`·`run_payroll`·`domain/services/labor_eligibility` 가 쓰지만 "
        "infrastructure 구현이 없다. R4 외부 위임 경로라 어댑터가 외부 계약에 달려 있다. "
        "🔒 `PLAN_36`·`PLAN_28` 레지스트리 행이 `gate=Blocking` 이고 차단 사유가 독립 노무 "
        "사인오프다. 계약 없이 어댑터를 쓰면 그 코드가 곧 계약의 추정이 된다."
    ),
}
"""infrastructure 구현·참조가 0인 포트 (2026-09-04 실측 5개 → 2026-09-05 실측 3개).

🔒 현재값 고정이다. 4번째가 생기면 실패한다. 각 항목은 **측정된 사실**을 적는다 -
   추정한 소유 계획을 적지 않는다.

✅ **2026-09-05 에 둘이 빠졌다(ARCH-4).**

`VisionEvaluator` 는 어댑터가 처음부터 있었다(`infrastructure/drivers/vision.py` 의
`VisionDriver`). 다만 **포트 이름을 어디에서도 부르지 않아** 적합을 아무도 재지 않았고,
`evaluate` 시그니처가 갈라져도 조립 시점까지 조용했다. `TYPE_CHECKING` 아래에 적합 확인
함수를 두어 mypy 가 그 어긋남을 잡게 했다.

`IdGen` 은 어댑터가 정말 없었다. `infrastructure/runtime/id_gen.py` 의 `UuidIdGen` 을
만들고 `propose_write` 에 주입을 열었다. 그전에는 `uuid4()` 를 함수 안에서 직접 불러
승인 요청 id 를 테스트가 고정할 수 없었다.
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
    orphans: set[str] = set()
    for name in _declared_ports():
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
    assert "ApprovalGate" in ports, "실재하는 포트 하나조차 못 읽는다 - 파서가 깨졌다."

    orphans = _ports_without_an_infrastructure_reference()
    assert len(orphans) < len(ports), (
        "포트 전부가 어댑터 없음으로 잡힌다 - infrastructure 탐색이 깨졌다."
    )
    assert "StateRepository" not in orphans, (
        "`StateRepository` 는 Postgres 어댑터가 있는데 어댑터 없음으로 잡힌다 - 판정이 깨졌다."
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
       읽혔다. 실측하니 넷 다 다른 결정을 요구한다 - 도는 경로를 갈아 끼우는 것(8),
       기능 신설(5), 노무사 서명 대기(1), 소비자 미정(7). 사유가 있어야 다음 사람이
       **재조사 없이** 판단할 수 있다.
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

    ⚠️ 이 대조는 *"사유가 옳은가"* 까지는 못 본다. ④묶음(소비자 미정 9건)은 지목할 실물이
       없어 여기서 아무것도 검사되지 않는다 - 그 아홉은 **결정의 부재**가 사유이기 때문이다.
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


def test_the_adapterless_port_reasons_still_hold() -> None:
    """🚨 **정본 RED**: 포트 등재가 말한 구조가 아직 그대로여야 한다.

    🔴 실측 2026-09-05. `ApprovalGate` 사유는 *"`propose_write` 를 부르는 곳이 `src/` 안에
       0개이고 `test/` 하나뿐"* 이라고 적었는데 `test/` 는 **둘**이었다. 숫자 하나가 틀린
       것은 작지만, 그 숫자가 *"어댑터를 붙여도 지나는 요청 경로가 없다"* 는 판단의 근거라서
       아무도 세지 않으면 판단째로 낡는다.

    🔒 여기서 재는 것은 **구조**다. `propose_write` 에 `src/` 소비자가 생기면 그 순간
       *"지나는 경로가 없다"* 가 거짓이 되고, 이 포트는 어댑터를 붙일 수 있는 상태로
       바뀐다 - 등재를 다시 판단해야 한다는 신호다.

    ⚠️ 정의 파일(`tools/propose.py`) 자신은 세지 않는다. 정의는 소비가 아니다.
    """
    definition = _SRC / "application" / "tools" / "propose.py"
    assert definition.is_file(), (
        "`src/application/tools/propose.py` 가 사라졌다. `ApprovalGate` 등재의 전제가 통째로 "
        "바뀌었으므로 사유를 다시 쓰라."
    )

    consumers = sorted(
        path.relative_to(_ROOT).as_posix()
        for path in _SRC.rglob("*.py")
        if "__pycache__" not in path.parts
        and path != definition
        and "propose_write" in path.read_text(encoding="utf-8")
    )
    assert not consumers, (
        f"`propose_write` 에 `src/` 소비자가 생겼다: {consumers}. `ApprovalGate` 등재는 "
        "*'어댑터를 붙여도 지나는 요청 경로가 없다'* 를 근거로 삼고 있으므로 그 근거가 "
        "사라졌다 - 어댑터를 붙일지 다시 판단하라."
    )

    rival = _SRC / "infrastructure" / "api" / "product_approvals.py"
    assert rival.is_file(), (
        "`product_approvals.py` 가 없다. `ApprovalGate` 등재는 *'제품 승인 표면이 다른 "
        "시그니처로 이미 돌고 있다'* 를 근거로 둘을 합칠지 정해야 한다고 적었는데, 그 "
        "다른 표면이 사라졌다면 그 판단 자체가 성립하지 않는다."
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
