"""사용자가 **범위 밖으로 정한 것**을 사실로 고정한다 (PLAN_60 P0.1·P0.2).

## 왜 문서가 아니라 테스트인가

2026-08-27 결정 U6(카카오 제외)·U7(지원사업 자동 제출 제외)은 지금 **우연히 만족돼**
있다 — 카카오 실 send 가 미구현이고 `commit_grant` 가 어느 capability 에도 배정되지
않았다. 우연은 다음 커밋에 깨진다. 이 파일이 그것을 **의도**로 바꾼다.

🔒 이 레포는 정확히 이 자리에서 한 번 당했다(`[[red-gate-hides-defects]]` 세 번째):
   *"카카오 파일럿 범위가 코드에 0건인데 `NotImplementedError` 가 대신 막아 무해해
   보였다. 심사 통과일 = 결함 노출일."* 물어야 할 것은 *"무엇이 막고 있나"* 가 아니라
   **"그것이 없어져도 막히나"** 다.

## ⚠️ 이 파일이 하지 않는 것

**카카오 정책 자체는 아직 닫혀 있지 않다.** `KAKAO_PILOT_TOPICS` 가 네 주제를 열어 두고
있고, 그것을 비우는 것이 U6 의 진짜 구현이다. 다만 그 집합이 열려 있음을 단언하는
테스트가 10개 파일(그중 넷이 `test/security/`)이고 웹 표면 셋이 딸려 있어 **P0 의 크기가
아니다** — PLAN_60 이 별도 작업으로 등재한다.

그래서 여기서는 *"정책이 닫혔다"* 가 아니라 **"발송 경로가 없다"** 를 잰다. 둘은 다른
문장이고, 섞으면 아직 안 한 일을 한 것으로 읽게 된다.
"""

from __future__ import annotations

import inspect

import pytest
from src.domain.interfaces.ports import ActionRiskTier
from src.domain.services.capability_catalog import CAPABILITY_CATALOG
from src.infrastructure.drivers import notify as notify_drivers
from src.infrastructure.kernel.policy_hook import TOOL_SPECS

# ── U6: 카카오 ──────────────────────────────────────────────────────────────

_KAKAO_SEND_ENTRYPOINTS = ("kakao_alimtalk_send",)
"""카카오로 **나가는** 함수. 늘어나면 이 목록도 늘려야 하고, 그때 U6 을 다시 본다."""


def test_no_kakao_send_path_is_implemented() -> None:
    """카카오 발송 진입점이 전부 미구현이다 (U6).

    🥇 **호출 가능성이 아니라 실제 호출로 잰다.** `NotImplementedError` 를 던지는지는
    소스를 읽어서가 아니라 **불러 봐서** 확인한다 — 주석·docstring 에 그 단어가 있어도
    본문은 다를 수 있다(`[[grep-shaped-conclusions]]` 다섯째: 설명은 대상 안에 산다).
    """
    for name in _KAKAO_SEND_ENTRYPOINTS:
        fn = getattr(notify_drivers, name, None)
        assert fn is not None, f"{name} 이 사라졌다 — 이 센서가 무엇을 지키는지 다시 정하라"
        with pytest.raises(NotImplementedError):
            fn(topic="schedule_published", message={}, channel="kakao")


def test_kakao_guard_stands_before_the_raise() -> None:
    """정책 확인이 `raise` **앞**에 있다.

    🔒 뒤에 두면 *"가드가 있다"* 로 읽히지만 실제로는 미구현이 막는 것이고, 구현되는 날
    가드는 한 번도 안 돈 채 통과한다. `[[red-gate-hides-defects]]` 가 이 레포에서 배운
    처방이 정확히 *"가드는 raise 앞에 두고 순서를 뮤테이션으로 확인"* 이었다.

    ⚠️ 여기서는 소스 순서로 잰다 — 미구현이라 실행으로는 가드 통과 여부를 못 본다.
    """
    src = inspect.getsource(notify_drivers)
    guard = src.find("require_channel_allowed(_message_topic(message), channel)")
    assert guard != -1, "정책 가드 호출이 사라졌다"
    raise_at = src.find("Phase 2 — 카카오 알림톡 실 send", guard)
    assert raise_at != -1, "가드 뒤의 미구현 raise 를 못 찾았다 — 구조가 바뀌었다"
    assert guard < raise_at, "가드가 raise 뒤로 갔다 — 구현되는 날 가드가 안 돈다"


# ── U7: 지원사업 자동 제출 ──────────────────────────────────────────────────


def test_commit_grant_is_assigned_to_no_capability() -> None:
    """`commit_grant` 를 쥐는 capability 가 없다 (U7).

    지원사업 **기능은 유지**한다 — 공고 조회·매칭·서류 초안까지 에이전트가 만든다.
    정부에 내는 마지막 한 걸음만 사람이 누른다
    (`POST /v1/grants/dossiers/{case_id}/manual-submission`).

    🔒 이 도구를 어느 capability 에 넣으면 **승인함에 "정부에 제출" 카드가 뜬다.**
    승인이 붙어 있어도 그 카드가 존재하는 것 자체가 제품 결정이고, U7 이 그것을 아니라고
    정했다. 되살리려면 이 테스트를 지우는 것이 아니라 **결정을 다시 받아라.**
    """
    assert "commit_grant" in TOOL_SPECS, "도구 선언이 사라졌다 — 이 센서를 다시 정하라"

    holders = sorted(
        cid for cid, cap in CAPABILITY_CATALOG.items() if "commit_grant" in cap.tool_names
    )
    assert holders == [], (
        f"`commit_grant`(정부 지원사업 자동 제출)가 {holders} 에 배정됐다. "
        "U7(2026-08-27)은 자동 제출을 범위 밖으로 정했다 — 사람이 manual-submission 으로 낸다."
    )


def test_the_catalog_actually_assigns_tools_positive_control() -> None:
    """🔒 **양성 대조** — 위 검사가 공허하지 않은가.

    `tool_names` 를 아무도 채우지 않는다면 `commit_grant` 가 없는 것은 당연하고 그
    단언은 아무것도 지키지 않는다(`[[register-gaps-as-sensors]]`: 열거 0건이면 전부 공허).
    """
    assigned = {t for cap in CAPABILITY_CATALOG.values() for t in cap.tool_names}
    assert len(assigned) >= 10, f"카탈로그가 도구를 {len(assigned)}개만 배정한다 — 대조가 약하다"

    # 🔴 **이름을 박지 않는다** (정정 2026-08-28). 처음엔 `"agent_execute" in assigned` 로
    #    적었는데, 그 도구를 `exe01` 에 넣은 것이 **다른 세션의 미커밋 변경**이라 내
    #    기계에서만 초록이었다 — CI 에서 빨갰다(`[[ambient-state-makes-local-green-lie]]`:
    #    통과가 코드가 아니라 **기계에 대한 진술**이 된다).
    # 🥇 그래서 특정 이름이 아니라 **계약에서 파생**한다: `commit_grant` 와 **같은 등급**
    #    (commit · R3)의 도구가 실제로 배정돼 있는가. 하나도 없다면 `commit_grant` 의 부재는
    #    결정이 아니라 *"그 등급을 아무도 안 쓴다"* 이고, 위 단언이 공허해진다.
    same_tier = {
        name
        for name, spec in TOOL_SPECS.items()
        if spec.category == "commit" and spec.action_risk_tier is ActionRiskTier.R3
    }
    assert same_tier, "commit·R3 등급 도구가 하나도 선언되지 않았다 — 이 센서를 다시 정하라"
    assert same_tier & assigned, (
        f"commit·R3 도구({sorted(same_tier)})가 **하나도** 배정돼 있지 않다. "
        "그렇다면 `commit_grant` 의 부재는 U7 결정이 아니라 그 등급 자체가 안 쓰이는 것이고, "
        "위 검사는 아무것도 지키지 못한다."
    )


def test_grant_manual_submission_is_the_human_path() -> None:
    """사람이 내는 경로가 **실재**한다 (U7 의 전제).

    ⚠️ 자동 제출을 뺐는데 사람 경로도 없으면 지원사업 기능이 끝나지 않는다. U7 은
    *"사람이 낸다"* 이지 *"아무도 안 낸다"* 가 아니다.
    """
    from src.infrastructure.api import grants

    src = inspect.getsource(grants)
    assert '"/v1/grants/dossiers/{case_id}/manual-submission"' in src, (
        "사람이 제출하는 라우트가 사라졌다 — U7 의 전제가 깨졌다"
    )
