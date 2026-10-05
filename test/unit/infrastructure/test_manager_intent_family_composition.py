"""Family review shares actual immutable publication and acceptance owners; opt-in only."""

import pytest
from fastapi import APIRouter
from src.application.use_cases.manager_intent_families import ManagerIntentFamilies
from src.application.use_cases.manager_intents import ManagerIntents
from src.infrastructure.composition import parts
from src.infrastructure.persistence.manager_intent_acceptance_repository import (
    PostgresManagerIntentAcceptanceRepository,
)
from src.infrastructure.persistence.manager_intent_family_repository import (
    PostgresManagerIntentFamilyRepository,
)
from src.infrastructure.persistence.manager_intent_repository import PostgresManagerIntentRepository


@pytest.fixture
def owners():
    drafts = object.__new__(PostgresManagerIntentRepository)
    drafts._processing, drafts._decisions = object(), object()
    acceptance = object.__new__(PostgresManagerIntentAcceptanceRepository)
    acceptance._intents = drafts
    return drafts, acceptance


@pytest.mark.parametrize("flag", [None, "", "0", "false", "unexpected"])
def test_disabled_family_repository_uses_no_supplied_owner(monkeypatch, flag):
    if flag is None:
        monkeypatch.delenv("MANAGER_INTENT_FAMILIES_ENABLED", raising=False)
    else:
        monkeypatch.setenv("MANAGER_INTENT_FAMILIES_ENABLED", flag)
    assert parts.build_manager_intent_family_repository(intents=None, acceptance=None) is None


def test_enabled_family_repository_uses_existing_publication_and_actual_validator(
    monkeypatch, owners
):
    monkeypatch.setenv("MANAGER_INTENT_FAMILIES_ENABLED", "1")
    monkeypatch.setenv("MANAGER_INTENTS_ENABLED", "1")
    drafts, acceptance = owners
    family = parts.build_manager_intent_family_repository(intents=drafts, acceptance=acceptance)
    assert isinstance(family, PostgresManagerIntentFamilyRepository)
    assert family._intents is drafts and family._acceptance is acceptance
    assert family._processing is drafts._processing and family._decisions is drafts._decisions


@pytest.mark.parametrize("missing", ["intents", "acceptance", "same_owner", "base_flag"])
def test_enabled_family_repository_cannot_substitute_a_missing_or_foreign_owner(
    monkeypatch, owners, missing
):
    monkeypatch.setenv("MANAGER_INTENT_FAMILIES_ENABLED", "1")
    monkeypatch.setenv("MANAGER_INTENTS_ENABLED", "1")
    drafts, acceptance = owners
    if missing == "intents":
        drafts = None
    elif missing == "acceptance":
        acceptance = None
    elif missing == "same_owner":
        acceptance._intents = object()
    else:
        monkeypatch.delenv("MANAGER_INTENTS_ENABLED")
    with pytest.raises(RuntimeError, match="family review requires"):
        parts.build_manager_intent_family_repository(intents=drafts, acceptance=acceptance)


def test_initial_and_family_services_share_current_private_access(monkeypatch, owners):
    monkeypatch.setenv("MANAGER_INTENTS_ENABLED", "1")
    monkeypatch.setattr(parts.config, "state_db_dsn", lambda: "postgresql://unopened")
    monkeypatch.setattr(parts.config, "_conn_factory", lambda _: lambda: None)
    drafts, acceptance = owners
    repository = PostgresManagerIntentFamilyRepository(drafts, acceptance=acceptance)
    service = parts.build_manager_intents_service(
        drafts=drafts, acceptance=acceptance, families_repository=repository
    )
    assert isinstance(service, ManagerIntents)
    assert isinstance(service.families, ManagerIntentFamilies)
    assert service.families._access is service._access
    assert service.families._repository is repository


@pytest.mark.parametrize("explicit", [False, True])
def test_application_routes_receive_only_explicit_or_same_initial_service_companion(
    monkeypatch, explicit
):
    from src.infrastructure.api import main

    family = object.__new__(ManagerIntentFamilies)
    initial = object.__new__(ManagerIntents)
    initial.families = None if explicit else family
    seen = {}

    def router(**kwargs):
        seen.update(kwargs)
        return APIRouter()

    monkeypatch.setattr(main, "create_manager_intents_router", router)
    monkeypatch.setattr(main, "build_default_manager_intents_service", lambda: initial)
    options = {"manager_intent_families_service": family} if explicit else {}
    main.create_app(**options)
    assert seen["service"] is initial
    assert seen["families"] is family


def test_injected_noninitial_service_cannot_implicitly_supply_family_authority(monkeypatch):
    from types import SimpleNamespace

    from src.infrastructure.api import main

    seen = {}

    def router(**kwargs):
        seen.update(kwargs)
        return APIRouter()

    monkeypatch.setattr(main, "create_manager_intents_router", router)
    initial = SimpleNamespace(families=object())
    main.create_app(manager_intents_service=initial)
    assert seen["families"] is None
