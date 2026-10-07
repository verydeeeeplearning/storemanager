"""알림 종류 → 채널 정책.

순수 도메인. 외부 의존 0.

🔴 **현재 상태: 카카오는 닫혀 있다** (결정 U6, 2026-08-27 · PLAN_60 P0.9).
`KAKAO_PILOT_TOPICS` 가 비어 있어 **어느 주제도 카카오로 나가지 않는다.** 아래 서술 중
`PLAN_37 §3` 파일럿에 관한 것은 **그때의 근거**이지 지금의 동작이 아니다 — 지우지 않는
이유는 되열 때 무엇을 함께 움직여야 하는지가 거기 적혀 있기 때문이다.

## 왜 여기 있나

`PLAN_37 §3`이 확정했던 파일럿 범위 — *"근무 알림 · 출퇴근 알림 · 업무 지시 알림만 카카오.
나머지는 인앱"* — 은 **비즈니스 규칙**이지 전송 기술이 아니다. 카카오 SDK를 바꾸거나
채널을 하나 더 붙여도 "사고 알림은 외부로 안 나간다"는 판단은 그대로 남아야 한다.
그 성질이 U6 에도 그대로 적용된다 — 범위를 접은 것은 **정책**이지 배선이 아니다.

## 🔒 이 파일이 없던 동안

규칙은 계획서에만 있었고 `src/`에는 0건이었다(감사 §5, 2026-08-17). 무해해 보였던 이유는
`KakaoNotifyDriver.send`가 `NotImplementedError`였기 때문이다 — 즉 **막고 있던 것은 정책이
아니라 미구현**이었다. 심사가 끝나 그 자리가 채워지면 어떤 알림이든 나갈 수 있었다.
사람 대기(채널·템플릿 심사) 뒤에 코드 대기가 숨어 있는 형태라, 심사 통과일이 곧 결함
노출일이 된다. 그래서 심사와 무관하게 먼저 만든다.

## 🔒 어휘를 새로 만들지 않았다

주제 이름은 `0081_notification_preferences.sql`의 `CHECK`와 `E5e` 수신 설정 화면이 이미
쓰는 것이다. 여기가 그 **정본**이고 API 모듈은 재수출한다 — 목록이 두 벌이 되면 한쪽만
늘어난 것을 아무도 못 본다.
"""

from __future__ import annotations

from src.domain.errors import DriverError

IN_APP_CHANNEL = "inapp"
KAKAO_CHANNEL = "kakao"

NOTIFICATION_CHANNELS: tuple[str, ...] = (IN_APP_CHANNEL, KAKAO_CHANNEL)
"""🔴 **이것은 "수신 설정" 어휘이지 "전송 수단" 어휘가 아니다.**

레포에 채널 이름이 두 벌 있고 둘은 다른 질문에 답한다:

| 어휘 | 값 | 무엇을 묻나 |
|---|---|---|
| 수신 설정(여기·`0081`·`E5e`) | `inapp` · `kakao` | 사용자가 **어느 갈래로 받을지** |
| 전송 수단(`InAppNotifyDriver`) | `web` · `app` · `magiclink` | 인앱 안에서 **어떻게 꽂을지** |

⚠️ 그래서 `channel_allowed(topic, "app")` 은 **False** 다 — 오류가 아니라 어휘가 다른 것이다.
이 정책은 위쪽 갈래만 판단한다. 아래쪽은 `InAppNotifyDriver.allowed_channels` 가 소유한다.
한 함수가 둘 다 답하게 만들면 *누구 것인가*와 *어떻게 보내는가*가 한 필드에 얽힌다 —
이 레포가 OKF 임베딩에서 정확히 그 형태로 한 번 막혔다.
"""

NOTIFICATION_TOPICS: tuple[str, ...] = (
    "schedule_published",  # 근무표가 확정됐다 (결정 D-E)
    "shift_reminder",  # 다음 근무 알림
    "attendance_decision",  # 근태 정정 승인·반려
    "incident_opened",  # 사고가 접수됐다
    "task_assigned",  # 업무지시
)
"""🔒 **DB CHECK(`0081`)와 같은 목록이다.** 어긋나면 화면이 고른 값이 저장에서 거부된다."""

KAKAO_PILOT_TOPICS: frozenset[str] = frozenset()
"""🔴 **비어 있다 — 결정 U6(2026-08-27)으로 카카오를 범위에서 뺐다** (PLAN_60 P0.9).

## 무엇이 바뀌었나

PLAN_37 §3은 넷을 열어 두었다 — `schedule_published` · `shift_reminder` ·
`attendance_decision` · `task_assigned`. U6이 그 파일럿 자체를 접었으므로 **어느 주제도
카카오로 나가지 못한다.**

🔒 **좁히는 것도 넓히는 것과 같은 무게로 적는다.** 이 상수를 비운 것은 버그 수정이 아니라
**범위 결정**이다. 되열려면 ① 사용자 결정이 뒤집히고 ② 알림톡 템플릿 심사가 끝나야 한다 —
둘 중 하나만으로 여기를 고치면, 하나는 *심사받지 않은 템플릿 발송*(채널 정지 사유),
다른 하나는 *결정에 없는 기능*이 된다.

⚠️ **막고 있는 것이 정책인지 미구현인지 헷갈리지 마라.** 이 파일이 생기기 전에는
`KakaoNotifyDriver.send`의 `NotImplementedError`가 막고 있었고, 그때 심사 통과일이 곧
결함 노출일이었다. 지금은 **정책이 먼저 막는다** — 실 send가 구현돼도 이 집합이 비어
있는 한 나가지 않는다. `test/unit/domain/test_notification_channel_policy.py`가 그것을 고정한다
(드라이버 쪽 `test/security/test_kakao_channel_policy.py`는 PLAN_70 Phase 2에서 지웠다).

🔒 상수·`KAKAO_CHANNEL`을 **지우지 않았다.** 드라이버(`KakaoNotifyDriver`)는 호출처가 없어
PLAN_70 Phase 2(2026-10-07)에서 지웠고, 이 정책이 그 기록을 이어 간다. 정책까지 지우면
*"카카오를 검토했고 닫았다"*가
*"카카오를 생각해 본 적 없다"*와 구별되지 않고, 되열 때 정책 없이 배선부터 되살아난다.
"""


def allowed_channels(topic: str) -> frozenset[str]:
    """`topic`이 나갈 수 있는 채널 집합.

    🔒 **모르는 주제는 인앱만이다.** 새 알림 종류가 생겼는데 이 파일을 안 고쳤다면 그것을
    외부로 내보내지 않는 쪽이 옳다 — 반대 방향으로 틀리면 심사 범위 밖 발송이 된다.
    """
    if topic in KAKAO_PILOT_TOPICS:
        return frozenset({IN_APP_CHANNEL, KAKAO_CHANNEL})
    return frozenset({IN_APP_CHANNEL})


def channel_allowed(topic: str, channel: str) -> bool:
    """`topic`을 `channel`로 보내도 되는가. 미승인 채널(sms·email…)은 전부 False."""
    return channel in allowed_channels(topic)


def require_channel_allowed(topic: str, channel: str) -> None:
    """위반이면 `DriverError`. 사유에 **주제와 채널을 둘 다** 적는다.

    로그 한 줄만 보고 "무엇을 어디로 보내려다 막혔는지" 알 수 있어야 한다. 둘 중 하나만
    적으면 발신 지점을 되짚는 데 시간이 든다.
    """
    if channel_allowed(topic, channel):
        return
    shown = topic or "(주제 없음)"
    # 🔴 사유가 **왜 비었는지**를 말해야 한다. 전에는 `PLAN_37 §3 파일럿 개방 = []` 였는데,
    #    빈 목록만 보면 *"설정이 빠졌나"* 로 읽힌다 — 그건 미설정처럼 보이는 결정이다.
    opened = sorted(KAKAO_PILOT_TOPICS)
    why = (
        f"카카오 개방 주제 = {opened}"
        if opened
        else "카카오는 결정 U6(2026-08-27)으로 범위에서 제외됐습니다 — 어느 주제도 나가지 않습니다"
    )
    raise DriverError(
        f"알림 채널 정책 거부: 주제 {shown!r} 는 {channel!r} 로 보낼 수 없습니다 ({why})"
    )
