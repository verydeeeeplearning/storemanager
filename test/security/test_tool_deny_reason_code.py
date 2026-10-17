"""도구 호출이 거부된 이유가 닫힌 코드로 남는가 (PLAN71 R0 S1).

## 무엇을 고정하나

R-1 실행에서 `max_tool_calls: 8`에 걸린 run이 `policy_denied`로 끝났지만, 어떤 거부였는지는
trace에도 감사 기록에도 없었다. 거부 문장(`reason`)은 사람이 읽는 영어 문장이라 집계할 수
없고, 일부는 도구 이름 같은 값을 담는다. 그래서 문장과 별도로 **닫힌 어휘의 코드**를 싣는다.

| 경로 | 코드가 보이는 곳 |
|---|---|
| 게이트웨이 거부 | `ToolDecision.reason_code`, 감사 이벤트 `reason_code` |
| 영속 감사 | `audit_log.diff_ref`의 `reason_code` |
| 실행 경계 | `ToolPolicyViolation.reason_code` |
| trace | `guardrail.block`의 `termination_reason` |
| run 실패 로그 | `ToolPolicyDenied.reason_code` → `_safe_failure_detail` |

🔒 코드는 **운영자가 쓴 상수**만 허용한다. 모델이 준 값이나 예외 문장을 코드로 올리지 않는다.
"""

from __future__ import annotations

import ast
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest
from src.domain.errors import PermissionDenied, ToolPolicyDenied
from src.domain.interfaces.ports import ActionRiskTier, ToolResult
from src.domain.interfaces.ports.tool_execution import TOOL_DENY_REASON_CODES
from src.infrastructure.kernel import policy_hook
from src.infrastructure.kernel.policy_hook import (
    PolicyBoundExecutor,
    StaticToolPolicyGateway,
    ToolPolicyViolation,
)
from src.infrastructure.kernel.tool_audit_sink import RepositoryToolAuditSink
from src.infrastructure.observability.tracing_tools import TracingToolExecutor
from src.infrastructure.runtime.tick import _safe_failure_detail, classify_run_failure

from test.builders import make_identity, make_policy, make_tool_call

pytestmark = [pytest.mark.security]

_CODE_PATTERN = re.compile(r"[a-z][a-z0-9_.-]{0,63}")
_POLICY_HOOK = Path(policy_hook.__file__)


class _Quota:
    def __init__(self, *, admit: bool = True, boom: Exception | None = None) -> None:
        self._admit, self._boom = admit, boom

    def admit(self, call: Any, *, per_run_limit: int, tenant_daily_limit: int) -> bool:
        if self._boom is not None:
            raise self._boom
        return self._admit


class _Sink:
    def __init__(self) -> None:
        self.entries: list[Mapping[str, str]] = []

    def record(self, entry: Mapping[str, str]) -> None:
        self.entries.append(entry)


def _read_call(**kw: Any):
    return make_tool_call("state_query", category="read", tier=ActionRiskTier.R0, **kw)


def _read_policy(**kw: Any):
    return make_policy(allowed_tools={"state_query": "R0"}, **kw)


def _denied(gateway: StaticToolPolicyGateway, call, policy):
    decision = gateway.authorize(call, policy)
    assert decision.kind == "DENY"
    return decision


# ── 게이트웨이: 거부 장소마다 고정된 코드 ─────────────────────────────────────────────


def test_quota_exceeded_carries_its_own_code():
    gateway = StaticToolPolicyGateway(quota=_Quota(admit=False))
    decision = _denied(gateway, _read_call(), _read_policy(autonomy_limits={"max_tool_calls": 8}))
    assert decision.reason_code == "tool_quota_exceeded"


def test_quota_enforcer_failure_is_distinguished_from_exhaustion():
    gateway = StaticToolPolicyGateway(quota=_Quota(boom=RuntimeError("db down")))
    decision = _denied(gateway, _read_call(), _read_policy(autonomy_limits={"max_tool_calls": 8}))
    assert decision.reason_code == "quota_admission_failed"


def test_missing_quota_enforcer_is_distinguished():
    decision = _denied(
        StaticToolPolicyGateway(),
        _read_call(),
        _read_policy(autonomy_limits={"max_tool_calls": 8}),
    )
    assert decision.reason_code == "quota_unavailable"


def test_tool_outside_the_allowlist():
    decision = _denied(StaticToolPolicyGateway(), _read_call(), make_policy(allowed_tools={}))
    assert decision.reason_code == "tool_not_allowlisted"


def test_tool_without_a_registered_spec():
    call = make_tool_call("custom_tool", category="domain", tier=ActionRiskTier.R2)
    decision = _denied(
        StaticToolPolicyGateway(), call, make_policy(allowed_tools={"custom_tool": "R2"})
    )
    assert decision.reason_code == "tool_unregistered"


def test_category_mismatch():
    call = make_tool_call("propose_manual", category="read", tier=ActionRiskTier.R2)
    decision = _denied(
        StaticToolPolicyGateway(), call, make_policy(allowed_tools={"propose_manual": "R2"})
    )
    assert decision.reason_code == "category_mismatch"


def test_forbidden_by_the_tenant_delegation_policy():
    policy = _read_policy(forbidden_actions=("state_query",))
    assert _denied(StaticToolPolicyGateway(), _read_call(), policy).reason_code == (
        "forbidden_by_delegation"
    )


def test_tenant_mismatch():
    policy = _read_policy(tenant_id="other-tenant")
    assert _denied(StaticToolPolicyGateway(), _read_call(), policy).reason_code == (
        "tenant_mismatch"
    )


def test_policy_version_mismatch():
    policy = _read_policy(policy_version="pv-other")
    assert _denied(StaticToolPolicyGateway(), _read_call(), policy).reason_code == (
        "version_binding_mismatch"
    )


def test_rejected_arguments():
    call = _read_call(arguments={"unexpected": 1})
    decision = _denied(StaticToolPolicyGateway(), call, _read_policy())
    assert decision.reason_code == "arguments_rejected"


def test_reserved_authority_arguments():
    call = _read_call(arguments={"tenant_id": "x"})
    decision = _denied(StaticToolPolicyGateway(), call, _read_policy())
    assert decision.reason_code == "reserved_authority_arguments"


def test_missing_authority_fields():
    call = _read_call(identity=make_identity(actor_id=""))
    decision = _denied(StaticToolPolicyGateway(), call, _read_policy())
    assert decision.reason_code == "missing_authority"


def test_authorized_call_has_no_reason_code():
    decision = StaticToolPolicyGateway().authorize(_read_call(), _read_policy())
    assert decision.kind == "EXECUTE_SYNC"
    assert decision.reason_code is None


def test_deny_reason_text_is_kept_alongside_the_code():
    """코드는 문장을 대체하지 않는다. 기존 소비자는 `reason`을 계속 읽는다."""
    decision = _denied(
        StaticToolPolicyGateway(quota=_Quota(admit=False)),
        _read_call(),
        _read_policy(autonomy_limits={"max_tool_calls": 8}),
    )
    assert decision.reason == "tool quota exceeded"


# ── 어휘가 닫혀 있다 ────────────────────────────────────────────────────────────────


def _denial_codes_in_policy_hook() -> list[str]:
    tree = ast.parse(_POLICY_HOOK.read_text(encoding="utf-8"))
    codes: list[str] = []
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "_Denial"
        ):
            first = node.args[0] if node.args else None
            assert isinstance(first, ast.Constant) and isinstance(first.value, str), (
                f"_Denial code must be a string literal (line {node.lineno})"
            )
            codes.append(first.value)
    return codes


def test_every_denial_site_uses_a_registered_code():
    used = _denial_codes_in_policy_hook()
    assert used, "no _Denial site found: the sensor would pass vacuously"
    assert set(used) <= TOOL_DENY_REASON_CODES, sorted(set(used) - TOOL_DENY_REASON_CODES)


def test_every_registered_code_is_used_somewhere():
    """쓰이지 않는 코드는 집계 화면에 영원히 0건으로 남아 '문제 없음'처럼 읽힌다."""
    unused = TOOL_DENY_REASON_CODES - set(_denial_codes_in_policy_hook()) - {"policy_violation"}
    assert not unused, sorted(unused)


def test_codes_fit_the_trace_termination_token():
    for code in TOOL_DENY_REASON_CODES:
        assert _CODE_PATTERN.fullmatch(code), code


# ── 감사 ────────────────────────────────────────────────────────────────────────────


def test_deny_audit_event_carries_the_code():
    sink = _Sink()
    gateway = StaticToolPolicyGateway(quota=_Quota(admit=False), audit_sink=sink)
    _denied(gateway, _read_call(), _read_policy(autonomy_limits={"max_tool_calls": 8}))
    deny = [e for e in sink.entries if e["event"] == "deny"]
    assert [e["reason_code"] for e in deny] == ["tool_quota_exceeded"]


class _Repo:
    def __init__(self) -> None:
        self.rows: list[dict[str, Any]] = []

    def insert(self, table: str, row: dict[str, Any], scope: Any) -> None:
        assert table == "audit_log"
        self.rows.append(row)

    def query(self, *args: Any, **kwargs: Any) -> list[dict[str, Any]]:
        return []


def test_durable_audit_row_persists_the_code():
    repo = _Repo()
    gateway = StaticToolPolicyGateway(
        quota=_Quota(admit=False),
        audit_sink=RepositoryToolAuditSink(repo),  # type: ignore[arg-type]
    )
    _denied(gateway, _read_call(), _read_policy(autonomy_limits={"max_tool_calls": 8}))
    [row] = [r for r in repo.rows if r["action"] == "tool_policy.deny"]
    assert '"reason_code":"tool_quota_exceeded"' in row["diff_ref"]


# ── 실행 경계: 예외가 코드를 나른다 ──────────────────────────────────────────────────


def test_policy_bound_executor_raises_with_the_code():
    gateway = StaticToolPolicyGateway(quota=_Quota(admit=False))
    executor = PolicyBoundExecutor(gateway)
    with pytest.raises(ToolPolicyViolation) as caught:
        executor.execute(
            _read_call(),
            _read_policy(autonomy_limits={"max_tool_calls": 8}),
            lambda _args: ToolResult(tool_call_id="tc-state_query", success=True),
        )
    assert caught.value.reason_code == "tool_quota_exceeded"


def test_violation_without_an_explicit_code_uses_the_generic_one():
    assert ToolPolicyViolation("handler returned an unbound ToolResult").reason_code == (
        "policy_violation"
    )


def test_verify_authorization_failure_carries_the_binding_code():
    gateway = StaticToolPolicyGateway()
    decision = gateway.authorize(_read_call(), _read_policy())
    with pytest.raises(ToolPolicyViolation) as caught:
        gateway.verify_authorization(
            _read_call(), decision, _read_policy(forbidden_actions=("state_query",))
        )
    assert caught.value.reason_code == "forbidden_by_delegation"


# ── trace ───────────────────────────────────────────────────────────────────────────


class _Recorder:
    def __init__(self) -> None:
        self.events: list[tuple[str, dict[str, Any]]] = []

    def record_guarded(self, _ctx, event_name, _key, **kwargs):  # type: ignore[no-untyped-def]
        self.events.append((event_name, kwargs))

    def record_many_guarded(self, _ctx, specs):  # type: ignore[no-untyped-def]
        for event_name, _key, kwargs in specs:
            self.events.append((event_name, kwargs))


class _Raises:
    def __init__(self, exc: Exception) -> None:
        self._exc = exc

    def execute(self, call, policy, handler):  # type: ignore[no-untyped-def]
        raise self._exc


def _trace(exc: Exception) -> list[tuple[str, dict[str, Any]]]:
    recorder = _Recorder()
    wrapped = TracingToolExecutor(
        inner=_Raises(exc), tracer=recorder, context_for=lambda _c: object()
    )
    call = type("Call", (), {"tool_call_id": "call-1"})()
    with pytest.raises(type(exc)):
        wrapped.execute(call, object(), lambda _a: None)
    return recorder.events


def test_denied_call_emits_the_code_as_termination_reason():
    events = _trace(ToolPolicyViolation("tool quota exceeded", reason_code="tool_quota_exceeded"))
    assert events == [("guardrail.block", {"termination_reason": "tool_quota_exceeded"})]


def test_execution_failure_does_not_borrow_a_denial_code():
    events = _trace(RuntimeError("boom"))
    assert [name for name, _ in events] == ["tool.call", "guardrail.block"]
    assert all("termination_reason" not in kwargs for _, kwargs in events)


# ── run 실패 ────────────────────────────────────────────────────────────────────────

_AGENTS_DIR = Path(policy_hook.__file__).parents[1] / "agents"


def _bare_permission_denied_in_violation_handlers(root: Path = _AGENTS_DIR) -> list[str]:
    """`except ToolPolicyViolation` 안에서 코드 없는 `PermissionDenied`를 올리는 자리."""

    offenders: list[str] = []
    for path in sorted(root.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for handler in (n for n in ast.walk(tree) if isinstance(n, ast.ExceptHandler)):
            caught = ast.unparse(handler.type) if handler.type is not None else ""
            if "ToolPolicyViolation" not in caught:
                continue
            for node in (n for n in ast.walk(handler) if isinstance(n, ast.Raise)):
                call = node.exc
                if (
                    isinstance(call, ast.Call)
                    and isinstance(call.func, ast.Name)
                    and call.func.id == "PermissionDenied"
                ):
                    offenders.append(f"{path.name}:{node.lineno}")
    return offenders


def test_agent_tool_wrappers_keep_the_denial_code():
    """거부를 `PermissionDenied`로 바꿔 올리는 순간 코드가 사라지고 로그에는 이름만 남는다.

    2026-10-15 실측: 조회 도구 래퍼가 코드 없이 다시 올려, 감사와 trace에는 코드가 있었지만
    run 실패 로그는 `PermissionDenied`로만 찍혔다. 단위 시험은 예외를 손으로 만들어 이 구간을
    지나가지 않았다.
    """

    assert _bare_permission_denied_in_violation_handlers() == []


def test_the_wrapper_sensor_fires_on_the_old_pattern(tmp_path: Path):
    """대조: 같은 함수가 코드를 버리는 옛 모양을 실제로 잡는지 확인한다."""

    (tmp_path / "old_wrapper.py").write_text(
        "def f():\n"
        "    try:\n"
        "        run()\n"
        "    except ToolPolicyViolation as exc:\n"
        '        raise PermissionDenied("denied") from exc\n',
        encoding="utf-8",
    )
    (tmp_path / "new_wrapper.py").write_text(
        "def f():\n"
        "    try:\n"
        "        run()\n"
        "    except ToolPolicyViolation as exc:\n"
        '        raise ToolPolicyDenied("denied", reason_code=exc.reason_code) from exc\n',
        encoding="utf-8",
    )
    assert _bare_permission_denied_in_violation_handlers(tmp_path) == ["old_wrapper.py:5"]


def test_tool_policy_denied_is_still_a_policy_denial():
    exc = ToolPolicyDenied("denied", reason_code="tool_quota_exceeded")
    assert isinstance(exc, PermissionDenied)
    assert classify_run_failure(exc).failure_class == "policy_denied"


def test_failure_detail_names_the_denial_code_but_not_the_message():
    exc = ToolPolicyDenied("tool secret_name is forbidden", reason_code="forbidden_by_delegation")
    detail = _safe_failure_detail(exc)
    assert detail == "ToolPolicyDenied:forbidden_by_delegation"
    assert "secret_name" not in detail


def test_failure_detail_for_a_plain_permission_denial_is_unchanged():
    assert _safe_failure_detail(PermissionDenied("x")) == "PermissionDenied"
