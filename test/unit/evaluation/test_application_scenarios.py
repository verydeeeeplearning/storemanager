from dataclasses import replace

import pytest
from src.domain.errors import InvalidValue, PermissionDenied
from src.domain.interfaces.ports import FeatureEvalObservationV1, OracleResult
from src.infrastructure.evaluation.application_scenarios import (
    ApplicationScenarioRunner,
    AuthenticatedEvalPrincipal,
    ResolvedScenarioFixture,
    ScenarioExecutorBinding,
)
from test.unit.evaluation.test_feature_evaluation import candidate, case, registry


def observation(context):
    return FeatureEvalObservationV1(
        candidate_ref=context.candidate.candidate_id,
        case_id=context.case.case_id,
        case_revision=context.case.case_revision,
        case_digest=context.case.content_digest,
        repetition_id=context.repetition_id,
        environment_ref=context.environment_ref,
        observed_state_ref="state:observed",
        receipt_refs=("receipt:local",),
        trace_binding_refs=(),
        oracle_results=tuple(
            OracleResult(ref, "passed", "evidence:local")
            for ref in context.case.required_assertions
        ),
        judge_results=(),
        evaluation_scope="protocol_double",
        substitutions=context.candidate.substitution_manifest,
        skipped_checks=(),
        cost_by_currency=(),
        unknown_cost=False,
        latency_breakdown=(("active_ms", 1),),
        error_codes=(),
        gate_refs=(),
        real_model=False,
        real_data=False,
        real_effects=False,
    )


class Resolver:
    def __init__(self, tenant="tenant-a"):
        self.tenant = tenant
        self.calls = []

    def resolve(self, *, principal, case, candidate, executor_approval_ref, environment_ref):
        self.calls.append((principal, executor_approval_ref))
        if principal.authentication_ref != "auth:valid":
            raise PermissionDenied("evaluation principal is not authenticated")
        return ResolvedScenarioFixture(
            principal_ref=principal.principal_ref,
            tenant_id=self.tenant,
            case_id=case.case_id,
            case_revision=case.case_revision,
            case_digest=case.content_digest,
            candidate_ref=candidate.candidate_id,
            environment_ref=environment_ref,
            registered_fixture_refs=case.fixture_refs,
            executor_approval_ref=executor_approval_ref,
        )


def authored_registry():
    # A design slot id admits no content: the case must be authored (digest pinned) first.
    return registry().with_authored_cases((case(),))


def runner(execute=observation, resolver=None):
    return ApplicationScenarioRunner(
        registry=authored_registry(),
        fixture_resolver=resolver or Resolver(),
        executors=(
            ScenarioExecutorBinding(
                case_id="view-001.normal",
                case_revision="v1",
                case_digest=case().content_digest,
                approval_ref="approval:local-double",
                evaluation_scope="protocol_double",
                execute=execute,
            ),
        ),
    )


def run(active=None, principal=None, eval_case=None):
    return (active or runner()).run(
        case=eval_case or case(),
        candidate=candidate(),
        principal=principal
        or AuthenticatedEvalPrincipal("principal:eval", "tenant-a", "auth:valid"),
        repetition_id="first",
        environment_ref="env:local",
    )


def test_registered_design_slot_without_executor_stays_unavailable():
    active = ApplicationScenarioRunner(
        registry=authored_registry(), fixture_resolver=Resolver(), executors=()
    )
    result = run(active)
    assert not result.passes(case())
    assert result.error_codes == ("unsupported_scenario",)
    assert active.authored_case_ids == ()
    assert active.executed_case_ids == ()


def test_approved_protocol_double_is_explicit_and_does_not_enable_workload():
    active = runner()
    result = run(active)
    assert result.passes(case())
    assert result.evaluation_scope == "protocol_double"
    assert not result.real_model and not result.real_data and not result.real_effects
    assert active.authored_case_ids == ("view-001.normal",)
    # A protocol double is not a product-path execution, so the slot is not executed.
    assert active.executed_case_ids == ()
    assert active.registry.supported_workloads == ()


@pytest.mark.parametrize("status", ["failed", "unknown", "skipped", "unavailable"])
def test_nonpassed_or_missing_required_oracle_cannot_be_offset_by_judge(status):
    def execute(context):
        value = observation(context)
        return replace(
            value,
            oracle_results=(OracleResult(context.case.required_assertions[0], status),),
            judge_results=(OracleResult("rubric:v1", "passed", "evidence:judge"),),
        )

    assert not run(runner(execute)).passes(case())


def test_missing_required_assertion_even_with_all_returned_results_passed():
    assert not run(runner(lambda c: replace(observation(c), oracle_results=()))).passes(case())


def test_fixture_authority_is_authenticated_and_cross_tenant_blocks_executor():
    called = []

    def execute(context):
        called.append(context)
        return observation(context)

    with pytest.raises(PermissionDenied):
        run(
            runner(execute),
            AuthenticatedEvalPrincipal("principal:eval", "tenant-a", "auth:invalid"),
        )
    with pytest.raises(PermissionDenied):
        run(runner(execute, Resolver("tenant-b")))
    assert called == []


def test_wrong_pins_scope_and_duplicate_attempt_are_rejected():
    with pytest.raises(InvalidValue):
        run(runner(lambda c: replace(observation(c), candidate_ref="candidate:other")))
    with pytest.raises(InvalidValue):
        run(runner(lambda c: replace(observation(c), evaluation_scope="isolated_application")))
    active = runner()
    run(active)
    with pytest.raises(InvalidValue):
        run(active)


def test_candidate_dataset_and_case_canonical_scope_are_checked_before_execution():
    with pytest.raises(InvalidValue):
        run(eval_case=replace(case(), dataset_content_digest="b" * 64))
    with pytest.raises(InvalidValue):
        run(eval_case=replace(case(), canonical_ids=("F02",)))


def test_case_assertion_or_fixture_change_requires_new_executor_review():
    with pytest.raises(InvalidValue):
        run(eval_case=replace(case(), expected_state_assertions=("state:weaker",)))
    with pytest.raises(InvalidValue):
        run(eval_case=replace(case(), clock_fixture_ref="clock:different"))


def test_semantic_judge_must_match_case_rubric_and_cannot_replace_hard_oracle():
    semantic_case = replace(case(), semantic_rubric_ref="rubric:v1", no_judge_scope=False)
    result = replace(run(), case_digest=semantic_case.content_digest)
    assert not result.passes(semantic_case)
    wrong = replace(result, judge_results=(OracleResult("rubric:wrong", "passed", "evidence:j"),))
    assert not wrong.passes(semantic_case)
    correct = replace(result, judge_results=(OracleResult("rubric:v1", "passed", "evidence:j"),))
    assert correct.passes(semantic_case)
    missing = replace(correct, oracle_results=correct.oracle_results[:-1])
    assert not missing.passes(semantic_case)


def test_extra_security_case_requires_explicit_registration_and_reviewed_executor():
    extra = replace(case(), case_id="view-001.security.cross-tenant", case_revision="v2")
    catalog = registry()
    with pytest.raises(InvalidValue):
        catalog.validate_case(extra)
    binding = ScenarioExecutorBinding(
        case_id=extra.case_id,
        case_revision=extra.case_revision,
        case_digest=extra.content_digest,
        approval_ref="approval:security-double",
        evaluation_scope="protocol_double",
        execute=observation,
    )
    with pytest.raises(InvalidValue):
        ApplicationScenarioRunner(
            registry=catalog,
            fixture_resolver=Resolver(),
            executors=(binding,),
        )
    authored = catalog.with_authored_cases((extra,))
    assert len(authored.scenario_ids) == 142
    assert len(authored.registered_case_ids) == 143
    assert authored.authored_case_ids == (extra.case_id,)
    active = ApplicationScenarioRunner(
        registry=authored,
        fixture_resolver=Resolver(),
        executors=(binding,),
    )
    result = run(active, eval_case=extra)
    assert result.passes(extra) and result.evaluation_scope == "protocol_double"
    assert authored.supported_workloads == ()
    with pytest.raises(InvalidValue):
        authored.validate_case(replace(extra, case_revision="v3"))
    with pytest.raises(InvalidValue):
        authored.validate_case(replace(extra, clock_fixture_ref="clock:tampered"))


def test_semantic_only_evidence_cannot_claim_effects_even_without_runner():
    result = run()
    with pytest.raises(InvalidValue):
        replace(result, evaluation_scope="sdk_semantic", real_effects=True)
    semantic = replace(result, evaluation_scope="sdk_semantic", real_model=True)
    assert semantic.real_model and not semantic.real_effects
    application = replace(result, evaluation_scope="isolated_application", real_effects=True)
    assert application.passes(case())


def test_semantic_executor_cannot_return_effectful_evidence():
    binding = ScenarioExecutorBinding(
        case_id=case().case_id,
        case_revision=case().case_revision,
        case_digest=case().content_digest,
        approval_ref="approval:semantic",
        evaluation_scope="sdk_semantic",
        execute=lambda context: replace(
            observation(context),
            evaluation_scope="sdk_semantic",
            real_effects=True,
        ),
    )
    active = ApplicationScenarioRunner(
        registry=authored_registry(),
        fixture_resolver=Resolver(),
        executors=(binding,),
    )
    with pytest.raises(InvalidValue):
        run(active)
