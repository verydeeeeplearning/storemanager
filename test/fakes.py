"""In-memory 테스트 더블(페이크) — 포트 계약(src/domain/interfaces/ports/ 패키지)의 최소 구현.

목적:
  1) 하네스 self-check가 '테스트 로직'을 실제로 검증할 수 있게 한다(실제 src 없이도 green).
  2) 실제 어댑터(src/infrastructure)가 생기면 conftest 픽스처만 그쪽으로 교체한다
     (Clean Arch 의존성 역전).

페이크는 계약의 **불변식**(테넌트 격리·write-path 상태머신·승인 role 재검증)을 인코딩한다.
실제 RLS/DB 강제와 동치는 아니지만, 테스트가 검사하는 '행위 명세'를 표현한다.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from src.domain.entities.write import ADMIN_ROLES  # 도메인 정본 재사용 — 발산 차단(진단 #19)
from src.domain.errors import (  # 페이크도 canonical 도메인 예외를 raise한다(진단 #19)
    CrossTenantAccess,
    IllegalTransition,
    PermissionDenied,
)

_AUTO_STRUCTURED_OUTPUT = object()

# ── write-path 상태머신 (SPEC §5.5 / PLAN_01 P1) ──
# (test/unit/domain/test_write_path.py의 parity 센서가 도메인 전이규칙과 동치를 강제한다)
WRITE_PATH_TRANSITIONS: dict[str, set[str]] = {
    "proposed": {"staged"},
    "staged": {"approved", "rejected"},
    "approved": {"committed"},
    "committed": set(),
    "rejected": set(),
}


@dataclass(frozen=True)
class FakeActor:
    id: str
    role: str
    tenant_id: str
    store_scope: tuple[str, ...] = ()


@dataclass(frozen=True)
class FakeTenantScope:
    tenant_id: str

    def apply(self, conn: object) -> None:  # no-op (실제는 set_config GUC)
        return None


@dataclass
class InMemoryStateRepository:
    """테넌트 스코프를 강제하는 메모리 repo — RLS 행위 명세의 페이크."""

    rows: list[dict] = field(default_factory=list)

    def insert(self, entity: str, row: dict, scope: FakeTenantScope) -> dict:
        # WITH CHECK 동치: 다른 테넌트로 삽입 금지
        if row.get("tenant_id") not in (None, scope.tenant_id):
            raise CrossTenantAccess(
                f"insert tenant_id={row.get('tenant_id')} != scope {scope.tenant_id}"
            )
        stored = {**row, "tenant_id": row.get("tenant_id", scope.tenant_id), "_entity": entity}
        self.rows.append(stored)
        return stored

    def query(self, entity: str, filter: dict, scope: FakeTenantScope) -> list[dict]:
        # USING 동치: 자기 테넌트(또는 전역 NULL) 행만 보인다
        out = []
        for r in self.rows:
            if r["_entity"] != entity:
                continue
            if r["tenant_id"] not in (None, scope.tenant_id):
                continue
            if all(r.get(k) == v for k, v in filter.items()):
                out.append(r)
        return out


@dataclass
class _Request:
    req_id: str
    pw: dict
    state: str = "staged"


@dataclass
class InMemoryApprovalGate:
    """propose(staging) → admin approve/reject. role 재검증 + 상태머신 강제."""

    _reqs: dict[str, _Request] = field(default_factory=dict)
    _seq: int = 0
    audit: list[dict] = field(default_factory=list)

    def stage(self, pw: dict) -> str:
        self._seq += 1
        req_id = f"req-{self._seq}"
        self._reqs[req_id] = _Request(req_id=req_id, pw=pw, state="staged")
        self.audit.append({"action": "stage", "req": req_id})
        return req_id

    def approve(self, req_id: str, approver: FakeActor) -> dict:
        if approver.role not in ADMIN_ROLES:
            raise PermissionDenied(f"role {approver.role} cannot approve")  # SPEC §4.4 재검증
        req = self._reqs[req_id]
        self._advance(req, "approved")
        self._advance(req, "committed")
        self.audit.append({"action": "commit", "req": req_id, "actor": approver.id})
        return {"req_id": req_id, "state": req.state}

    def reject(self, req_id: str, approver: FakeActor, reason: str) -> None:
        if approver.role not in ADMIN_ROLES:
            raise PermissionDenied(f"role {approver.role} cannot reject")
        self._advance(self._reqs[req_id], "rejected")
        self.audit.append({"action": "reject", "req": req_id, "reason": reason})

    @staticmethod
    def _advance(req: _Request, to: str) -> None:
        if to not in WRITE_PATH_TRANSITIONS[req.state]:
            raise IllegalTransition(f"{req.state} -> {to}")
        req.state = to


# ── F-D-1 CapabilityTickService 페이크 (PLAN_38 Phase 5) ──


@dataclass
class FakeSensor:
    """SensorPort 페이크 — 구성된 Observation을 반환(capability별 sense 시뮬)."""

    observation: object  # ports.Observation
    calls: int = 0

    def observe(self, identity: object, scope: object) -> object:
        self.calls += 1
        return self.observation


@dataclass
class FakeModelGateway:
    """ModelGatewayPort 페이크 — privacy_decision 없으면 BLOCK(게이트웨이 계약 모사).

    `forced`로 결정을 강제할 수 있다(테스트 (f) BLOCK). complete/classify 호출수와 마지막
    request를 기록해 'PrivacyDecision 포함 ModelRequest를 정확히 1회 호출'을 검증하게 한다.
    """

    forced: object | None = None  # ports.ModelDecision | None
    usage: object | None = None
    structured_output: object = _AUTO_STRUCTURED_OUTPUT
    calls: int = 0
    last_request: object | None = None

    def complete(self, request: object, policy: object, budget: object) -> object:
        return self._run(request)

    def classify(self, request: object, policy: object, budget: object) -> object:
        return self._run(request)

    def embed(self, request: object, policy: object, budget: object) -> object:
        from src.domain.interfaces.ports import EmbeddingResult, ModelDecision

        result = self._run(request)
        vector = None if result.decision == ModelDecision.BLOCK else (0.0, 0.0, 0.0)
        return EmbeddingResult(
            request_id=result.request_id,
            decision=result.decision,
            vector=vector,
            usage=result.usage,
            reason=result.reason,
        )

    def _run(self, request: object) -> object:
        from src.domain.interfaces.ports import AgentDecision, ModelDecision, ModelResult

        self.calls += 1
        self.last_request = request
        if self.forced is not None:
            decision = self.forced
        elif getattr(request, "privacy_decision", None) is None:
            decision = ModelDecision.BLOCK  # privacy 미합성 → egress 차단
        else:
            decision = ModelDecision.EXECUTE
        request_id = getattr(request, "request_id", "req")
        output = None if decision == ModelDecision.BLOCK else f"out:{request_id}"
        structured = None
        if decision != ModelDecision.BLOCK:
            if self.structured_output is not _AUTO_STRUCTURED_OUTPUT:
                structured = self.structured_output
            else:
                projection = getattr(request, "context_projection", None)
                candidates = getattr(projection, "candidate_tools", ())
                selected_refs = getattr(projection, "selected_refs", ())
                if candidates:
                    schema = candidates[0].get("arguments_schema", {})
                    properties = schema.get("properties", {}) if isinstance(schema, dict) else {}
                    required = schema.get("required", ()) if isinstance(schema, dict) else ()
                    defaults = {
                        "string": "test",
                        "integer": 1,
                        "number": 1,
                        "boolean": True,
                        "object": {},
                        "array": [],
                    }
                    arguments = {
                        name: defaults.get(properties.get(name, {}).get("type"), "test")
                        for name in required
                    }
                    structured = AgentDecision(
                        action="USE_TOOL",
                        tool_name=str(candidates[0]["name"]),
                        arguments=arguments,
                        evidence_refs=tuple(selected_refs),
                        reason="fake selected the first server-admitted tool",
                    )
                else:
                    structured = AgentDecision(
                        action="NO_ACTION",
                        tool_name=None,
                        arguments={},
                        evidence_refs=tuple(selected_refs),
                        reason="no server-admitted tool",
                    )
        if self.usage is not None:
            return ModelResult(
                request_id=request_id,
                decision=decision,
                output_ref=output,
                structured_output=structured,  # type: ignore[arg-type]
                usage=self.usage,  # type: ignore[arg-type]
            )
        return ModelResult(
            request_id=request_id,
            decision=decision,
            output_ref=output,
            structured_output=structured,  # type: ignore[arg-type]
        )


@dataclass
class FakeOutbox:
    """SideEffectExecutor 페이크 — 호출 시 ref 반환·기록(act sync side-effect 검증)."""

    calls: list[str] = field(default_factory=list)

    def __call__(self) -> str:
        ref = f"outbox:{len(self.calls) + 1}"
        self.calls.append(ref)
        return ref


@dataclass
class FakeSalesSource:
    """SalesSourcePort 페이크 — 구성된 SalesSnapshot을 결정론으로 반환(POS 수집 seam 테스트).

    fetch 호출 인자(tenant_id·기간·credential_ref·policy)를 기록해 use case가 스코프/기간을
    올바로 전달하는지 검증한다. 기본은 tenant를 스냅샷에 반영한 per-menu 매출을 반환한다.
    """

    lines: tuple | None = None  # None=기본 2라인, ()=명시적 aggregate(라인 없음)
    total_sales_krw: int = 0
    calls: int = 0
    last_kwargs: dict = field(default_factory=dict)

    def fetch(
        self,
        *,
        tenant_id: str,
        period_start: str,
        period_end: str,
        credential_ref: str,
        policy: object | None = None,
    ):  # -> SalesSnapshot
        from src.domain.value_objects.driver_data import SalesLine, SalesSnapshot

        self.calls += 1
        self.last_kwargs = {
            "tenant_id": tenant_id,
            "period_start": period_start,
            "period_end": period_end,
            "credential_ref": credential_ref,
            "policy": policy,
        }
        lines: tuple[SalesLine, ...] = (
            self.lines
            if self.lines is not None
            else (
                SalesLine(menu_id="m1", units_sold=10, amount_krw=45000),
                SalesLine(menu_id="m2", units_sold=4, amount_krw=20000),
            )
        )
        total = self.total_sales_krw or sum(line.amount_krw for line in lines)
        return SalesSnapshot(
            tenant_id=tenant_id,
            source="tossplace",
            period_start=period_start,
            period_end=period_end,
            total_sales_krw=total,
            lines=lines,
        )


@dataclass
class InMemoryRenderedResultStore:
    """rendered_result 공유상태 페이크 — (tenant, run_id) 격리 (PLAN_03 T12-F5)."""

    _store: dict[tuple[str, str], object] = field(default_factory=dict)

    def put(self, *, run_id: str, scope: object, result: object) -> None:
        self._store[(getattr(scope, "tenant_id", ""), run_id)] = result

    def get(self, *, run_id: str, scope: object) -> object | None:
        return self._store.get((getattr(scope, "tenant_id", ""), run_id))


class InMemoryPhotoStorage:
    """`StoragePort` 의 읽기 대역 — `VisionDriver` 가 `photo_ref` 를 바이트로 푼다 (P9.4a).

    🔒 **없는 키는 `LookupError`** 다(포트 계약). `b""` 를 돌려주면 판정이 빈 이미지를 보고
    통과할 수 있고, 그것은 실패가 아니라 침묵이다.
    """

    DEFAULT_BYTES = b"\xff\xd8\xff\xe0fake-jpeg-bytes"

    def __init__(self, blobs: dict[str, bytes] | None = None) -> None:
        # 🔒 `blobs` 를 **주면 엄격**해진다 — 없는 키는 `LookupError`. 안 주면 어떤 키에도
        #    같은 바이트를 준다(사진 자체가 과녁이 아닌 기존 테스트들을 위해서다).
        # ⚠️ *"사진이 없다"* 를 재려면 **반드시** `blobs` 를 명시하라. 안 그러면 그 단언은
        #    빈 방을 지킨다([[fakes-cannot-say-it-runs]]).
        self.blobs: dict[str, bytes] | None = dict(blobs) if blobs is not None else None
        self.reads: list[str] = []

    def get(self, key: str) -> bytes:
        self.reads.append(key)
        if self.blobs is None:
            return self.DEFAULT_BYTES
        if key not in self.blobs:
            raise LookupError(key)
        return self.blobs[key]

    def put(self, key: str, data: bytes, *, content_type: str) -> str:
        del content_type
        if self.blobs is None:
            self.blobs = {}
        self.blobs[key] = data
        return key

    def exists(self, key: str) -> bool:
        return self.blobs is None or key in self.blobs

    def signed_url(self, key: str, *, ttl_s: int = 3600) -> str:
        del ttl_s
        return f"memory://{key}"


class PassthroughImageSanitizer:
    """`ImageSanitizerPort` 대역 — 바이트를 그대로 통과시킨다.

    ⚠️ **실제 정화가 아니다.** 정화 규칙은 `PillowImageSanitizer` 가 지고
    `test/security/` 가 잰다. 여기서는 *"경계를 지났는가"* 만 본다.
    """

    def __init__(self) -> None:
        self.seen: list[bytes] = []

    def sanitize(self, data: bytes) -> Any:
        from src.domain.interfaces.ports import SanitizedImage

        self.seen.append(data)
        return SanitizedImage(data=data, format="JPEG", width=8, height=8)
