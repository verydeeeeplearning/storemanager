"""Product-path scenario seam: a verdict is a predicate over state read after the product ran.

The runner drives a feature through its own admission and execution entry points (a use case,
an HTTP API, a tick) and then reads the persisted state. An oracle can only cite facts read after
the last product action, so invoking an agent or a graph without observing the resulting state
never completes a case. Required oracles that were not judged stay `unknown`, which the slot
ledger does not count as executed.

Trusted composition supplies every binding (principal, approvals, isolated reader, product
callables). Opaque refs are equality pins, not authentication. This seam calls no real model,
sends nothing outside the isolated database and does not create evaluation fixtures.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from collections.abc import Callable, Iterator, Mapping
from contextlib import AbstractContextManager, contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal, TypeVar

from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import (
    EvalCandidateManifestV1,
    FeatureEvalCaseV1,
    FeatureEvalObservationV1,
    OracleResult,
    require_feature_eval_ref,
    require_feature_eval_tuple,
)
from src.infrastructure.evaluation.application_scenarios import (
    AuthenticatedEvalPrincipal,
    ResolvedScenarioFixture,
    ScenarioExecutionContext,
    ScenarioExecutorBinding,
)

ProductAct = Literal["admit", "execute"]
FactKind = Literal["state", "receipt"]
ModelEffect = Literal["scripted", "none"]
StateWrites = Literal["isolated_local_pg", "none"]

ISOLATED_DATABASE_PREFIX = "storeos_plan71_eval_"
PINNED_CLOCK_REF = "fixture:pinned-clock"
SCRIPTED_MODEL_SUBSTITUTION = "substitution:scripted-model"
_LOOPBACK = frozenset({"127.0.0.1", "::1", "localhost"})
_FACT_NAME = re.compile(r"[a-z0-9][a-z0-9_.-]{0,79}")
_WRITING_SQL = re.compile(
    r"\b(insert|update|delete|truncate|drop|alter|create|grant|revoke|copy|call|do)\b", re.I
)
_T = TypeVar("_T")


@dataclass(frozen=True)
class DeclaredEffects:
    """What the scenario fakes and what it really writes, stated rather than inferred.

    This local seam never uses a real provider or real customer data. A scripted model and the
    isolated local database are the only effects it can declare.
    """

    model: ModelEffect
    state_writes: StateWrites
    substitutions: tuple[str, ...]

    def __post_init__(self) -> None:
        if self.model not in ("scripted", "none") or self.state_writes not in (
            "isolated_local_pg",
            "none",
        ):
            raise InvalidValue("unsupported declared effect")
        require_feature_eval_tuple(self.substitutions, "declared substitutions", nonempty=False)

    @property
    def real_effects(self) -> bool:
        return self.state_writes != "none"


@dataclass(frozen=True)
class TrustedProductPathFixture:
    """Server-approved synthetic fixture, never deserialized from a request payload."""

    principal: AuthenticatedEvalPrincipal
    case: FeatureEvalCaseV1
    candidate: EvalCandidateManifestV1
    environment_ref: str
    approval_ref: str
    database_name: str
    expires_at: datetime
    effects: DeclaredEffects
    pinned_now: datetime | None = None

    def __post_init__(self) -> None:
        require_feature_eval_ref(self.environment_ref, "environment_ref")
        require_feature_eval_ref(self.approval_ref, "approval_ref")
        if not self.database_name.startswith(ISOLATED_DATABASE_PREFIX):
            raise InvalidValue("evaluation database must be a dedicated isolated database")
        pinned = self.case.clock_fixture_ref == PINNED_CLOCK_REF
        if pinned != (self.pinned_now is not None) or (
            self.pinned_now is not None and self.pinned_now.tzinfo is None
        ):
            raise InvalidValue("a pinned clock case requires one timezone-aware server time")


@dataclass(frozen=True)
class StateFact:
    name: str
    kind: FactKind
    epoch: int
    value: Any
    digest: str

    @property
    def ref(self) -> str:
        return f"{self.kind}:{self.name}:{self.digest[:16]}"


def _digest(value: Any) -> str:
    text = json.dumps(value, sort_keys=True, separators=(",", ":"), default=str, ensure_ascii=False)
    return hashlib.sha256(text.encode()).hexdigest()


class StateProbe:
    """Records product actions and the facts read around them; judges only from those facts."""

    def __init__(
        self,
        conn: Any,
        assertions: tuple[str, ...],
        clock: Callable[[], datetime] | None,
    ) -> None:
        self._conn, self._assertions, self._clock = conn, assertions, clock
        self._facts: dict[str, StateFact] = {}
        self._acts: list[tuple[ProductAct, str]] = []
        self._verdicts: dict[str, OracleResult] = {}
        self._elapsed_ms: dict[str, int] = {}
        self._epoch = 0

    @property
    def acts(self) -> tuple[tuple[ProductAct, str], ...]:
        return tuple(self._acts)

    @property
    def verdicts(self) -> Mapping[str, OracleResult]:
        return dict(self._verdicts)

    @property
    def elapsed_ms(self) -> tuple[tuple[str, int], ...]:
        return tuple(self._elapsed_ms.items())

    @property
    def receipt_refs(self) -> tuple[str, ...]:
        return tuple(f.ref for f in self._facts.values() if f.kind == "receipt")

    def final_state_ref(self) -> str | None:
        """Digest of every state fact read after the last product action, or None."""
        final = sorted(
            (f.name, f.digest)
            for f in self._facts.values()
            if f.kind == "state" and f.epoch == self._epoch and self._acts
        )
        return "state:" + _digest(final)[:32] if final else None

    def _add(self, name: str, kind: FactKind, value: Any) -> Any:
        if not isinstance(name, str) or _FACT_NAME.fullmatch(name) is None:
            raise InvalidValue("fact name must be a short lowercase identifier")
        if name in self._facts:
            raise InvalidValue("fact names are read once per attempt")
        self._facts[name] = StateFact(name, kind, self._epoch, value, _digest(value))
        return value

    def read(self, name: str, sql: str, params: tuple[Any, ...] = ()) -> tuple[dict[str, Any], ...]:
        """Read persisted rows through the isolated reader; the statement must be read-only."""
        statement = sql.strip().rstrip(";")
        if (
            not statement.lower().startswith(("select", "with"))
            or ";" in statement
            or _WRITING_SQL.search(statement)
        ):
            raise InvalidValue("oracle reads are read-only single statements")
        raw = self._conn.execute(sql, params).fetchall()
        if any(not isinstance(row, Mapping) for row in raw):
            raise InvalidValue("reader must return mapping rows")
        rows = tuple(dict(row) for row in raw)
        self._add(name, "state", rows)
        return rows

    def record(self, name: str, value: Any, *, kind: FactKind = "state") -> Any:
        """Keep an observed API response or receipt as a fact at the current epoch."""
        if kind not in ("state", "receipt"):
            raise InvalidValue("fact kind must be state or receipt")
        _digest(value)  # must be serializable
        return self._add(name, kind, value)

    def act(self, kind: ProductAct, label: str, fn: Callable[[], _T]) -> _T:
        """Run one product entry point; facts read earlier no longer back a verdict."""
        if kind not in ("admit", "execute"):
            raise InvalidValue("product action must be admit or execute")
        started = time.perf_counter()
        try:
            return fn()
        finally:
            self._acts.append((kind, label))
            self._epoch += 1
            spent = int((time.perf_counter() - started) * 1000)
            self._elapsed_ms[f"{kind}_ms"] = self._elapsed_ms.get(f"{kind}_ms", 0) + spent

    def value(self, name: str) -> dict[str, Any]:
        """The recorded mapping value of a fact, or an empty mapping for any other shape."""
        fact = self._facts.get(name)
        if fact is None:
            raise InvalidValue("fact was never read")
        return fact.value if isinstance(fact.value, dict) else {}

    def now(self) -> datetime:
        if self._clock is None:
            raise InvalidValue("case uses the database clock; read it with probe.read")
        return self._clock()

    def _cited(self, names: tuple[str, ...]) -> list[StateFact]:
        if not names:
            raise InvalidValue("a verdict must cite the facts it rests on")
        facts = []
        for name in names:
            fact = self._facts.get(name)
            if fact is None:
                raise InvalidValue("verdict cites a fact that was never read")
            facts.append(fact)
        return facts

    def require_initial(self, passed: bool, *fact_names: str) -> None:
        if self._acts:
            raise InvalidValue("the initial state is checked before any product action")
        self._cited(fact_names)
        if passed is not True:
            raise PermissionDenied("registered fixture is not in its initial state")

    def check(self, assertion_ref: str, passed: bool, *fact_names: str) -> None:
        if assertion_ref not in self._assertions or assertion_ref in self._verdicts:
            raise InvalidValue("verdict must be for one required, unjudged assertion")
        if type(passed) is not bool:
            raise InvalidValue("a verdict is a boolean predicate result")
        if not self._acts:
            raise InvalidValue("no verdict before a product action")
        facts = self._cited(fact_names)
        if any(f.epoch != self._epoch for f in facts):
            raise InvalidValue("verdict cites a fact read before the last product action")
        evidence = "state:" + _digest(sorted((f.name, f.digest) for f in facts))[:32]
        self._verdicts[assertion_ref] = OracleResult(
            assertion_ref, "passed" if passed else "failed", evidence
        )


@dataclass(frozen=True)
class ProductPathScript:
    """The three phases of one feature scenario, supplied by trusted composition.

    baseline reads and requires the initial state; run performs the product actions through
    `probe.act`; judge reads the resulting state and calls `probe.check` per required assertion.
    """

    baseline: Callable[[StateProbe], None]
    run: Callable[[StateProbe], None]
    judge: Callable[[StateProbe], None]
    required_acts: tuple[ProductAct, ...] = ("admit", "execute")


class ProductPathScenario:
    def __init__(
        self,
        *,
        fixture: TrustedProductPathFixture,
        reader: Callable[[], AbstractContextManager[Any]],
        script: ProductPathScript,
        assert_current: Callable[[], None],
    ) -> None:
        self._fixture, self._reader, self._script = fixture, reader, script
        self._assert_current = assert_current

    def resolve(
        self,
        *,
        principal: AuthenticatedEvalPrincipal,
        case: FeatureEvalCaseV1,
        candidate: EvalCandidateManifestV1,
        executor_approval_ref: str,
        environment_ref: str,
    ) -> ResolvedScenarioFixture:
        fixture = self._fixture
        if (
            principal != fixture.principal
            or case != fixture.case
            or candidate != fixture.candidate
            or executor_approval_ref != fixture.approval_ref
            or environment_ref != fixture.environment_ref
            or fixture.expires_at.tzinfo is None
            or fixture.expires_at <= datetime.now(UTC)
        ):
            raise PermissionDenied("scenario differs from trusted current fixture binding")
        effects = fixture.effects
        if not set(effects.substitutions) <= set(candidate.substitution_manifest):
            raise PermissionDenied("declared substitution is not pinned in the candidate manifest")
        if effects.model == "scripted" and SCRIPTED_MODEL_SUBSTITUTION not in effects.substitutions:
            raise PermissionDenied("a scripted model must declare substitution:scripted-model")
        self._assert_current()
        return ResolvedScenarioFixture(
            principal.principal_ref,
            principal.tenant_id,
            case.case_id,
            case.case_revision,
            case.content_digest,
            candidate.candidate_id,
            environment_ref,
            case.fixture_refs,
            fixture.approval_ref,
        )

    def binding(self) -> ScenarioExecutorBinding:
        case = self._fixture.case
        return ScenarioExecutorBinding(
            case.case_id,
            case.case_revision,
            case.content_digest,
            self._fixture.approval_ref,
            "isolated_application",
            self.execute,
        )

    @contextmanager
    def _isolated(self) -> Iterator[Any]:
        with self._reader() as conn:
            info = conn.info
            hostaddr = getattr(info, "hostaddr", "")
            if (
                info.host not in _LOOPBACK
                or (hostaddr and hostaddr not in {"127.0.0.1", "::1"})
                or info.dbname != self._fixture.database_name
                or not info.dbname.startswith(ISOLATED_DATABASE_PREFIX)
            ):
                raise PermissionDenied("scenario requires its approved isolated loopback database")
            yield conn

    def execute(self, context: ScenarioExecutionContext) -> FeatureEvalObservationV1:
        fixture, case, script = self._fixture, context.case, self._script
        self.resolve(
            principal=context.principal,
            case=case,
            candidate=context.candidate,
            executor_approval_ref=context.fixture.executor_approval_ref,
            environment_ref=context.environment_ref,
        )
        pinned = fixture.pinned_now
        clock = (lambda: pinned) if pinned is not None else None
        errors: list[str] = []
        with self._isolated() as conn:
            probe = StateProbe(conn, case.required_assertions, clock)
            script.baseline(probe)
            if probe.acts:
                raise InvalidValue("the baseline phase performs no product action")
            self._assert_current()
            try:
                script.run(probe)
            except (InvalidValue, PermissionDenied):
                raise
            except Exception as exc:
                errors.append("run_exception:" + type(exc).__name__)
            performed = {kind for kind, _ in probe.acts}
            missing = [kind for kind in script.required_acts if kind not in performed]
            errors.extend(f"missing_act:{kind}" for kind in missing)
            if not errors:
                script.judge(probe)
        verdicts = probe.verdicts
        oracle_results = tuple(
            verdicts.get(ref) or OracleResult(ref, "unknown") for ref in case.required_assertions
        )
        if not errors and any(r.status == "unknown" for r in oracle_results):
            errors.append("oracle_missing")
        effects = fixture.effects
        return FeatureEvalObservationV1(
            candidate_ref=context.candidate.candidate_id,
            case_id=case.case_id,
            case_revision=case.case_revision,
            case_digest=case.content_digest,
            repetition_id=context.repetition_id,
            environment_ref=context.environment_ref,
            observed_state_ref=probe.final_state_ref(),
            receipt_refs=probe.receipt_refs,
            trace_binding_refs=(),
            oracle_results=oracle_results,
            judge_results=(),
            evaluation_scope="isolated_application",
            substitutions=context.candidate.substitution_manifest,
            skipped_checks=(),
            cost_by_currency=(),
            unknown_cost=True,
            latency_breakdown=probe.elapsed_ms,
            error_codes=tuple(errors),
            gate_refs=(fixture.approval_ref,),
            real_model=False,
            real_data=False,
            real_effects=effects.real_effects,
        )
