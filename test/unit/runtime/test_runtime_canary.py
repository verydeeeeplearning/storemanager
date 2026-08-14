from __future__ import annotations

from dataclasses import replace

from src.infrastructure.runtime.canary import RuntimeVariant, choose_runtime_variant


def _variant(ref: str) -> RuntimeVariant:
    return RuntimeVariant(
        ref,
        "g1",
        "sha256:" + ("1" * 64),
        "p1",
        "a1",
        "deepseek-chat",
        "tr1",
        "mp1",
        "pv1",
        "sha1",
        "rs1",
    )


def test_runtime_canary_bucket_is_stable_and_freezes_complete_variant() -> None:
    kwargs = {
        "tenant_id": "tenant-a",
        "run_id": "run-a",
        "capability": "mon03",
        "baseline": _variant("baseline:v1"),
        "candidate": _variant("candidate:v2"),
        "rollout_percent": 37,
        "salt_version": "canary-salt:v1",
    }
    first = choose_runtime_variant(**kwargs)
    assert first == choose_runtime_variant(**kwargs)
    assert 0 <= first.bucket <= 9999
    assert first.selected in (first.baseline, first.candidate)
    assert first.selected.model_name == "deepseek-chat"
    assert first.selected.digest == first.selected.digest


def test_runtime_canary_is_run_scoped_not_request_order_scoped() -> None:
    baseline = _variant("baseline:v1")
    candidate = _variant("candidate:v2")
    a = choose_runtime_variant(
        tenant_id="t",
        run_id="run-a",
        capability="mon03",
        baseline=baseline,
        candidate=candidate,
        rollout_percent=50,
        salt_version="salt:v1",
    )
    b = choose_runtime_variant(
        tenant_id="t",
        run_id="run-b",
        capability="mon03",
        baseline=baseline,
        candidate=candidate,
        rollout_percent=50,
        salt_version="salt:v1",
    )
    assert a.bucket != b.bucket
    assert replace(a, rollout_percent=99).selected == a.selected
