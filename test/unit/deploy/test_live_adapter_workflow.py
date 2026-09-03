"""라이브 어댑터 워크플로의 **모양**을 고정한다.

## 🔴 이 센서는 한 번 실명했다 (2026-08-19)

원래는 `source.index(...)` 로 **텍스트 위치**를 비교해 순서를 봤다. 잡을 둘로 나눈 뒤에도
그 단언은 그대로 통과했지만, 비교 대상이 **서로 다른 잡의 스텝**이 되어 아무것도 지키지
않게 됐다 — 다른 잡의 스텝 사이에는 순서 관계가 없다.

통과하는데 아무것도 검사하지 않는 센서가 가장 나쁘다. **YAML 구조로 읽고, 순서는 같은 잡
안에서만** 본다([[refactor-blinds-the-sensor]]).
"""

from pathlib import Path
from typing import Any

import yaml

WORKFLOW = Path(".github/workflows/live-adapter-checks.yml")


def _jobs() -> dict[str, Any]:
    return dict(yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))["jobs"])


def _step_index(job: dict[str, Any], needle: str) -> int:
    """`needle` 을 이름이나 run 명령에 담은 스텝의 인덱스. 없으면 -1."""
    for index, step in enumerate(job.get("steps", [])):
        haystack = f"{step.get('name', '')}\n{step.get('run', '')}"
        if needle in haystack:
            return index
    return -1


def test_the_pinned_actions_are_still_pinned_by_sha() -> None:
    source = WORKFLOW.read_text(encoding="utf-8")
    assert "actions/checkout@34e114876b0b11c390a56381ad16ebd13914f8d5" in source
    assert "astral-sh/setup-uv@d4b2f3b6ecc6e67c4457f6d3e41ec42d3d0fcb86" in source


def test_each_gate_precedes_its_own_step_inside_the_same_job() -> None:
    """🔒 게이트는 자기가 지키는 단계보다 **같은 잡 안에서** 앞서야 한다.

    ⚠️ 잡을 가로질러 비교하지 않는다 — 그것이 이 센서를 실명시켰던 실수다.
    """
    jobs = _jobs()

    # (잡, 게이트, 게이트가 지키는 단계)
    cases = (
        (
            "live-adapters",
            "Require model provider secrets",
            "scripts/checks/smoke_model_providers.py",
        ),
        ("live-data-plane", "Require live data-plane secrets", "Run env-gated live adapter checks"),
    )

    for job_name, gate, guarded in cases:
        assert job_name in jobs, f"{job_name} 잡이 사라졌다 — 아래 단언이 공허하다"
        job = jobs[job_name]
        gate_at = _step_index(job, gate)
        guarded_at = _step_index(job, guarded)

        assert gate_at >= 0, f"{job_name}: 게이트 '{gate}' 를 못 찾았다"
        assert guarded_at >= 0, f"{job_name}: 지켜야 할 단계 '{guarded}' 를 못 찾았다"
        assert gate_at < guarded_at, (
            f"{job_name}: 게이트가 자기 단계보다 뒤에 있다 — 시크릿 없이 실행된다"
        )


def test_the_provider_smoke_does_not_depend_on_data_plane_secrets() -> None:
    """🔴 **둘을 한 잡에 두면 영구적 빨강이 도는 검증을 가린다** (2026-08-19 실측).

    `SUPABASE_*`·`KP_*`·`LAW_OC` 는 호스팅 인프라 전까지 구조적으로 채울 수 없다
    (`KP_DATABASE_URL` 은 러너에서 도달 가능한 kp-db 를 요구하는데 지금은 개발 PC 의
    도커 컨테이너다). 한 잡이던 시절 provider 스모크는 **3일 넘게 실행 0회**였고, 잡이 늘
    빨개서 아무도 안을 안 봤다.

    이 단언은 provider 잡이 데이터플레인 시크릿을 **요구하지도 참조하지도** 않음을 지킨다.
    """
    jobs = _jobs()
    provider = jobs["live-adapters"]

    declared = set(provider.get("env", {}))
    data_plane_only = {"SUPABASE_URL", "SUPABASE_SERVICE_ROLE_KEY", "KP_DATABASE_URL", "LAW_OC"}
    leaked = declared & data_plane_only
    assert not leaked, (
        f"provider 잡이 데이터플레인 시크릿을 다시 들고 있다: {sorted(leaked)}. "
        "채울 수 없는 값이 게이트에 들어오면 도는 검증이 다시 가려진다."
    )

    # 🔒 양성 대조 — provider 잡이 정작 자기 키를 안 들고 있으면 위 단언이 공허하다.
    assert {"DEEPSEEK_API_KEY", "OPENAI_API_KEY"} <= declared, (
        f"provider 잡의 env 가 {sorted(declared)} 다 — 자기 키를 잃었다"
    )


def test_the_data_plane_job_still_exists_so_the_gap_is_not_silently_dropped() -> None:
    """🔒 분리가 **삭제**로 미끄러지지 않게 한다.

    빨간 잡을 없애는 것이 가장 쉬운 "해결" 이지만, 그러면 라이브 데이터플레인 검증이
    있었다는 사실 자체가 사라진다([[register-gaps-as-sensors]]).
    """
    jobs = _jobs()
    assert "live-data-plane" in jobs, (
        "데이터플레인 잡이 사라졌다. 호스팅 인프라가 생겨 실제로 도는 것이라면 이 단언을 "
        "갱신하라 — 빨갛다는 이유로 지운 것이라면 되돌려라."
    )
    job = jobs["live-data-plane"]
    assert _step_index(job, "test_corpus_ingest_live.py") >= 0, (
        "데이터플레인 잡이 실제 라이브 테스트를 더 이상 실행하지 않는다 — 껍데기만 남았다"
    )
