"""게이트가 열리면 **무엇이 살아나는가** — 지도 (PLAN_60 P7 · §1 T3).

## T3 가 요구하는 것

> 각 게이트에 대해 *"이것이 열리면 무엇이 자동으로 살아나는가"* 가 **센서로 등재**돼 있다.
> `assert callers == []` 형태 + 실패 메시지가 **다음 단계를 지목**한다.

🔒 **이 계획의 핵심 산출물이다.** 게이트가 열리는 날 *"그래서 뭘 해야 하지"* 를 사람
기억에 맡기면 6개월 뒤 그 지식은 없다. 공백을 **문서가 아니라 테스트로** 적는다.

## 이 파일이 하는 일 — 그리고 하지 않는 일

**한다**: 게이트마다 담당 센서가 ① 실재하고 ② 그 게이트를 실제로 언급하며 ③ 실패
메시지에 **다음 행동**이 적혀 있는지 본다.

**하지 않는다**: 센서가 옳은지 판단하지 않는다. 그건 각 센서의 몫이다. 여기가 막는 것은
**지도에 구멍이 나는 것** — 게이트는 있는데 그것이 열려도 아무도 모르는 상태다.

⚠️ 그래서 이 파일은 다른 센서들에 **기생**한다. 그 파일들이 이름을 바꾸거나 사라지면
여기가 먼저 빨개지고, 그것이 정확히 원하는 동작이다([[refactor-blinds-the-sensor]]:
로직을 옮기자 그것을 열거하던 센서가 실패 0건으로 조용히 좁아진 전례가 있다).
"""

from __future__ import annotations

import ast
from dataclasses import dataclass
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]

# 실패 메시지가 **다음 행동**을 말하고 있다는 신호. 하나라도 있으면 된다 —
# 문구를 못박으면 표현을 바꿀 때마다 관계없이 빨개진다.
_ACTION_WORDS = (
    "하라",
    "하세요",
    "한다면",
    "함께 할 일",
    "확인할 것",
    "다시 정하라",
    "지워라",
    "닫는다",
    "배선",
    "추가",
    # 🔴 처음엔 명령형만 넣었다가 LAB-01 센서를 **잘못 걸었다**. 그 파일은 *"노무 전문가가
    #    독립적으로 승인하고 Ed25519 서명을 남겨야 한다"* 라고 다음 할 일을 정확히 적고
    #    있었는데, 한국어에서 가장 흔한 그 형태를 목록이 몰랐던 것이다.
    #    ⚠️ 넓히면 검사가 공허해질 수 있어 **먼저 쟀다**: 이 목록에 걸리는 테스트 파일은
    #    733개 중 304개(41%)다 — 나머지 59%는 여전히 걸러진다. 아래 음성 대조가 그
    #    사실을 코드로 붙잡는다.
    "야 한다",
)


def _says_what_to_do(source: str) -> bool:
    """실패 메시지가 다음 행동을 말하고 있는가 — **하한선**이지 증명이 아니다.

    🔒 검사 본문을 함수로 뺀 이유: 대조군이 이 로직을 **복제**하면 대조가 아니다.
    복제본은 원본이 썩어도 계속 초록이다([[existence-check-is-not-correctness]]).
    """
    return any(word in source for word in _ACTION_WORDS)


@dataclass(frozen=True)
class Gate:
    """열릴 수 있는 것 하나와, 열리는 날 말해 줄 센서."""

    key: str
    """게이트 이름 — 사람이 부르는 말."""

    sensor: str
    """담당 센서 파일 (repo 상대경로)."""

    mentions: str
    """그 센서 안에 반드시 있어야 하는 식별자. **이름만의 연결**을 막는다."""

    wakes: str
    """열리면 무엇이 살아나는가 — 사람이 읽는 한 줄."""


GATES: tuple[Gate, ...] = (
    Gate(
        key="B1 · 결제 PG 벤더",
        sensor="test/readiness/test_prod_assembly.py",
        mentions="PAYMENT_GATEWAY_VENDOR",
        wakes="온보딩 결제 등록 → 구독 활성 → 유료 테넌트 경로 전체",
    ),
    Gate(
        key="B2 · 원격 샌드박스",
        sensor="test/readiness/test_external_absence_matrix.py",
        mentions="SANDBOX_CONTROL_ENDPOINT",
        wakes="`sandbox_execute` 도구 — 없으면 prod 조립 자체가 거부된다",
    ),
    Gate(
        key="MCP 검수 매니페스트",
        sensor="test/readiness/test_external_absence_matrix.py",
        mentions="MCP_MANIFEST_JSON",
        wakes="`mcp_search`·`mcp_notify` — 없으면 prod 조립 자체가 거부된다",
    ),
    Gate(
        key="트레이스 싱크 (Langfuse 운영 인스턴스)",
        sensor="test/readiness/test_external_absence_matrix.py",
        mentions="OTEL_EXPORTER_OTLP_ENDPOINT",
        wakes="관측 export — 부재는 조립을 죽이지 않고 readiness 가 보고한다",
    ),
    Gate(
        key="Langfuse 실험 스케줄러",
        sensor="test/harness/test_langfuse_boundary.py",
        mentions="LangfuseEvalRunner",
        wakes="백테스트/실험 실행 — 단, 승격 판정은 PLAN_11 이 계속 소유한다",
    ),
    Gate(
        key="리뷰 인입 어댑터 (A13)",
        sensor="test/harness/test_review_webhook_wiring.py",
        mentions="PostgresReviewWebhookService",
        wakes="외부 리뷰 플랫폼 인입 — ✅ 2026-08-29 배선 완료. 이제 되깨지는 것을 막는다",
    ),
    Gate(
        key="U6 · 카카오",
        sensor="test/harness/test_excluded_scope.py",
        mentions="KAKAO",
        wakes="알림톡 발송 경로 — **의도적으로 닫아 둔 것**이라 여는 것은 결정이다",
    ),
    Gate(
        key="U7 · 지원사업 자동 제출",
        sensor="test/harness/test_excluded_scope.py",
        mentions="commit_grant",
        wakes="승인함의 '정부에 제출' 카드 — **의도적으로 닫아 둔 것**",
    ),
    Gate(
        key="도너 미도달 모듈",
        sensor="test/harness/test_donor_reachability.py",
        mentions="INTENDED_UNREACHABLE",
        wakes="착지했지만 아직 호출자가 없는 모듈들 — 배선되면 목록에서 내린다",
    ),
    Gate(
        key="LAB-01 노무 전문가 서명",
        sensor="test/readiness/test_lab01_calc_accuracy_gate.py",
        mentions="lab01_calc_accuracy",
        wakes="급여 금액 공개 — 지금은 검수 전이라 금액을 가린다",
    ),
    Gate(
        key="배포 시크릿 값 주입 (Secret Manager)",
        sensor="test/unit/deploy/test_deploy_covers_prod_requirements.py",
        mentions="AT_REST_KEY",
        wakes=(
            "at-rest 암호화·직원 전화 해시·지도 검색·결제 쓰기 — 이름은 네 목록에 "
            "들어갔지만 **값은 사람이 Secret Manager 에 넣어야** 한다"
        ),
    ),
    Gate(
        key="추적된 시크릿 파일 폐기",
        sensor="test/security/test_no_secret_files_tracked.py",
        mentions="_KNOWN_TRACKED",
        wakes="배포 — 키 회전이 끝나야 한다. `git rm` 은 폐기가 아니다",
    ),
)


def _source(gate: Gate) -> str:
    path = _REPO_ROOT / gate.sensor
    assert path.exists(), f"{gate.key}: 담당 센서 `{gate.sensor}` 가 없다"
    return path.read_text(encoding="utf-8")


def test_the_map_is_not_empty() -> None:
    """🔒 양성 대조 — 지도가 비면 아래 루프가 **한 번도 돌지 않고** 통과한다."""
    assert len(GATES) >= 10, f"게이트를 {len(GATES)}개만 등재했다"
    assert len({gate.key for gate in GATES}) == len(GATES), "게이트 이름이 중복이다"


def test_every_gate_has_a_sensor_that_actually_mentions_it() -> None:
    """이름만의 연결을 막는다.

    ⚠️ 파일이 **있다**는 것과 그 파일이 **이 게이트를 본다**는 것은 다른 질문이다. 전자만
    확인하면 센서를 다른 것으로 갈아 끼워도 지도는 초록이다
    ([[existence-check-is-not-correctness]]).
    """
    broken: list[str] = []
    for gate in GATES:
        if gate.mentions not in _source(gate):
            broken.append(f"{gate.key} → `{gate.sensor}` 에 {gate.mentions!r} 가 없다")
    assert broken == [], "게이트와 센서의 연결이 끊겼다:\n  " + "\n  ".join(broken)


def test_every_sensor_is_a_real_test_module() -> None:
    """센서 파일에 테스트가 **하나도 없으면** 그것은 지도가 아니라 메모다."""
    empty: list[str] = []
    for gate in GATES:
        tree = ast.parse(_source(gate))
        tests = [
            node.name
            for node in ast.walk(tree)
            if isinstance(node, ast.FunctionDef) and node.name.startswith("test_")
        ]
        if not tests:
            empty.append(f"{gate.key} → `{gate.sensor}` 에 테스트 함수가 0개")
    assert empty == [], "센서에 테스트가 없다:\n  " + "\n  ".join(empty)


def test_every_sensor_says_what_to_do_next() -> None:
    """T3 의 요점 — 실패 메시지가 **다음 단계를 지목**한다.

    🔴 이것이 없으면 게이트가 열리는 날 테스트만 빨개지고, 사람은 *"이게 왜 빨갛지"* 만
    안다. 우리가 남기려는 것은 경보가 아니라 **다음 할 일**이다.
    """
    silent: list[str] = []
    for gate in GATES:
        if not _says_what_to_do(_source(gate)):
            silent.append(f"{gate.key} → `{gate.sensor}`")
    assert silent == [], (
        "센서가 실패해도 다음 할 일을 말하지 않는다:\n  "
        + "\n  ".join(silent)
        + f"\n(찾는 신호: {', '.join(_ACTION_WORDS)})\n"
        "그 센서의 단언에 **게이트가 열리는 날 무엇을 해야 하는지**를 한 줄 추가하라."
    )


def test_the_action_word_check_is_not_vacuous() -> None:
    """🔒 음성 대조 — 위 검사가 *"무엇이든 통과"* 가 아닌지.

    ⚠️ 목록을 넓힐 때마다 이 검사는 공허해질 위험을 진다. 단어 하나를 더할 때 *"이제
    아무거나 통과하지 않나"* 를 사람 판단에 맡기지 않고 **여기가 대신 묻는다**.

    🔒 대조군은 `_says_what_to_do` 를 **그대로 부른다**. 로직을 복제하면 원본이 썩어도
    대조는 초록이다.
    """
    assert not _says_what_to_do("assert x == y  # 값이 다르다"), (
        "다음 할 일이 없는 소스가 통과했다 — 목록이 너무 넓다"
    )
    assert _says_what_to_do("서명을 남겨야 한다")
    assert _says_what_to_do("`composition.py` 의 조건을 갱신하라")


def test_the_mention_check_would_catch_a_wrong_wiring() -> None:
    """🔒 음성 대조 — 위 검사가 *"무엇이든 통과"* 가 아닌지.

    지도를 일부러 어긋나게 만들어 걸리는지 본다. 이것이 없으면 `mentions` 를 빈 문자열로
    두는 것만으로 전 게이트가 통과한다(`"" in source` 는 항상 참이다).
    """
    # 🔴 처음엔 이 파일 자신을 가리키고 sentinel 을 리터럴로 적었다가 **자기 자신에
    #    걸렸다** — 문자열이 소스에 그대로 있으니 `not in` 이 거짓이다. 대조군이 자기를
    #    포함하면 그것은 대조가 아니다. 이제 sentinel 을 **조립해서** 만든다.
    sentinel = "없어야" + "_" + "하는" + "_" + "probe" + "_sentinel"
    wrong = Gate(
        key="probe",
        sensor="test/readiness/test_prod_assembly.py",
        mentions=sentinel,
        wakes="probe",
    )
    assert wrong.mentions not in (_REPO_ROOT / wrong.sensor).read_text(encoding="utf-8"), (
        "대조군 sentinel 이 실제 소스에 있다 — 다른 문자열을 골라라"
    )

    # 그리고 빈 `mentions` 는 애초에 등재될 수 없다.
    assert all(gate.mentions.strip() for gate in GATES), "`mentions` 가 빈 게이트가 있다"
    assert all(gate.wakes.strip() for gate in GATES), "`wakes` 가 빈 게이트가 있다"
