"""Small PLAN_29 observability helpers.

The real OTLP exporter belongs in infrastructure. This module keeps the
domain contract testable: span vocabulary, model-path event order, OTLP attribute
projection, and pre-export payload redaction.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Mapping, Sequence
from hashlib import sha256
from typing import Any

from src.domain.interfaces.ports import ModelUsage, ObservabilityEnvelope, TokenBudget
from src.domain.services.model_pricing import estimate_cost_krw

REQUIRED_SPAN_NAMES = (
    "agent.run",
    "agent.step",
    "privacy.policy_decision",
    "redaction.apply",
    "model.turn",
    "output.sanitize",
    "tool.call",
    "approval.gate",
    "driver.call",
    "outbox.dispatch",
    "eval.sample_decision",
    "eval.sample",
    "guardrail.block",
    "trace.persist",
)

MODEL_TRACE_EVENT_ORDER = (
    "privacy.policy_decision",
    "redaction.apply",
    "model.turn",
    "output.sanitize",
    "eval.sample_decision",
    "trace.persist",
)

ALLOWED_REDACTION_POLICY_REFS = {
    "redact-none-metadata-v1",
    "redact-contact-v1",
    "redact-staff-v1",
    "redact-image-ref-v1",
    "redact-customer-v1",
    "redact-business-v1",
    "redact-tax-v1",
    "redact-secret-v1",
}

TRACE_POLICY_PAYLOAD_MODE = {
    "trace-telemetry-v1": "none",
    "trace-redacted-v1": "redacted",
    "trace-debug-v1": "redacted",
    "trace-metadata-only-v1": "none",
    "trace-off-v1": "off",
    # 자율 매니저(mgr01) run 의 정책 ref 다(`postgres_policy_provider`). 사용량과 불투명 ref 만
    # 속성으로 나가고 본문은 어떤 경우에도 싣지 않는다(결정 2026-10-10). `actor_id` 는 이 모드에서도
    # 나가지 않는다(`to_langfuse_otlp_attributes`). 테넌트 옵트아웃은 다른 ref 와 같이 적용된다.
    "metrics-only-v1": "none",
}
METRIC_DIMENSION_KEYS = (
    "run_id",
    "tenant_id",
    "model",
    "tool",
    "prompt",
    "agent",
    "feature",
)
METRIC_FAMILY_DIMENSIONS = {
    "latency": ("tenant_id", "feature", "model", "tool", "prompt", "agent"),
    "reliability": ("tenant_id", "feature", "model", "tool", "prompt", "agent"),
    "cost": ("run_id", "tenant_id", "feature", "model"),
    "quality": ("tenant_id", "feature", "model", "prompt", "agent"),
}
SLO_REQUIRED_METRICS = (
    "ttft_ms",
    "error_rate",
    "degraded_mode_rate",
    "total_cost_krw",
    "success_rate",
    "hallucination_rate",
)
SLO_MINIMUM_METRICS = frozenset({"success_rate"})
PAYLOAD_REF_ONLY_CLASSES = {"confidential", "restricted"}
_SENSITIVE_KEY_PARTS = (
    "address",
    "api_key",
    "credential",
    "email",
    "oauth",
    "password",
    "phone",
    # 개인 임금 정보 (PLAN_56 Phase 7 · D4a). `staff.hourly_wage_krw` 와
    # `/v1/operations` 의 `hourlyWage` 가 이 구멍으로 나가고 있었다 — 컬럼을 더하기
    # **전부터** 열려 있던 구멍이라 새 결함이 아니라 발견이다.
    # 🔒 합계(`estimated_labor_cost_krw` 등)는 여기 안 걸린다 — 그것이 화면이 필요로 하는
    #    숫자이고, 개인을 가리키지 않는다.
    "salary",
    "secret",
    "signed_url",
    "ssn",
    "token",
    "wage",
)
_SENSITIVE_VALUE_PATTERNS = (
    re.compile(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}"),
    re.compile(r"\bsk-[A-Za-z0-9_-]+\b"),
    re.compile(r"\b\d{6}-[1-4]\d{6}\b"),
    re.compile(r"\b\d{2,3}-\d{3,4}-\d{4}\b"),
)

#: ref 네임스페이스(첫 콜론 앞) — 소문자 식별자만 받는다.
#: 원문이 ref 로 오인되는 경로가 여기서 끊긴다: `{"name` · `hong@example.com` · `결론`.
_REF_NAMESPACE_PATTERN = re.compile(r"[a-z][a-z0-9_-]{0,31}")
#: 본문 — ASCII 토큰만. 콜론은 **허용한다**: `payload:notify:<hash>` 처럼 계층 ref 가 실재한다.
_REF_BODY_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:+=/-]{0,222}")
REF_MAX_LENGTH = 256


def is_opaque_ref(value: str) -> bool:
    """값이 **이미 불투명한 ref** 인지 판정한다(화이트리스트).

    ## 왜 화이트리스트인가

    이전 규칙은 *"콜론이 있고 공백이 없으면 ref"* 였다 — 블랙리스트다. 이 레포의 정본
    직렬화가 `separators=(",", ":")` 이라서 **압축 JSON 이 그 조건을 만족했고**, 공백 없는
    한국어 문장도 통과했다. 그리고 `payload_ref` 는 `data_class` 와 무관하게 무조건
    export 되는 유일한 채널이다(`to_langfuse_otlp_attributes`). 통과형 판별식 하나가
    그 채널의 문지기였다.

    화이트리스트는 방향이 반대다 — **아는 모양만** 통과하고 나머지는 호출자가 해싱한다.
    새 ref 종류를 빠뜨리면 대가는 유출이 아니라 **조인 단절**이고, 그건 조용하지 않게
    만들 수 있다(`runtime_trace._safe_ref` 가 경고를 남긴다).

    ## 규칙

    1. `<namespace>:<body>` 형태 — 네임스페이스는 소문자 식별자(≤32자)
    2. 본문은 ASCII 토큰 문자만(콜론 포함 허용) — 공백·`@`·`{`·`"`·비ASCII 전부 거부
    3. 전체 길이 ≤ `REF_MAX_LENGTH`
    4. 값 어디에도 PII 패턴(이메일·주민번호·전화·API 키)이 없다

    ⚠️ 4번은 구조적으로 valid 한 ref 를 떨굴 수 있다(false negative). 그 대가는 조인
    단절이므로 호출자가 **경고를 남긴다** — 조용히 끊기면 안 된다.

    같은 규칙이 DB `CHECK` 에도 있다(`0079_trace_ref_opacity.sql`). 다만 DB 는 1~3번만
    본다(= `has_ref_shape`) — PII 판정은 파이썬 층이 소유하고, DB 는 INSERT 실패로
    시끄럽게 막는다.
    """
    if not has_ref_shape(value):
        return False
    return not any(pattern.search(value) for pattern in _SENSITIVE_VALUE_PATTERNS)


#: W3C trace context 헤더 형식. `00-<32hex>-<16hex>-<2hex>` 이며 all-zero 는 **무효**다.
#: 형식 위반은 예외가 아니라 **무음 새 root** 로 나타나므로(실측) 발화 쪽에서 검증한다.
TRACEPARENT_PATTERN = re.compile(
    r"00-(?![0]{32}-)[0-9a-f]{32}-(?![0]{16}-)[0-9a-f]{16}-[0-9a-f]{2}"
)


def otel_trace_hex(trace_id: str) -> str:
    """우리 `trace_id` → OTel trace-id(32 hex).

    🔒 **raw 로 쓰면 안 된다.** 실경로 값은 `'trace:<uuid>'`, 빌더는 `'tr1'` 이고 둘 다 32 hex
    가 아니다. 형식 위반 traceparent 는 propagator 가 **예외 없이 버리고** 새 trace 를 만든다
    (실측 `00-tr1-…-01` → `parent=None`). 그러면 "traceparent 가 실렸다" 는 통과하고
    "trace 1건·계층" 은 미달인 거짓 초록이 된다.
    """
    return sha256(f"otel-trace:{trace_id}".encode()).hexdigest()[:32]


def otel_span_hex(span_id: str) -> str:
    """우리 `span_id` → OTel span-id(16 hex).

    우리 값은 32 hex(16바이트)라 폭이 **두 배**다. 앞 16자를 자르지 않고 넣으면 같은 형식
    위반이 된다.
    """
    return sha256(f"otel-span:{span_id}".encode()).hexdigest()[:16]


def traceparent_for(*, trace_id: str, parent_span_id: str) -> str:
    """자식 span 이 실어 보낼 W3C 헤더. 부모는 **이 run 의 root span** 이다.

    root(`agent.run`)에는 붙이지 않는다 — 붙이면 존재하지 않는 부모를 가리키는
    dangling parent 가 되어 계층이 아니라 형제 N개가 된다(Phase 3S 실측).
    """
    return f"00-{otel_trace_hex(trace_id)}-{otel_span_hex(parent_span_id)}-01"


#: `PolicySnapshot.trace_retention_policy` 의 키. 새 포트 필드를 만들지 않는 이유는
#: 이 매핑이 **이미** 테넌트별 트레이스 정책 운반자이기 때문이다(`policy.py:62`).
TRACE_RETENTION_CLASS_KEY = "runtime"
TRACE_EXTERNAL_EXPORT_KEY = "external_export"


def tenant_trace_enabled(trace_retention_policy: Mapping[str, str]) -> bool:
    """테넌트가 트레이스 국외이전을 허용하는가.

    🔒 **기본값은 허용이다 — 의도적이다.** 옵트아웃은 명시적 결정이어야 한다. 여기서
    기본값을 거부로 두면 정책을 아직 안 채운 전 테넌트의 관측이 **조용히 사라지고**,
    그건 '안전'이 아니라 다른 방향의 무음 실패다. 위험한 것은 기본값이 아니라
    **공급자가 없는 것**이었다(F-4) — 그건 `_record_snapshot` 배선으로 닫는다.
    """
    raw = trace_retention_policy.get(TRACE_EXTERNAL_EXPORT_KEY, "enabled")
    return raw.strip().lower() != "disabled"


def has_ref_shape(value: str) -> bool:
    """`is_opaque_ref` 의 구조 규칙만(1~3번). DB `CHECK` 가 미러하는 부분이다.

    PII 판정을 뺀 이유: 구조 위반과 PII 적중은 **대가가 다르다**. 구조 위반은 원문이거나
    버그이고, PII 적중은 정상 ref 가 오탐된 경우일 수 있어 조인이 끊긴다. 호출자가 둘을
    구분해 다르게 처리하려면 판별식이 둘이어야 한다.
    """
    if not value or len(value) > REF_MAX_LENGTH:
        return False
    namespace, colon, body = value.partition(":")
    if not colon:
        return False
    if not _REF_NAMESPACE_PATTERN.fullmatch(namespace):
        return False
    return bool(_REF_BODY_PATTERN.fullmatch(body))


def has_model_trace_event_order(event_names: Sequence[str]) -> bool:
    """Return whether PLAN_29's required model path events appear in order."""
    remaining = iter(event_names)
    return all(required in remaining for required in MODEL_TRACE_EVENT_ORDER)


#: Langfuse가 **읽어서 매핑하는** 속성 이름(공식 docs, context7 확인 2026-08-15).
#: 이 이름이어야 세션 묶기가 동작한다 — 다른 이름이면 generic metadata로만 남는다.
LANGFUSE_SESSION_ID_ATTR = "langfuse.session.id"

#: OTel semantic conventions — **벤더 중립**이라 §5 예외가 아니다. 이 이름들만으로 Langfuse가
#: 관측을 `GENERATION`으로 승격하고 model·토큰을 채운다(2026-08-17 실측).
GEN_AI_ATTR_PREFIX = "gen_ai."

#: 🔒 **§5 예외 2번째 — 비용만 벤더 접두사를 요구한다**(결정 A안, 2026-08-17).
#: 실측: `gen_ai.*`로는 `costDetails`가 `{}`로 남고, 키가 `total`이 아니면
#: `calculatedTotalCost`가 0이 되어 집계·알림이 죽는다. 그래서 단위를 이름에 담을 수 없고
#: KRW 표기의 정본은 `storeos.usage.cost_krw`가 계속 소유한다.
LANGFUSE_COST_DETAILS_ATTR = "langfuse.observation.cost_details"


def to_langfuse_otlp_attributes(
    envelope: ObservabilityEnvelope,
    *,
    usage: ModelUsage | None = None,
    termination_reason: str | None = None,
) -> dict[str, str]:
    """Project the stable envelope onto the PLAN_29 OTLP attribute namespace.

    ## 필드 집합은 넓히지 않는다

    싱크를 LangSmith(hosted)에서 self-host Langfuse로 옮기면서 **이름만** 바꿨다.
    나가는 정보는 이전과 동일하다 — 싱크 교체가 내보내는 정보를 넓히는 구실이 되면 안 된다.

    특히 `actor_id`·`actor_role`은 여기서도 나가지 않는다. Langfuse는 `langfuse.user.id`를
    읽지만 **우리는 주지 않는다** — 사람 식별자를 관측 도구의 1급 검색 필드로 만드는 것은
    별도의 프라이버시 결정이고, 이 함수가 대신 내릴 결정이 아니다.

    ## 매핑 필드가 하나 있는 이유

    `langfuse.session.id`만 sink 규약 이름을 쓴다. 없으면 Langfuse가 세션을 묶지 못한다
    (실측: `sessionId: null`). 값은 **이전에도 나가던 `session_id` 그대로**다.
    """
    attrs = {
        LANGFUSE_SESSION_ID_ATTR: envelope.session_id,
        "storeos.span.kind": envelope.span_kind,
        "storeos.trace_id": envelope.trace_id,
        "storeos.span_id": envelope.span_id,
        "storeos.run_id": envelope.run_id,
        "storeos.event_seq": str(envelope.event_seq),
        "storeos.event_name": envelope.event_name,
        "storeos.tenant_id": envelope.tenant_id,
        "storeos.capability": envelope.capability,
        "storeos.graph_version": envelope.graph_version,
        "storeos.prompt_version": envelope.prompt_version,
        "storeos.agent_version": envelope.agent_version,
        "storeos.tool_registry_version": envelope.tool_registry_version,
        "storeos.model_policy_version": envelope.model_policy_version,
        "storeos.data_class": envelope.data_class,
        "storeos.retention_class": envelope.retention_class,
        "storeos.policy_snapshot_hash": envelope.policy_snapshot_hash,
        "storeos.redaction_policy_ref": envelope.redaction_policy_ref,
        "storeos.trace_policy_ref": envelope.trace_policy_ref,
    }
    if envelope.parent_span_id is not None:
        attrs["storeos.parent_span_id"] = envelope.parent_span_id
    if envelope.traceparent is not None:
        attrs["storeos.traceparent"] = envelope.traceparent
    if envelope.store_id is not None:
        attrs["storeos.store_id"] = envelope.store_id
    if envelope.model_name is not None:
        attrs["storeos.model_name"] = envelope.model_name
    if envelope.payload_ref is not None:
        attrs["storeos.payload_ref"] = envelope.payload_ref
    if envelope.payload_ref_acl is not None:
        attrs["storeos.payload_ref_acl"] = envelope.payload_ref_acl
    if termination_reason is not None:
        # 🔑 `SPEC:1288` 이 `agent.run` 의 필수 속성 **첫째**로 드는 값인데 관측에 0회
        #    등장했다. 싱크가 대신 채워줄 수 없다 — 토큰·비용은 Langfuse 가 자식에서
        #    합산하지만(실측 `totalCost`), *왜 끝났는가* 는 우리만 안다.
        # ⚠️ 붙는 자리는 `agent.run` 이 아니라 **종결 이벤트**다. frozen baseline v3 이
        #    `agent.run` 을 14 경로 전부에서 **첫 번째**로 고정하므로 그 시점에는 사유가
        #    존재하지 않는다. SPEC 문자와의 차이는 센서로 등재돼 있다.
        attrs["storeos.termination_reason"] = termination_reason
    if usage is not None:
        # 🔒 **투영 인자다 — 봉투 필드를 늘리지 않는다**(`PLAN_29:433`). `ModelUsage` 는 이미
        #    도메인 포트이고 이 모듈이 이미 import 하므로 새 의존도 없다.
        # 🔒 값이 없으면 **속성을 넣지 않는다.** `0` 을 실으면 대시보드가 "토큰 0개로 답했다"
        #    로 읽는다 — 미지와 0 은 다르다.
        attrs.update(
            {
                "storeos.usage.input_tokens": str(usage["input_tokens"]),
                "storeos.usage.output_tokens": str(usage["output_tokens"]),
                "storeos.usage.latency_ms": str(usage["latency_ms"]),
                "storeos.usage.cost_krw": str(usage["estimated_cost_krw"]),
                # 🔑 **싱크가 읽는 이름으로도 낸다.** 위 `storeos.usage.*` 를 Langfuse 는
                #    하나도 읽지 않는다 — 실측으로 `usage={input:0,output:0}` ·
                #    `costDetails={}` · `type=SPAN` 이었다. 속성이 실재해도 그 일을 하지
                #    못하면 대시보드에는 아무 숫자도 없다.
                #    문자열·정수 둘 다 파싱되므로 `dict[str, str]` 계약은 그대로다.
                f"{GEN_AI_ATTR_PREFIX}request.model": usage["model_name"],
                f"{GEN_AI_ATTR_PREFIX}usage.input_tokens": str(usage["input_tokens"]),
                f"{GEN_AI_ATTR_PREFIX}usage.output_tokens": str(usage["output_tokens"]),
                LANGFUSE_COST_DETAILS_ATTR: json.dumps(
                    {"total": usage["estimated_cost_krw"]}, separators=(",", ":")
                ),
            }
        )
    return attrs


def build_metric_dimensions(
    envelope: ObservabilityEnvelope,
    *,
    tool_name: str | None = None,
    feature: str | None = None,
) -> dict[str, str]:
    """Return PLAN_29's stable metric labels without exporter coupling."""
    return {
        "run_id": envelope.run_id,
        "tenant_id": envelope.tenant_id,
        "model": envelope.model_name or "none",
        "tool": tool_name or "none",
        "prompt": envelope.prompt_version,
        "agent": envelope.agent_version,
        "feature": feature or envelope.capability,
    }


def build_cost_budget_evidence(
    budget: TokenBudget,
    usage_by_run: Mapping[str, ModelUsage],
    *,
    envelopes_by_run: Mapping[str, ObservabilityEnvelope],
    cost_estimator: Callable[[str, int, int], int] = estimate_cost_krw,
) -> dict[str, Any]:
    """Aggregate parent/child model usage into cost-readiness evidence."""
    missing_envelopes = tuple(run_id for run_id in usage_by_run if run_id not in envelopes_by_run)
    if missing_envelopes:
        raise ValueError("missing observability envelope for cost run")

    total_input = sum(int(usage["input_tokens"]) for usage in usage_by_run.values())
    total_output = sum(int(usage["output_tokens"]) for usage in usage_by_run.values())
    model_by_run = {
        run_id: usage["model_name"] or envelopes_by_run[run_id].model_name or "none"
        for run_id, usage in usage_by_run.items()
    }
    model_token_totals: dict[str, dict[str, int]] = {}
    for run_id, usage in usage_by_run.items():
        model = model_by_run[run_id]
        bucket = model_token_totals.setdefault(model, {"input_tokens": 0, "output_tokens": 0})
        bucket["input_tokens"] += int(usage["input_tokens"])
        bucket["output_tokens"] += int(usage["output_tokens"])
    by_model_rows: list[dict[str, int | str]] = []
    total_cost = 0
    for model, totals in sorted(model_token_totals.items()):
        model_cost = cost_estimator(model, totals["input_tokens"], totals["output_tokens"])
        total_cost += model_cost
        by_model_rows.append(
            {
                "model": model,
                "input_tokens": totals["input_tokens"],
                "output_tokens": totals["output_tokens"],
                "total_cost_krw": model_cost,
            }
        )
    by_model = tuple(by_model_rows)
    cost_by_run = {
        run_id: int(usage["estimated_cost_krw"]) for run_id, usage in usage_by_run.items()
    }
    cost_by_run = {run_id: 0 for run_id in usage_by_run}
    for model_row in by_model:
        model = str(model_row["model"])
        model_cost = int(model_row["total_cost_krw"])
        run_ids = sorted(run_id for run_id in usage_by_run if model_by_run[run_id] == model)
        run_weights = {
            run_id: int(usage_by_run[run_id]["input_tokens"])
            + int(usage_by_run[run_id]["output_tokens"])
            for run_id in run_ids
        }
        total_weight = sum(run_weights.values())
        if total_weight <= 0:
            for run_id in run_ids[:model_cost]:
                cost_by_run[run_id] += 1
            continue
        allocated = {
            run_id: model_cost * weight // total_weight for run_id, weight in run_weights.items()
        }
        remainder = model_cost - sum(allocated.values())
        for run_id in run_ids[:remainder]:
            allocated[run_id] += 1
        cost_by_run.update(allocated)
    dimension_rows = tuple(
        {
            "run_id": run_id,
            "tenant_id": envelopes_by_run[run_id].tenant_id,
            "feature": envelopes_by_run[run_id].capability,
            "model": usage["model_name"] or envelopes_by_run[run_id].model_name or "none",
            "input_tokens": int(usage["input_tokens"]),
            "output_tokens": int(usage["output_tokens"]),
            "total_cost_krw": cost_by_run[run_id],
            "budget_cap_krw": budget.max_cost_krw,
        }
        for run_id, usage in usage_by_run.items()
    )
    session_ids = sorted({envelopes_by_run[run_id].session_id for run_id in usage_by_run})
    alert_session_id = session_ids[0] if len(session_ids) == 1 else "{session_id}"
    alerts = []
    if total_cost > budget.max_cost_krw:
        alerts.append(_total_cost_alert(total_cost, budget.max_cost_krw, alert_session_id))
    elif budget.warning_threshold_pct is not None:
        warning_limit = budget.max_cost_krw * budget.warning_threshold_pct // 100
        if total_cost >= warning_limit:
            alerts.append(_total_cost_alert(total_cost, warning_limit, alert_session_id))

    return {
        "input_tokens": total_input,
        "output_tokens": total_output,
        "total_cost_krw": total_cost,
        "remaining_input_tokens": budget.max_input_tokens - total_input,
        "remaining_output_tokens": budget.max_output_tokens - total_output,
        "remaining_cost_krw": budget.max_cost_krw - total_cost,
        "within_budget": (
            total_input <= budget.max_input_tokens
            and total_output <= budget.max_output_tokens
            and total_cost <= budget.max_cost_krw
        ),
        "alerts": tuple(alerts),
        "by_run": dict(usage_by_run),
        "by_model": by_model,
        "cost_aggregation": "tokens_by_model",
        "aggregation_dimensions": ("run_id", "tenant_id", "feature", "model"),
        "dimension_rows": dimension_rows,
    }


def _total_cost_alert(value: int, limit: int, session_id: str) -> dict[str, Any]:
    return {
        "endpoint": f"/v1/platform/alerts/{session_id}",
        "attribute": "total_cost",
        "aggregation": "sum",
        "window_minutes": 60,
        "action": "webhook",
        "value": value,
        "limit": limit,
    }


def evaluate_slo_readiness(
    observed: Mapping[str, float | int],
    thresholds: Mapping[str, float | int],
) -> dict[str, Any]:
    """Evaluate the minimal PLAN_29 SLO gate."""
    missing = tuple(
        metric
        for metric in SLO_REQUIRED_METRICS
        if metric not in observed or metric not in thresholds
    )
    checks = {
        metric: (
            observed.get(metric, float("-inf")) >= thresholds.get(metric, float("inf"))
            if metric in SLO_MINIMUM_METRICS
            else observed.get(metric, float("inf")) <= thresholds.get(metric, float("-inf"))
        )
        for metric in SLO_REQUIRED_METRICS
    }
    return {
        "ready": not missing and all(checks.values()),
        "missing": missing,
        "checks": checks,
    }


def prepare_trace_export(
    envelope: ObservabilityEnvelope,
    payload: Mapping[str, Any] | None,
    *,
    tenant_trace_enabled: bool = True,
    usage: ModelUsage | None = None,
    termination_reason: str | None = None,
) -> dict[str, Any]:
    """Apply the fail-closed redaction boundary before any external trace export."""
    if envelope.redaction_policy_ref not in ALLOWED_REDACTION_POLICY_REFS:
        raise ValueError("unknown redaction_policy_ref")
    if envelope.trace_policy_ref not in TRACE_POLICY_PAYLOAD_MODE:
        raise ValueError("unknown trace_policy_ref")

    payload_mode = TRACE_POLICY_PAYLOAD_MODE[envelope.trace_policy_ref]
    external_export = tenant_trace_enabled and payload_mode != "off"
    exported_payload = None
    if (
        external_export
        and payload_mode == "redacted"
        and envelope.data_class not in PAYLOAD_REF_ONLY_CLASSES
    ):
        exported_payload = _redact_mapping(payload or {})

    return {
        "external_export": external_export,
        "attributes": to_langfuse_otlp_attributes(
            envelope, usage=usage, termination_reason=termination_reason
        ),
        "payload": exported_payload,
    }


#: 가려진 구간을 대체하는 표시. 트레이스 경로가 값 전체에 쓰는 것과 같은 문자열이다.
REDACTED_SPAN = "[REDACTED]"


def redact_sensitive_text(text: str) -> str:
    """자유 텍스트에서 민감 **구간만** 가린다 (PLAN_62 Phase 4).

    ## 왜 도메인에 있나

    구조화 로그 포매터가 쓴다. 무엇이 민감한지는 이 모듈이 이미 소유하므로
    (`_SENSITIVE_VALUE_PATTERNS`), 인프라 쪽에 목록을 새로 적으면 사본이 둘이 된다. 그
    둘이 완벽히 일치해도 **둘 다 같은 값으로 틀릴 수** 있다.

    ## 🔒 값 전체가 아니라 구간을 바꾼다

    `_redact_value` 는 패턴이 하나라도 걸리면 **값 전체**를 대체한다. 트레이스 페이로드
    에서는 그것이 옳다: 구조를 모르는 임의 값이라 부분만 남기면 남은 부분이 무엇인지
    보증할 수 없다.

    로그 메시지는 다르다. 사람이 읽는 진단 문장이고, 전체를 지우면 *왜 실패했는가* 가
    함께 사라진다. 패턴 넷(메일·API 키·주민등록번호·전화)은 경계가 분명하므로 그 구간만
    바꿔도 남는 글자가 민감하지 않다.

    ⚠️ 전화 패턴은 숫자만으로 된 uuid4 그룹 배열을 0.37% 확률로 오탐한다. 그래서 식별자는
    자유 텍스트에 싣지 않고 구조화 필드로 내보낸다. 그 규율은 포매터가 지킨다.
    """
    for pattern in _SENSITIVE_VALUE_PATTERNS:
        text = pattern.sub(REDACTED_SPAN, text)
    return text


def _redact_mapping(payload: Mapping[str, Any]) -> dict[str, Any]:
    redacted: dict[str, Any] = {}
    for key, value in payload.items():
        if any(part in key.lower() for part in _SENSITIVE_KEY_PARTS):
            redacted[key] = "[REDACTED]"
        else:
            redacted[key] = _redact_value(value)
    return redacted


def _redact_value(value: Any) -> Any:
    if isinstance(value, Mapping):
        return _redact_mapping(value)
    if isinstance(value, list):
        return [_redact_value(item) for item in value]
    if isinstance(value, str) and any(
        pattern.search(value) for pattern in _SENSITIVE_VALUE_PATTERNS
    ):
        return "[REDACTED]"
    return value
