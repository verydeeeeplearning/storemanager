"""Notify driver contract.

PLAN: PLAN_02 Phase 5
GREEN: InAppNotifyDriver — 정상 전달, 실패 시 fallback queue 적재, opt-out 존중.
Phase 2 stub(kakao/pos)은 NotImplementedError로 계약 경계만 유지.
"""
import pytest
from src.infrastructure.drivers.notify import (
    InAppNotifyDriver,
    kakao_alimtalk_send,
    pos_fetch,
)


def test_notify_send_uses_outbox_fallback_and_opt_out_policy():
    delivered: list[tuple] = []
    driver = InAppNotifyDriver(deliver=lambda t, m, c: delivered.append((t, m, c)))

    # 정상 전달.
    r = driver.send({"id": "u1"}, {"text": "안녕"}, "app")
    assert r.status == "delivered"
    assert r.target_id == "u1"
    assert len(delivered) == 1

    # opt-out 사용자 → 전달하지 않음.
    driver.opt_out.add("u2")
    r2 = driver.send({"id": "u2"}, {"text": "x"}, "app")
    assert r2.status == "skipped_opt_out"
    assert len(delivered) == 1  # 추가 전달 없음

    # 전달 실패 → fallback queue 적재(유실 방지).
    def boom(_t: object, _m: object, _c: str) -> None:
        raise RuntimeError("channel down")

    failing = InAppNotifyDriver(deliver=boom)
    r3 = failing.send({"id": "u3"}, {"text": "y"}, "web")
    assert r3.status == "queued"
    assert len(failing.fallback_queue) == 1
    assert failing.fallback_queue[0]["target_id"] == "u3"


def test_phase2_stubs_raise_not_implemented():
    with pytest.raises(NotImplementedError):
        kakao_alimtalk_send({"id": "u1"}, {"text": "x"}, "kakao")
    with pytest.raises(NotImplementedError):
        pos_fetch(store_id="s1")
