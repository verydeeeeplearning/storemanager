"""PLAN_68B U04: review restore is read-only and hides foreign or missing messages."""

from types import SimpleNamespace

import pytest
from src.application.use_cases.manager_intents import ManagerIntents
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.manager_intent_acceptance import ManagerIntentDismissRequest
from src.domain.errors import InvalidValue, PermissionDenied

from test.unit.domain.test_manager_conversation_contracts import NOW, OWNER, TENANT, access

IDENTITY = ProductIdentity(TENANT, OWNER, "owner")
MESSAGE = "00000000-0000-4000-8000-000000000021"


class Drafts:
    def __init__(self, result):
        self.result, self.calls = result, []

    def review_drafts(self, message_id, granted, *, now):
        self.calls.append((message_id, granted, now))
        return self.result

    def for_message(self, *args, **kwargs):
        raise AssertionError("review must not take the processing lock")


def service(result):
    drafts = Drafts(result)
    resolver = SimpleNamespace(resolve=lambda identity: access())
    return ManagerIntents(drafts, SimpleNamespace(), resolver, now=lambda: NOW), drafts


def test_review_restore_uses_the_current_access_and_returns_drafts_in_order():
    value, drafts = service(("first", "second"))
    assert value.review_drafts(IDENTITY, MESSAGE) == ("first", "second")
    assert drafts.calls == [(MESSAGE, access(), NOW)]


def test_a_message_without_drafts_yet_is_an_empty_review_not_an_error():
    value, _ = service(())
    assert value.review_drafts(IDENTITY, MESSAGE) == ()


def test_missing_or_foreign_message_is_indistinguishable():
    value, _ = service(None)
    with pytest.raises(PermissionDenied):
        value.review_drafts(IDENTITY, MESSAGE)


class Acceptance:
    def __init__(self):
        self.calls = []

    def dismiss(self, request, granted, *, idempotency_key):
        self.calls.append((request, granted, idempotency_key))
        return "dismissal"


def dismiss_service():
    acceptance, resolved = Acceptance(), []

    def resolve(identity):
        resolved.append(identity)
        return access()

    resolver = SimpleNamespace(resolve=resolve)
    value = ManagerIntents(Drafts(()), acceptance, resolver, now=lambda: NOW)
    return value, acceptance, resolved


REQUEST = ManagerIntentDismissRequest("00000000-0000-4000-8000-000000000031", 1, 1, "a" * 64)


@pytest.mark.parametrize("key", ["", " ", "x" * 201, "bad\nkey"])
def test_dismiss_rejects_bad_key_before_resolving_access(key):
    value, acceptance, resolved = dismiss_service()
    with pytest.raises(InvalidValue):
        value.dismiss(IDENTITY, REQUEST, idempotency_key=key)
    assert resolved == [] and acceptance.calls == []


def test_dismiss_passes_current_access_and_key_to_acceptance():
    value, acceptance, resolved = dismiss_service()
    assert value.dismiss(IDENTITY, REQUEST, idempotency_key="manager-dismiss-1") == "dismissal"
    assert resolved == [IDENTITY]
    assert acceptance.calls == [(REQUEST, access(), "manager-dismiss-1")]
