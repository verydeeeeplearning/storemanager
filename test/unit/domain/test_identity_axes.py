"""신원 3축 — 누가·무엇이 돌고 있는가·이번 호출 (PLAN_46 Phase 7.1, H-5=D).

**문제.** `RuntimeIdentity`는 20개 필드가 **전부 필수**인 평평한 묶음이다. 그런데 그
필드들은 성격이 셋으로 갈린다:

| 축 | 묻는 것 | 예 |
|---|---|---|
| `CallerIdentity` | **누가** 부르는가 | tenant/actor/role/auth_type |
| `ExecutionPin` | **무엇이** 돌고 있는가 | graph/prompt/agent/policy 버전, 이미지 digest |
| `InvocationRef` | **이번 한 번**의 호출 | run/trace/event/idempotency |

그래프 실행이 아닌 호출(인입 워커·MCP 도구·배치)은 caller와 invocation은 진짜인데
**graph pin이 없다**. 그런데 전부 필수라, 없는 것을 **지어내야** 통과한다.

실제로 그랬다 — `composition._ingest_identity`가 `graph_version="g1"`·
`prompt_version="p1"`·`agent_version="a1"`을 발명하고 있었다(2026-08-15 실측).
이것이 거짓 권위다: 값이 있으니 게이트는 "핀이 있다"고 읽는다.

**해법은 필드를 없애는 게 아니라 없음을 말하게 하는 것이다.** `UNPINNED_NO_GRAPH`는
"그래프 실행이 아니다"라고 **자기 서술**한다. `"g1"`은 그 말을 못 한다.
"""

from __future__ import annotations

from dataclasses import is_dataclass

import pytest
from src.domain.interfaces import ports

from test.builders import make_run_context


def _identity():
    return make_run_context().identity


def test_the_three_axes_exist_as_contracts() -> None:
    """🔒 세 축은 계약이다 — 주석이 아니라 타입."""
    for name in ("CallerIdentity", "ExecutionPin", "InvocationRef"):
        assert hasattr(ports, name), f"{name}이 포트 표면에 없습니다"
        assert is_dataclass(getattr(ports, name)), f"{name}은 dataclass여야 합니다"


def test_each_axis_carries_exactly_its_own_fields() -> None:
    """🔒 축의 경계가 흐려지면 분할의 의미가 사라진다.

    `actor_id`가 `InvocationRef`에 있으면 "누가"와 "이번 호출"이 다시 섞인다.
    """
    assert {f.name for f in ports.CallerIdentity.__dataclass_fields__.values()} == {
        "tenant_id",
        "store_id",
        "actor_id",
        "actor_role",
        "auth_type",
        "caller_actor_id",
        "authority_context",
    }
    assert {f.name for f in ports.ExecutionPin.__dataclass_fields__.values()} == {
        "graph_version",
        "executable_digest",
        "prompt_version",
        "agent_version",
        "model_name",
        "tool_registry_version",
        "model_policy_version",
        "policy_version",
        "okf_commit_sha",
        "ruleset_version",
    }
    assert {f.name for f in ports.InvocationRef.__dataclass_fields__.values()} == {
        "session_id",
        "thread_id",
        "run_id",
        "trace_id",
        "event_id",
        "idempotency_key",
    }


def test_runtime_identity_projects_onto_all_three_axes_without_loss() -> None:
    """🔑 이름은 유지하고 **뷰**로 나눈다.

    세 조각을 따로 들고 다니게 하면 "어느 조각을 안 넘겼더라"라는 새 실수 모드가
    생긴다. 저장 형태는 그대로 두고 읽는 방법만 준다 — 직렬화 왕복도 안 깨진다.
    """
    identity = _identity()
    covered = (
        set(ports.CallerIdentity.__dataclass_fields__)
        | set(ports.ExecutionPin.__dataclass_fields__)
        | set(ports.InvocationRef.__dataclass_fields__)
    )
    assert covered == set(ports.RuntimeIdentity.__dataclass_fields__), (
        "세 축의 합집합이 RuntimeIdentity와 다릅니다 — 필드가 새로 생겼거나 축에서 누락됐습니다"
    )
    for axis in (identity.caller, identity.pin, identity.invocation):
        for name in axis.__dataclass_fields__:
            assert getattr(axis, name) == getattr(identity, name), (
                f"{name}이 축 뷰와 원본에서 다릅니다"
            )


def test_serialization_round_trip_survives_the_split() -> None:
    """🔒 저장 형태는 **평평한 채로** 남는다.

    `run_state_store`가 `RuntimeIdentity(**raw)`로 복원한다. 중첩으로 바꿨다면
    저장된 run이 전부 복원 불가가 된다 — 분할의 대가로 치를 값이 아니다.
    """
    identity = _identity()
    raw = {name: getattr(identity, name) for name in ports.RuntimeIdentity.__dataclass_fields__}
    assert ports.RuntimeIdentity(**raw) == identity


def test_a_graph_pin_can_say_it_is_absent_instead_of_inventing_one() -> None:
    """🚨 그래프가 없으면 **없다고 말한다**. 지어내지 않는다.

    이것이 Phase 7의 핵심이다. `"g1"`은 게이트에게 "핀이 있다"로 읽히고,
    `UNPINNED_NO_GRAPH`는 "그래프 실행이 아니다"로 읽힌다.
    """
    assert hasattr(ports, "UNPINNED_NO_GRAPH")
    identity = _identity()
    assert identity.pin.is_graph_pinned, "정상 run은 그래프에 핀돼 있어야 합니다"

    from dataclasses import replace

    unpinned = replace(
        identity,
        graph_version=ports.UNPINNED_NO_GRAPH,
        prompt_version=ports.UNPINNED_NO_GRAPH,
        agent_version=ports.UNPINNED_NO_GRAPH,
    )
    assert not unpinned.pin.is_graph_pinned, "핀 부재가 선언됐는데 핀됐다고 읽힙니다"


@pytest.mark.security
def test_the_image_digest_is_never_unpinnable() -> None:
    """🔒 이미지 digest는 **항상 진짜여야 한다** — 그래프 핀과 성격이 다르다.

    `current_executable_digest()`는 실행 중인 이미지에서 언제나 얻어진다. 즉 "없을 수
    없는 값"이라 부재를 허용할 이유가 없고, 허용하면 어떤 코드가 돌았는지 기계적으로
    검증할 방법이 사라진다. 그래프 버전은 없을 수 있지만 digest는 아니다.
    """
    from dataclasses import replace

    with pytest.raises(ValueError, match="executable_digest"):
        replace(_identity(), executable_digest=ports.UNPINNED_NO_GRAPH)


@pytest.mark.security
def test_production_composition_never_invents_a_graph_pin() -> None:
    """🚨 composition root가 없는 핀을 **발명하지 않는다**.

    `_ingest_identity`는 인입 워커용이라 그래프가 없다. 그런데 20개 필드가 전부 필수라
    `"g1"`·`"p1"`·`"a1"`을 지어내고 있었다 — 게이트는 그것을 진짜 핀으로 읽는다.
    """
    from src.infrastructure.composition import _ingest_identity

    identity = _ingest_identity("job-1")
    assert not identity.pin.is_graph_pinned, (
        "인입 워커 신원이 그래프에 핀돼 있다고 주장합니다 — 그래프 실행이 아닙니다."
    )
    for name in ("graph_version", "prompt_version", "agent_version"):
        assert getattr(identity, name) == ports.UNPINNED_NO_GRAPH, (
            f"{name}이 지어낸 값입니다: {getattr(identity, name)!r}. "
            "없는 것은 없다고 말해야 게이트가 구분할 수 있습니다."
        )
