"""자동 대응 실행체가 제안을 거부하는 지점 (PLAN_62 Phase 6 · `.infra` W9).

## 🔴 도메인 함수가 옳은 것과 스크립트가 그것을 옳게 쓰는 것은 다른 문장이다

`refused_writes` 는 `test_remediation_authority.py` 가 덮는다. 그런데 그 함수가 옳아도
스크립트가 **결과를 무시하거나 일부만 적용하면** 아무 소용이 없다. 이 파일은 이음매의
반대쪽, 즉 실행체가 실제로 멈추는지를 본다.

## 🔴 거부는 전부 아니면 전무다

⚠️ 허용된 경로 하나와 거부된 경로 하나가 함께 오면 **둘 다 적지 않는다.** 부분 적용은
모델이 의도한 것의 일부만 남기므로, 통과하는 코드도 의도한 코드도 아닌 것이 PR 에
올라간다. 그리고 그 PR 은 사람이 리뷰할 때 완결된 제안처럼 보인다.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from typing import Any

import pytest

_SCRIPT = Path("scripts/ops/propose_fix.py")


def _load() -> Any:
    """스크립트를 모듈로 읽어 온다.

    ⚠️ `sys.modules` 에 먼저 등록해야 한다. 등록하지 않으면 모듈 안의 `@dataclass` 가
    `cls.__module__` 로 자기 모듈을 찾다가 `None` 을 만나 죽는다(실측).
    """
    spec = importlib.util.spec_from_file_location("storeos_propose_fix", _SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


propose_fix = _load()


def _edit(path: str, content: str = "x") -> dict[str, str]:
    return {"path": path, "content": content}


def test_an_allowed_proposal_passes() -> None:
    edits = propose_fix.validate({"edits": [_edit("src/domain/ops/defect.py")]})
    assert edits == (("src/domain/ops/defect.py", "x"),)


def test_one_refused_path_refuses_the_whole_proposal() -> None:
    """🔴 부분 적용은 통과하는 코드도 의도한 코드도 아닌 것을 남긴다."""
    with pytest.raises(propose_fix.ProposalRefused) as caught:
        propose_fix.validate(
            {
                "edits": [
                    _edit("src/domain/ops/defect.py"),
                    _edit(".github/workflows/backend-tests.yml"),
                ]
            }
        )
    # 🔒 거부 사유가 **어느 경로 때문인지** 말해야 한다. 말하지 않으면 다음 제안은
    #    판정기를 끄는 것이다.
    assert ".github/workflows/backend-tests.yml" in str(caught.value)


def test_the_gate_files_are_refused() -> None:
    """⚠️ 게이트를 무력화한 변경이 **자기 자신을** 통과시키는 것이 최악의 경로다."""
    for path in (
        ".github/workflows/backend-tests.yml",
        ".github/workflows/ops-remediation.yml",
        "src/infrastructure/persistence/migrations/0098_x.sql",
    ):
        with pytest.raises(propose_fix.ProposalRefused):
            propose_fix.validate({"edits": [_edit(path)]})


def test_too_many_edits_are_refused() -> None:
    """사람이 볼 수 없는 크기의 PR 은 리뷰가 아니라 통과 의식이 된다."""
    too_many = [_edit(f"src/a{i}.py") for i in range(propose_fix.MAX_EDITS + 1)]
    with pytest.raises(propose_fix.ProposalRefused):
        propose_fix.validate({"edits": too_many})


def test_an_oversized_file_is_refused() -> None:
    """🔴 상한을 넘은 내용은 **잘렸을 가능성**이 있다.

    잘린 파일을 적으면 문법이 깨진 채 커밋되고, 그 실패는 모델의 판단이 아니라 전송의
    사고다. 둘을 구별할 수 없으므로 거부한다.
    """
    huge = "x" * (propose_fix.MAX_EDIT_BYTES + 1)
    with pytest.raises(propose_fix.ProposalRefused):
        propose_fix.validate({"edits": [_edit("src/a.py", huge)]})


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"edits": "not-a-list"},
        {"edits": [{"path": "src/a.py"}]},
        {"edits": [{"content": "x"}]},
        {"edits": ["src/a.py"]},
        {"edits": [{"path": 1, "content": "x"}]},
    ],
)
def test_a_malformed_response_is_refused(payload: dict[str, Any]) -> None:
    """⚠️ 모양이 틀린 응답을 관대하게 읽으면 **빈 제안이 성공으로 보인다.**"""
    with pytest.raises(propose_fix.ProposalRefused):
        propose_fix.validate(payload)


def test_an_empty_edit_list_is_allowed() -> None:
    """고칠 것을 못 찾은 것은 실패가 아니다. 워크플로가 PR 을 열지 않고 끝낸다."""
    assert propose_fix.validate({"edits": []}) == ()


def test_the_model_provider_is_not_hardcoded(monkeypatch: pytest.MonkeyPatch) -> None:
    """🔴 기본값을 박으면 그것이 **아무도 내린 적 없는 결정**이 된다.

    `.infra` D-007 과 D62-07 은 propose-only 만 정했고 어느 모델을 쓸지는 정하지 않았다.
    그래서 셋 다 없으면 죽어야 하고, 죽을 때 **무엇이 없는지 이름을 대야** 한다.

    ⚠️ env 를 명시적으로 지운다. 지우지 않으면 이 테스트는 **돌리는 사람의 셸 상태**에
    답하게 되고, 설정을 가진 개발자에게만 빨개진다.
    """
    for name in (
        "OPS_REMEDIATION_API_KEY",
        "OPS_REMEDIATION_API_BASE",
        "OPS_REMEDIATION_MODEL",
    ):
        monkeypatch.delenv(name, raising=False)

    with pytest.raises(propose_fix.ProposalRefused) as caught:
        propose_fix.load_config()
    message = str(caught.value)
    for name in (
        "OPS_REMEDIATION_API_KEY",
        "OPS_REMEDIATION_API_BASE",
        "OPS_REMEDIATION_MODEL",
    ):
        assert name in message, f"{name} 이 없다는 것을 말하지 않는다"
