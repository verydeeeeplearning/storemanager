"""PLAN_68B U04: review restore is read-only and hides foreign or missing messages."""

from types import SimpleNamespace

import pytest
from src.application.use_cases.manager_intents import ManagerIntents
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.errors import PermissionDenied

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
