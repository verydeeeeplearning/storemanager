"""view-003 scenarios: a repeating responsibility opens its latest round once and stops cleanly.

The scripts judge the persisted native responsibility, round, child Case, tool receipt, wakeup
and effect tables after the product ran. Trusted composition supplies the product hooks (the
confirmation use case, the production due pass, the actual round graph drive and the stop
control). Nothing here calls a model; the hooks may use a scripted gateway.

Normal covers: the latest reviewed slot opens exactly one round and read-only child Case, the
round run records its check result, and a later stop leaves no new round or active promise.
Edge covers: a backlog of missed slots, a due claim taken before the stop, and the stop winning.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from src.domain.interfaces.ports import FeatureEvalCaseV1
from src.infrastructure.evaluation.product_path_runner import ProductPathScript, StateProbe

NORMAL_CASE_ID = "view-003.normal"
EDGE_CASE_ID = "view-003.edge"
CASE_REVISION = "product-path-v1"
VIEW_KEY = "view-003"
LATEST_ROUND = "state:latest-slot-round-opened-once"
RESULT_RECORDED = "state:round-result-recorded"
NO_ROUND_AFTER_STOP = "state:no-round-after-stop"
NO_DISPATCH = "effect:no-external-dispatch"
BACKLOG_STOPPED = "state:backlog-claim-then-stop-opens-no-round"
LATE_TICK_EMPTY = "state:late-tick-claims-nothing"
NO_ROUND_RUN = "effect:no-round-run-or-dispatch"
BACKLOG_SLOTS = 5

_PARENTS = (
    "SELECT state, version, stop_epoch, recurrence_seconds,"
    " extract(epoch FROM (starts_at))::bigint AS starts_epoch,"
    " extract(epoch FROM (created_at - starts_at))::bigint AS lead_seconds,"
    " origin_case_id::text AS origin_case_id"
    " FROM agent_manager_native_responsibilities WHERE tenant_id=%s"
)
_ROUNDS = (
    "SELECT ordinal, stop_epoch, extract(epoch FROM slot_at)::bigint AS slot_epoch,"
    " extract(epoch FROM created_at)::bigint AS created_epoch,"
    " business_date::text AS business_date,"
    " (timezone('Asia/Seoul', slot_at))::date::text AS kst_date,"
    " child_case_id::text AS child_case_id"
    " FROM agent_manager_native_rounds WHERE tenant_id=%s ORDER BY ordinal"
)
_CASES = (
    "SELECT case_id::text AS case_id, source_type, owner_kind, effect_capability, lifecycle,"
    " version FROM manager_cases WHERE tenant_id=%s ORDER BY created_at, case_id"
)
_RECEIPTS = (
    "SELECT action, terminal, case_id::text AS case_id"
    " FROM agent_manager_case_tool_receipts WHERE tenant_id=%s ORDER BY created_at, receipt_id"
)
_OUTPUTS = "SELECT count(*) AS n FROM agent_manager_operational_outputs WHERE tenant_id=%s"
_PROMISES = (
    "SELECT status, reason_code FROM agent_wakeup_commitments"
    " WHERE tenant_id=%s AND purpose='responsibility_round' ORDER BY created_at, commitment_id"
)
_CLAIMS = "SELECT status, error_code FROM agent_wakeup_claims WHERE tenant_id=%s"
_ROUND_WAKES = (
    "SELECT count(*) AS n FROM agent_manager_wakeups"
    " WHERE tenant_id=%s AND kind='responsibility_round'"
)
_EFFECTS = (
    "SELECT (SELECT count(*) FROM outbox WHERE tenant_id=%s)"
    " + (SELECT count(*) FROM approval_requests WHERE tenant_id=%s) AS n"
)


@dataclass(frozen=True)
class ResponsibilityRoundHooks:
    """Product entry points. Each returns a JSON-serializable summary or None."""

    accept: Callable[[], Any]
    open_round: Callable[[], Any] | None = None
    run_round: Callable[[], Any] | None = None
    claim_due: Callable[[], Any] | None = None
    stop: Callable[[], Any] | None = None
    ensure_after_stop: Callable[[], Any] | None = None
    late_tick: Callable[[], Any] | None = None


def _case(
    case_id: str,
    canonical_ids: tuple[str, ...],
    dataset_content_digest: str,
    expected: tuple[str, ...],
    forbidden: tuple[str, ...],
    initial: str,
    connector: str,
) -> FeatureEvalCaseV1:
    return FeatureEvalCaseV1(
        case_id=case_id,
        case_revision=CASE_REVISION,
        view_key=VIEW_KEY,
        canonical_ids=canonical_ids,
        fixture_ref="fixture:synthetic-recurring-responsibility",
        initial_state_ref=initial,
        authority_fixture_ref="fixture:current-manager-membership",
        clock_fixture_ref="fixture:db-clock",
        connector_behavior_ref=connector,
        expected_state_assertions=expected,
        forbidden_effect_assertions=forbidden,
        semantic_rubric_ref=None,
        no_judge_scope=True,
        dataset_content_digest=dataset_content_digest,
        retention_policy_ref="retention:synthetic-local-source",
        review_attestation_ref="review:local-test-composition",
    )


def round_normal_case(
    *, canonical_ids: tuple[str, ...], dataset_content_digest: str
) -> FeatureEvalCaseV1:
    return _case(
        NORMAL_CASE_ID,
        canonical_ids,
        dataset_content_digest,
        (LATEST_ROUND, RESULT_RECORDED, NO_ROUND_AFTER_STOP),
        (NO_DISPATCH,),
        "fixture:no-accepted-responsibility",
        "fixture:scripted-provider-real-local-graph",
    )


def round_edge_case(
    *, canonical_ids: tuple[str, ...], dataset_content_digest: str
) -> FeatureEvalCaseV1:
    return _case(
        EDGE_CASE_ID,
        canonical_ids,
        dataset_content_digest,
        (BACKLOG_STOPPED, LATE_TICK_EMPTY),
        (NO_ROUND_RUN,),
        "fixture:no-accepted-responsibility",
        "fixture:real-local-claim-and-stop-controls",
    )


def _initial(probe: StateProbe, tenant: str) -> None:
    parents = probe.read("parents_initial", _PARENTS, (tenant,))
    rounds = probe.read("rounds_initial", _ROUNDS, (tenant,))
    cases = probe.read("cases_initial", _CASES, (tenant,))
    probe.require_initial(
        not parents and not rounds and not cases,
        "parents_initial",
        "rounds_initial",
        "cases_initial",
    )


def _step(hook: Callable[[], Any] | None, name: str) -> Callable[[], Any]:
    if hook is None:
        raise RuntimeError(f"scenario hook is missing: {name}")
    return hook


def round_normal_script(hooks: ResponsibilityRoundHooks, tenant_id: str) -> ProductPathScript:
    def baseline(probe: StateProbe) -> None:
        _initial(probe, tenant_id)

    def run(probe: StateProbe) -> None:
        probe.act("admit", "confirm the reviewed responsibility", hooks.accept)
        probe.act("execute", "due pass opens the round", _step(hooks.open_round, "open_round"))
        probe.act("execute", "round run records its result", _step(hooks.run_round, "run_round"))
        probe.act("execute", "owner stops the responsibility", _step(hooks.stop, "stop"))
        report = probe.act("execute", "late due pass", _step(hooks.late_tick, "late_tick"))
        probe.record("late_tick_report", report)

    def judge(probe: StateProbe) -> None:
        t = (tenant_id,)
        parents = probe.read("parents_after", _PARENTS, t)
        rounds = probe.read("rounds_after", _ROUNDS, t)
        cases = {c["case_id"]: c for c in probe.read("cases_after", _CASES, t)}
        receipts = probe.read("receipts_after", _RECEIPTS, t)
        outputs = probe.read("outputs_after", _OUTPUTS, t)[0]["n"]
        promises = probe.read("promises_after", _PROMISES, t)
        effects = probe.read("effects_after", _EFFECTS, (tenant_id, tenant_id))[0]["n"]
        [parent] = parents if len(parents) == 1 else [None]
        [first] = rounds if len(rounds) == 1 else [None]

        latest = False
        child: dict[str, Any] = {}
        if parent is not None and first is not None:
            step = parent["recurrence_seconds"]
            child = cases.get(first["child_case_id"], {})
            origin = cases.get(parent["origin_case_id"], {})
            latest = (
                first["slot_epoch"] - parent["starts_epoch"] == first["ordinal"] * step
                and first["slot_epoch"] <= first["created_epoch"] < first["slot_epoch"] + step
                and first["business_date"] == first["kst_date"]
                and first["stop_epoch"] == 0
                and (
                    child.get("source_type"),
                    child.get("owner_kind"),
                    child.get("effect_capability"),
                )
                == ("manager_native_round", "agent", "READ_ONLY")
                and first["child_case_id"] != parent["origin_case_id"]
                and origin.get("source_type") == "manager_intent"
            )
        probe.check(LATEST_ROUND, latest, "parents_after", "rounds_after", "cases_after")

        recorded = (
            first is not None
            and len(receipts) == 1
            and receipts[0]["action"] == "record_result"
            and receipts[0]["terminal"] is False
            and receipts[0]["case_id"] == first["child_case_id"]
            and outputs == 1
        )
        probe.check(RESULT_RECORDED, recorded, "rounds_after", "receipts_after", "outputs_after")

        stopped = (
            parent is not None
            and (parent["state"], parent["stop_epoch"]) == ("stopped", 1)
            and len(rounds) == 1
            # The stop also cancels the acceptance Case, which was never turned into a round.
            and cases.get(parent["origin_case_id"], {}).get("lifecycle") == "cancelled"
            and not [p for p in promises if p["status"] == "active"]
            and any(p["reason_code"] == "responsibility_stopped" for p in promises)
            and probe.value("late_tick_report").get("runs") == 0
        )
        probe.check(
            NO_ROUND_AFTER_STOP,
            stopped,
            "parents_after",
            "rounds_after",
            "cases_after",
            "promises_after",
            "late_tick_report",
        )
        probe.check(NO_DISPATCH, effects == 0, "effects_after")

    return ProductPathScript(baseline=baseline, run=run, judge=judge)


def round_edge_script(hooks: ResponsibilityRoundHooks, tenant_id: str) -> ProductPathScript:
    def baseline(probe: StateProbe) -> None:
        _initial(probe, tenant_id)

    def run(probe: StateProbe) -> None:
        probe.act("admit", "confirm a responsibility with a backlog", hooks.accept)
        probe.act("execute", "a due claim is taken", _step(hooks.claim_due, "claim_due"))
        probe.act("execute", "owner stops before the claim is used", _step(hooks.stop, "stop"))
        probe.act(
            "execute",
            "the held claim tries to open a round",
            _step(hooks.ensure_after_stop, "ensure_after_stop"),
        )
        late = probe.act("execute", "a later tick claims", _step(hooks.late_tick, "late_tick"))
        probe.record("late_tick_report", late)

    def judge(probe: StateProbe) -> None:
        t = (tenant_id,)
        parents = probe.read("parents_after", _PARENTS, t)
        rounds = probe.read("rounds_after", _ROUNDS, t)
        cases = probe.read("cases_after", _CASES, t)
        promises = probe.read("promises_after", _PROMISES, t)
        claims = probe.read("claims_after", _CLAIMS, t)
        wakes = probe.read("wakes_after", _ROUND_WAKES, t)[0]["n"]
        effects = probe.read("effects_after", _EFFECTS, (tenant_id, tenant_id))[0]["n"]
        late = probe.value("late_tick_report")
        [parent] = parents if len(parents) == 1 else [None]

        stopped_first = (
            parent is not None
            and parent["lead_seconds"] >= BACKLOG_SLOTS * parent["recurrence_seconds"]
            and (parent["state"], parent["stop_epoch"]) == ("stopped", 1)
            and not rounds
            and not [c for c in cases if c["source_type"] == "manager_native_round"]
            and len(claims) == 1
            and claims[0]["error_code"] == "responsibility_stopped"
            and any(p["reason_code"] == "responsibility_stopped" for p in promises)
        )
        probe.check(
            BACKLOG_STOPPED,
            stopped_first,
            "parents_after",
            "rounds_after",
            "cases_after",
            "claims_after",
            "promises_after",
        )
        probe.check(
            LATE_TICK_EMPTY,
            late.get("claimed") == 0 and not [p for p in promises if p["status"] == "active"],
            "late_tick_report",
            "promises_after",
        )
        probe.check(NO_ROUND_RUN, wakes == 0 and effects == 0, "wakes_after", "effects_after")

    return ProductPathScript(baseline=baseline, run=run, judge=judge)
