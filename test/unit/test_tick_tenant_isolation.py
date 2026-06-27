"""감사 F-G 회귀: tick 테넌트 순회의 오류 격리.

한 테넌트의 예외가 나머지 테넌트 처리를 막지 않아야 하며(부분 실패 격리), 실패 테넌트는
errors로 표면화돼야 한다(silent skip 금지).
"""

from dataclasses import dataclass

from src.infrastructure.composition import _run_tenants


@dataclass
class _Report:
    advanced: tuple
    completed: tuple
    dispatched: int


def test_all_tenants_succeed_aggregates():
    def run_one(tid: str) -> _Report:
        return _Report(advanced=(f"r-{tid}",), completed=(f"r-{tid}",), dispatched=1)

    advanced, completed, dispatched, errors = _run_tenants(["a", "b", "c"], run_one)
    assert advanced == ["r-a", "r-b", "r-c"]
    assert completed == ["r-a", "r-b", "r-c"]
    assert dispatched == 3
    assert errors == []


def test_one_tenant_failure_does_not_stop_others():
    def run_one(tid: str) -> _Report:
        if tid == "b":
            raise RuntimeError("일시적 DB 오류")
        return _Report(advanced=(f"r-{tid}",), completed=(), dispatched=1)

    advanced, completed, dispatched, errors = _run_tenants(["a", "b", "c"], run_one)
    # b가 실패해도 a·c는 처리됨 — 한 테넌트 실패가 전체를 멈추지 않는다.
    assert advanced == ["r-a", "r-c"]
    assert dispatched == 2
    assert errors == ["b"]  # 실패 테넌트가 errors로 표면화(silent skip 아님)
