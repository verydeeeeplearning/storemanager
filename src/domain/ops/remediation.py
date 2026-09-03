"""자동 대응을 기동할지 판정한다 (PLAN_62 Phase 6 · `.infra` §12.5·W9).

## 🔴 이 판정은 "고칠 수 있는가" 가 아니라 "손대도 되는가" 다

자동 대응이 여는 것은 PR 하나지만, 그것을 여는 행위는 사람의 저장소에 쓰는 행위다.
그래서 여기서 묻는 것은 진단 가능성이 아니라 **권한과 상한**이다.

| 가드 | 왜 |
|---|---|
| 라벨 게이팅 | 사람이 `ops-auto` 를 붙이기 전에는 아무것도 하지 않는다 |
| 오탐 표시 | 사람이 `false-positive` 를 붙이면 즉시 멈춘다 |
| 시도 상한 | 상한이 없으면 실패하는 이슈 하나가 PR 을 무한히 연다 |
| 지문 검증 | 지문이 브랜치 이름이 되므로 검증하지 않으면 이름을 통해 무엇이든 주입된다 |

⚠️ **상한과 라벨을 처음부터 넣는다.** 나중에 붙이면 이미 스팸을 맞은 뒤다.

## 🔒 propose-only 는 여기서 강제되지 않는다

이 모듈은 *"기동할까"* 만 답한다. **머지·push 를 못 하는 것은 토큰 권한이 만든다**
(`.infra` §12.5). 산문이나 분기문으로 막으면 그 분기를 지우는 순간 권한이 열린다.
`test/unit/ops/test_remediation_authority.py` 가 워크플로 쪽에서 그것을 본다.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum

from src.domain.ops.repo_paths import TreePrefix, is_under_any, normalize_repo_path

#: 사람이 붙여야 자동 대응이 기동한다.
ENABLING_LABEL = "ops-auto"

#: 사람이 붙이면 즉시 멈춘다.
BLOCKING_LABEL = "false-positive"

#: 이슈당 시도 상한. 상한이 없으면 실패하는 이슈 하나가 PR 을 무한히 연다.
MAX_ATTEMPTS = 2

#: 브랜치 이름에 쓰는 지문 길이. Phase 5 의 지문은 16자리 hex 다.
BRANCH_FINGERPRINT_LENGTH = 12

_FINGERPRINT = re.compile(r"\A[0-9a-f]{16}\Z")


class RemediationVerdict(StrEnum):
    ATTEMPT = "attempt"
    NOT_ENABLED = "not_enabled"
    MARKED_FALSE_POSITIVE = "marked_false_positive"
    ATTEMPTS_EXHAUSTED = "attempts_exhausted"
    UNUSABLE_FINGERPRINT = "unusable_fingerprint"


@dataclass(frozen=True)
class RemediationDecision:
    """판정과 그 사유. 기동할 때만 브랜치 이름이 있다.

    🔒 사유를 enum 으로 돌려주는 이유는 로그가 이 넷을 **구별해야** 하기 때문이다.
    "기동하지 않았다" 한 문장으로 뭉치면 *라벨이 없어서*와 *상한에 걸려서*가 같은
    화면이 되고, 후자는 사람이 봐야 하는 신호다.
    """

    verdict: RemediationVerdict
    branch: str | None = None

    @property
    def should_attempt(self) -> bool:
        return self.verdict is RemediationVerdict.ATTEMPT


def branch_name(fingerprint: str) -> str:
    """지문에서 브랜치 이름을 만든다.

    🔴 호출 전에 `decide` 가 지문을 검증한다. 검증되지 않은 값으로 이 함수를 부르지 않는다.
    """
    return f"{ENABLING_LABEL}/{fingerprint[:BRANCH_FINGERPRINT_LENGTH]}"


def decide(
    *,
    labels: Iterable[str],
    attempts: int,
    fingerprint: str,
) -> RemediationDecision:
    """자동 대응을 기동할지 판정한다.

    ⚠️ 순서가 의미를 만든다. 오탐 표시를 라벨 게이팅보다 **먼저** 본다. 사람이 오탐이라고
    적었으면 다른 라벨이 무엇이든 멈춰야 한다.
    """
    present = {label.strip() for label in labels}

    if BLOCKING_LABEL in present:
        return RemediationDecision(RemediationVerdict.MARKED_FALSE_POSITIVE)
    if ENABLING_LABEL not in present:
        return RemediationDecision(RemediationVerdict.NOT_ENABLED)
    # 🔒 `>=` 다. `>` 로 쓰면 상한이 2일 때 세 번 돈다.
    if attempts >= MAX_ATTEMPTS:
        return RemediationDecision(RemediationVerdict.ATTEMPTS_EXHAUSTED)
    if not _FINGERPRINT.match(fingerprint):
        # 지문이 브랜치 이름이 된다. 검증하지 않으면 `../` 나 옵션처럼 생긴 문자열이
        # git 명령의 인자 자리에 들어간다.
        return RemediationDecision(RemediationVerdict.UNUSABLE_FINGERPRINT)

    return RemediationDecision(RemediationVerdict.ATTEMPT, branch=branch_name(fingerprint))


#: 자동 대응이 **쓸 수 있는** 트리. 허용 목록이지 차단 목록이 아니다.
#:
#: 🔴 차단 목록이었다면 새 최상위 디렉터리가 생길 때마다 아무도 그것을 막을지 묻지 않는다.
#: 허용 목록이면 새 디렉터리는 아무것도 안 해도 잠겨 있다.
WRITABLE_TREES: tuple[TreePrefix, ...] = (
    ("src",),
    ("test",),
)

#: 위 허용 트리 **안에서도** 잠그는 곳.
#:
#: 🔒 마이그레이션은 사람이 봐야 한다. 스키마 변경은 forward-only 경계에서 자동 롤백이
#: 불가능하므로, 자동 대응이 그것을 만들면 되돌릴 수 없는 제안이 리뷰 대기열에 올라온다.
WITHHELD_TREES: tuple[TreePrefix, ...] = (("src", "infrastructure", "persistence", "migrations"),)


def is_writable(path: str) -> bool:
    """자동 대응이 이 경로를 고쳐도 되는지 판정한다.

    ⚠️ 여기서 거부되는 것 중 특히 중요한 둘:

    - `.github/workflows/**` 은 게이트의 자기수정이다. 게이트를 무력화한 변경이 **자기
      자신을** 통과시켜 머지 후보가 된다(`.infra` §12.5 "검증자").
    - `.claude/` 와 `.codex/prompts/` 는 미러 불변식이 걸린 쌍이다. 한쪽만 고치면 harness
      센서가 CI 를 막는다. 자동 대응에 그 쌍을 맞추게 하는 것보다 손대지 못하게 하는 것이
      단순하고 안전하다.

    🔒 둘 다 **이름으로 막지 않는다.** 허용 트리가 `src`·`test` 뿐이라 이미 잠겨 있다.
    이름으로 막으면 목록에 없는 셋째 것이 생겼을 때 열린다.
    """
    candidate = normalize_repo_path(path)
    if candidate is None:
        return False
    if is_under_any(candidate, WITHHELD_TREES):
        return False
    return is_under_any(candidate, WRITABLE_TREES)


def refused_writes(paths: Iterable[str]) -> tuple[str, ...]:
    """쓰면 안 되는 경로만 골라 돌려준다. 비어 있으면 전부 허용된다.

    🔒 판정을 **경로별로** 돌려주는 이유는, 거부를 사람이 읽고 이해할 수 있어야 하기
    때문이다. "제안이 거부됐다" 한 문장이면 다음에 나오는 제안은 판정기를 끄는 것이다.
    """
    return tuple(path for path in paths if not is_writable(path))
