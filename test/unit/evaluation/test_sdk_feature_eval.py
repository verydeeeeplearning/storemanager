"""Local SDK evaluate adapter: no network, ref-only examples, server-owned facts.

The installed langsmith 0.10.18 `evaluate(..., upload_results=False)` runs the target and the
evaluators locally. These tests pin that the adapter never leaves that mode, never lets SDK
feedback, cost or latency decide promotion, and keeps the uploader behind a port.
"""

import socket
from dataclasses import replace

import pytest
from src.domain.errors import InvalidValue
from src.infrastructure.evaluation import sdk_feature_eval
from src.infrastructure.evaluation.feature_promotion import (
    FeatureEvalRunContractV1,
    judge_feature_promotion,
)
from src.infrastructure.evaluation.sdk_feature_eval import (
    ArmUploadRecord,
    offline_client,
    run_arm_with_sdk,
)
from test.unit.evaluation.test_feature_gate_mapping import fixtures


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    attempts = []

    def refuse(*args, **kwargs):
        attempts.append(args)
        raise AssertionError("evaluation attempted a network call")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    yield attempts
    assert attempts == []


def contract_and_arms(n=50):
    data = fixtures(n)
    contract = FeatureEvalRunContractV1(
        cases=data["cases"],
        baseline_manifest=data["baseline_manifest"],
        candidate_manifest=data["candidate_manifest"],
        thresholds=data["thresholds"],
        observation_started_at=data["observation_started_at"],
        observation_ended_at=data["observation_ended_at"],
    )
    return data, contract


class Replay:
    """Executor and resolver double replaying the pre-built server-verified rows."""

    def __init__(self, runs, *, fail_case=None, cost_override=None):
        self.by_case = {r.observation.case_id: r for r in runs}
        self.fail_case = fail_case
        self.cost_override = cost_override
        self.executed = []

    def execute(self, case):
        self.executed.append(case.case_id)
        if case.case_id == self.fail_case:
            raise TimeoutError("secret provider detail must not reach logs")
        return self.by_case[case.case_id].observation

    def resolve(self, observation):
        row = self.by_case[observation.case_id]
        if self.cost_override is not None:
            row = replace(
                row,
                observation=replace(
                    row.observation, cost_by_currency=(("KRW", self.cost_override),)
                ),
            )
        return row


class Uploader:
    def __init__(self, fail=False):
        self.records = []
        self.fail = fail

    def upload(self, record):
        self.records.append(record)
        if self.fail:
            raise ConnectionError("upload target unavailable")


def run_arm(contract, manifest, replay, **kwargs):
    return run_arm_with_sdk(
        contract=contract,
        manifest=manifest,
        role=kwargs.pop("role", "candidate"),
        execute=replay.execute,
        resolve_source=replay.resolve,
        client=offline_client(),
        **kwargs,
    )


def test_each_frozen_case_runs_exactly_once_locally_and_comes_back_as_server_rows(no_network):
    data, contract = contract_and_arms()
    replay = Replay(data["candidate_runs"])
    arm = run_arm(contract, contract.candidate_manifest, replay)
    assert sorted(replay.executed) == sorted(c.case_id for c in data["cases"])
    assert len(replay.executed) == 50
    assert {r.observation.case_id for r in arm.runs} == {c.case_id for c in data["cases"]}
    assert arm.incomplete_case_ids == ()
    assert arm.population_digest == contract.population_digest
    assert arm.upload_status == "not_requested"
    assert no_network == []


def test_evaluate_is_called_without_upload_and_without_repetition_or_concurrency(monkeypatch):
    calls = []
    real = sdk_feature_eval.evaluate

    def spy(target, /, **kwargs):
        calls.append(kwargs)
        return real(target, **kwargs)

    monkeypatch.setattr(sdk_feature_eval, "evaluate", spy)
    data, contract = contract_and_arms()
    run_arm(contract, contract.candidate_manifest, Replay(data["candidate_runs"]))
    assert len(calls) == 1
    assert calls[0]["upload_results"] is False
    assert calls[0]["num_repetitions"] == 1
    assert calls[0]["max_concurrency"] == 0
    assert calls[0]["blocking"] is True


def test_sdk_examples_carry_references_only_and_are_deterministic(monkeypatch):
    seen = []
    real = sdk_feature_eval.evaluate

    def spy(target, /, **kwargs):
        seen.append(list(kwargs["data"]))
        return real(target, **kwargs)

    monkeypatch.setattr(sdk_feature_eval, "evaluate", spy)
    data, contract = contract_and_arms()
    run_arm(contract, contract.candidate_manifest, Replay(data["candidate_runs"]))
    run_arm(contract, contract.baseline_manifest, Replay(data["baseline_runs"]), role="baseline")
    first, second = seen
    assert [e.id for e in first] == [e.id for e in second]
    assert len({e.id for e in first}) == 50
    for example in first:
        assert set(example.inputs) == {"case_id", "case_revision", "case_digest"}
        assert set(example.outputs) == {"required_assertions"}
        assert all(a.count(":") >= 1 for a in example.outputs["required_assertions"])
        assert (
            example.metadata["dataset_content_digest"]
            == contract.candidate_manifest.dataset_content_digest
        )


def test_executor_failure_is_incomplete_not_failed_and_does_not_leak_the_message(caplog):
    data, contract = contract_and_arms()
    failing = data["cases"][3].case_id
    arm = run_arm(
        contract, contract.candidate_manifest, Replay(data["candidate_runs"], fail_case=failing)
    )
    assert arm.incomplete_case_ids == (failing,)
    assert arm.error_codes == ("TimeoutError",)
    assert len(arm.runs) == 49
    assert "secret provider detail" not in caplog.text
    result = judge_feature_promotion(
        contract,
        baseline=run_arm(
            contract, contract.baseline_manifest, Replay(data["baseline_runs"]), role="baseline"
        ),
        candidate=arm,
        baseline_eval_run_ref=data["baseline_eval_run_ref"],
        candidate_eval_run_ref=data["candidate_eval_run_ref"],
    )
    assert result.verdict == "hold"
    assert "incomplete_arm" in result.reason_codes


def test_resolver_rejection_marks_the_case_incomplete():
    data, contract = contract_and_arms()
    replay = Replay(data["candidate_runs"])
    target = data["cases"][0].case_id

    def resolve(observation):
        if observation.case_id == target:
            raise InvalidValue("source run is not in the server record")
        return replay.resolve(observation)

    arm = run_arm_with_sdk(
        contract=contract,
        manifest=contract.candidate_manifest,
        role="candidate",
        execute=replay.execute,
        resolve_source=resolve,
        client=offline_client(),
    )
    assert arm.incomplete_case_ids == (target,)


def test_end_to_end_local_flow_promotes_only_through_the_judgement():
    data, contract = contract_and_arms()
    result = judge_feature_promotion(
        contract,
        baseline=run_arm(
            contract, contract.baseline_manifest, Replay(data["baseline_runs"]), role="baseline"
        ),
        candidate=run_arm(contract, contract.candidate_manifest, Replay(data["candidate_runs"])),
        baseline_eval_run_ref=data["baseline_eval_run_ref"],
        candidate_eval_run_ref=data["candidate_eval_run_ref"],
    )
    assert result.verdict == "go"
    assert result.mapping.baseline_passed == 40
    assert result.mapping.candidate_passed == 50


def test_cost_comes_from_the_resolver_rows_not_from_the_executor_observation():
    data, contract = contract_and_arms()
    expensive = Replay(data["candidate_runs"], cost_override=11)
    result = judge_feature_promotion(
        contract,
        baseline=run_arm(
            contract, contract.baseline_manifest, Replay(data["baseline_runs"]), role="baseline"
        ),
        candidate=run_arm(contract, contract.candidate_manifest, expensive),
        baseline_eval_run_ref=data["baseline_eval_run_ref"],
        candidate_eval_run_ref=data["candidate_eval_run_ref"],
    )
    assert result.verdict == "no_go"
    assert "cost_over_limit" in result.reason_codes


def test_uploader_sits_behind_a_port_receives_refs_only_and_cannot_change_the_verdict():
    data, contract = contract_and_arms()
    baseline = run_arm(
        contract, contract.baseline_manifest, Replay(data["baseline_runs"]), role="baseline"
    )
    plain = judge_feature_promotion(
        contract,
        baseline=baseline,
        candidate=run_arm(contract, contract.candidate_manifest, Replay(data["candidate_runs"])),
        baseline_eval_run_ref=data["baseline_eval_run_ref"],
        candidate_eval_run_ref=data["candidate_eval_run_ref"],
    )
    ok, broken = Uploader(), Uploader(fail=True)
    uploaded = run_arm(
        contract, contract.candidate_manifest, Replay(data["candidate_runs"]), uploader=ok
    )
    failed = run_arm(
        contract, contract.candidate_manifest, Replay(data["candidate_runs"]), uploader=broken
    )
    assert uploaded.upload_status == "uploaded"
    assert failed.upload_status == "failed"
    assert len(ok.records) == len(broken.records) == 1
    record = ok.records[0]
    assert isinstance(record, ArmUploadRecord)
    assert record.contract_digest == contract.contract_digest
    assert record.candidate_id == contract.candidate_manifest.candidate_id
    assert record.population_digest == contract.population_digest
    assert len(record.case_acceptance) == 50
    assert all(isinstance(a, bool) for _, a in record.case_acceptance)
    flat = repr(record)
    for forbidden in ("fixture:", "evidence:oracle", "state:verified", "env:local"):
        assert forbidden not in flat
    for arm in (uploaded, failed):
        again = judge_feature_promotion(
            contract,
            baseline=baseline,
            candidate=arm,
            baseline_eval_run_ref=data["baseline_eval_run_ref"],
            candidate_eval_run_ref=data["candidate_eval_run_ref"],
        )
        assert again.verdict == plain.verdict == "go"
        assert again.mapping == plain.mapping


def test_connection_smoke_labelled_rows_never_become_promotion_evidence():
    data, contract = contract_and_arms()
    smoke_rows = tuple(
        replace(
            r,
            observation=replace(
                r.observation,
                evaluation_scope="protocol_double",
                real_model=False,
                real_data=False,
            ),
        )
        for r in data["candidate_runs"]
    )
    result = judge_feature_promotion(
        contract,
        baseline=run_arm(
            contract, contract.baseline_manifest, Replay(data["baseline_runs"]), role="baseline"
        ),
        candidate=run_arm(contract, contract.candidate_manifest, Replay(smoke_rows)),
        baseline_eval_run_ref=data["baseline_eval_run_ref"],
        candidate_eval_run_ref=data["candidate_eval_run_ref"],
    )
    assert result.verdict == "hold"
    assert "non_isolated_scope" in result.reason_codes


def test_adapter_refuses_manifest_that_is_not_one_of_the_contract_arms():
    data, contract = contract_and_arms()
    stranger = replace(contract.candidate_manifest, source_tree_digest="e" * 64)
    with pytest.raises(InvalidValue, match="contract"):
        run_arm(contract, stranger, Replay(data["candidate_runs"]))


def test_role_must_match_the_manifest_arm():
    data, contract = contract_and_arms()
    with pytest.raises(InvalidValue, match="role"):
        run_arm(
            contract, contract.baseline_manifest, Replay(data["baseline_runs"]), role="candidate"
        )
