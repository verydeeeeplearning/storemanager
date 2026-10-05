"""Private selection state contracts; not evidence of PostgreSQL atomicity."""

import json
from dataclasses import asdict, replace
from datetime import date
from hashlib import sha256
from types import SimpleNamespace
from uuid import uuid4

import pytest
from src.application.use_cases.manager_intent_families import ManagerIntentFamilies
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_intent import intent_preview_hash
from src.domain.entities.manager_intent_family import (
    ManagerIntentCorrectionRequest,
    ManagerIntentFamilyAdoptionReceipt,
    adopt_intent_candidate,
    canonical_correction_body,
    correction_request_hash,
    family_preview_hash,
    require_family_access,
    require_family_head,
    require_family_reservation,
)
from src.domain.entities.manager_responsibility import ManagerContractConflict
from src.domain.errors import InvalidValue, PermissionDenied

from test.unit.domain.test_manager_intent_families import scenario as scenario


class FamilyFake:
    def __init__(self, values):
        self.family, candidate, source, _, _ = values
        self.candidates, self.reservations = {}, {}
        self.register_candidate(candidate, source)
        self.history, self.commands = [], {}

    def register_candidate(self, candidate, source):
        self.candidates[candidate.intent_id] = candidate, source
        self.reservations[candidate.intent_id] = self.family

    def get(self, intent_id, access, *, now):
        require_family_access(self.family, access, now)
        return self.family

    def adopt(self, request, access, *, idempotency_key, now):
        require_family_access(self.family, access, now)
        digest = sha256(
            json.dumps(asdict(request), sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
        command = (access.actor_id, idempotency_key)
        if command in self.commands:
            prior = self.commands[command]
            if prior.request_hash != digest:
                raise ManagerContractConflict("changed replay")
            return prior
        candidate, source = self.candidates[request.candidate_intent_id]
        prepared = self.reservations[candidate.intent_id]
        require_family_reservation(
            self.family,
            expected_logical_version=prepared.logical_version,
            expected_head_intent_id=prepared.head_intent_id,
            expected_head_preview_hash=prepared.head_preview_hash,
            expected_family_preview_hash=family_preview_hash(prepared),
        )
        selected = adopt_intent_candidate(
            family=self.family,
            candidate=candidate,
            source=source,
            access=access,
            request=request,
            now=now,
        )
        receipt = ManagerIntentFamilyAdoptionReceipt(
            str(uuid4()),
            self.family.family_id,
            selected.logical_version,
            candidate.intent_id,
            intent_preview_hash(candidate),
            digest,
            now,
        )
        self.family = selected
        self.history.append(receipt)
        self.commands[command] = receipt
        return receipt


def service(values):
    fake = FamilyFake(values)
    resolved = []
    access = values[3]

    def resolve(identity):
        resolved.append(identity)
        return access

    identity = ProductIdentity(access.tenant_id, access.actor_id, access.role)
    return (
        ManagerIntentFamilies(
            fake, SimpleNamespace(resolve=resolve), now=lambda: values[1].created_at
        ),
        fake,
        resolved,
        identity,
    )


def test_human_adoption_rechecks_access_and_exact_replay_has_one_history(scenario):
    usecase, fake, resolved, identity = service(scenario)
    first = usecase.adopt(identity, scenario[-1], idempotency_key="human:first")
    assert usecase.adopt(identity, scenario[-1], idempotency_key="human:first") == first
    assert len(fake.history) == 1 and fake.family.logical_version == 2
    assert resolved == [identity, identity]
    assert fake.family.head_intent_id == scenario[1].intent_id
    with pytest.raises(ManagerContractConflict):
        require_family_head(
            fake.family, scenario[0].original.intent_id, scenario[0].head_preview_hash
        )


def test_old_replay_cannot_rewind_after_a_later_human_selection(scenario):
    usecase, fake, _, identity = service(scenario)
    first = usecase.adopt(identity, scenario[-1], idempotency_key="first")
    candidate = replace(scenario[1], intent_id=str(uuid4()), source_message_id=str(uuid4()))
    source = replace(scenario[2], message_id=candidate.source_message_id, sequence=3)
    fake.register_candidate(candidate, source)
    second_request = replace(
        scenario[-1],
        expected_logical_version=2,
        expected_head_intent_id=fake.family.head_intent_id,
        expected_head_preview_hash=fake.family.head_preview_hash,
        family_preview_hash=family_preview_hash(fake.family),
        candidate_intent_id=candidate.intent_id,
        candidate_preview_hash=intent_preview_hash(candidate),
    )
    second = usecase.adopt(identity, second_request, idempotency_key="second")
    assert second.logical_version == 3
    assert usecase.adopt(identity, scenario[-1], idempotency_key="first") == first
    assert fake.family.head_intent_id == candidate.intent_id and fake.family.logical_version == 3
    assert fake.history == [first, second]


def test_same_key_different_candidate_does_not_mutate_head_or_history(scenario):
    usecase, fake, _, identity = service(scenario)
    usecase.adopt(identity, scenario[-1], idempotency_key="one")
    before = fake.family, tuple(fake.history)
    with pytest.raises(ManagerContractConflict):
        usecase.adopt(
            identity, replace(scenario[-1], candidate_preview_hash="e" * 64), idempotency_key="one"
        )
    assert (fake.family, tuple(fake.history)) == before


def test_late_candidate_prepared_for_old_head_is_not_adopted_with_a_fresh_cas(scenario):
    usecase, fake, _, identity = service(scenario)
    stale = replace(scenario[1], intent_id=str(uuid4()), source_message_id=str(uuid4()))
    stale_source = replace(scenario[2], message_id=stale.source_message_id, sequence=3)
    fake.register_candidate(stale, stale_source)
    usecase.adopt(identity, scenario[-1], idempotency_key="first")
    fresh_cas = replace(
        scenario[-1],
        expected_logical_version=2,
        expected_head_intent_id=fake.family.head_intent_id,
        expected_head_preview_hash=fake.family.head_preview_hash,
        family_preview_hash=family_preview_hash(fake.family),
        candidate_intent_id=stale.intent_id,
        candidate_preview_hash=intent_preview_hash(stale),
    )
    with pytest.raises(ManagerContractConflict):
        usecase.adopt(identity, fresh_cas, idempotency_key="late:old-basis")
    assert fake.family.logical_version == 2 and len(fake.history) == 1


def test_revoked_full_scope_and_expired_private_history_cannot_replay(scenario):
    fake = FamilyFake(scenario)
    fake.adopt(scenario[-1], scenario[3], idempotency_key="one", now=scenario[1].created_at)
    with pytest.raises(PermissionDenied):
        fake.adopt(
            scenario[-1],
            replace(scenario[3], authorized_store_ids=frozenset()),
            idempotency_key="one",
            now=scenario[1].created_at,
        )
    with pytest.raises(PermissionDenied):
        fake.adopt(scenario[-1], scenario[3], idempotency_key="one", now=scenario[0].expires_at)


def request(scenario):
    family = scenario[0]
    return ManagerIntentCorrectionRequest(
        family.original.intent_id,
        1,
        family.head_intent_id,
        family.head_preview_hash,
        3,
        str(uuid4()),
        family.original.payload.scope.store_id,
        date(2026, 10, 4),
        family.original.payload.target_refs,
        "해당 영업일 공고 자료의 누락 조건을 확인합니다.",
    )


def test_canonical_preparation_names_human_selected_store_date_targets_and_whole_goal(scenario):
    value = request(scenario)
    body = canonical_correction_body(value)
    assert value.store_id in body and "2026-10-04" in body and value.target_refs[0] in body
    assert value.objective in body
    assert correction_request_hash(value) != correction_request_hash(
        replace(value, business_date=date(2026, 10, 3))
    )


def test_canonical_metadata_and_goal_share_the_existing_private_content_byte_budget(scenario):
    with pytest.raises(InvalidValue):
        replace(request(scenario), objective="a" * 1990)


@pytest.mark.parametrize(
    "field,value",
    [
        ("objective", ""),
        ("objective", "a" * 4001),
        ("business_date", "어제"),
        ("expected_logical_version", True),
        ("target_refs", ()),
    ],
)
def test_partial_or_unbounded_preparation_metadata_fails_closed(scenario, field, value):
    with pytest.raises(InvalidValue):
        replace(request(scenario), **{field: value})
