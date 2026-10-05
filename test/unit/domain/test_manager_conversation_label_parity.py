"""PLAN68 U01/U04: manager conversation labels translate exactly the durable backend vocabulary."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from src.domain.entities.manager_conversation import MessageProcessingStatus
from src.domain.entities.manager_intent_acceptance import IntentReviewState
from src.domain.entities.wakeup_commitment import NextCheckState
from src.domain.services.manager_next_check_display import NextCheckDisplay

from test.harness.test_contract_enum_label_parity import _label_map

_ROOT = Path(__file__).resolve().parents[3]
_WEB = _ROOT / "web" / "lib" / "manager-conversation-contract.ts"
_VIEW = _ROOT / "web" / "lib" / "manager-conversation-view.ts"
_SURFACE = _ROOT / "web" / "components" / "ManagerConversationSurface.tsx"
_CASE_LABELS = _ROOT / "web" / "lib" / "case-labels.ts"
_ACCEPTANCE = (
    _ROOT / "src" / "infrastructure" / "persistence" / "manager_intent_acceptance_repository.py"
)


def _assert_message_labels(path: Path) -> None:
    expected = {status.value for status in MessageProcessingStatus}
    labels = _label_map(path, "MESSAGE_PROCESSING_LABELS")
    assert len(expected) == 4, "processing vocabulary changed; review its web labels together"
    assert labels, "MESSAGE_PROCESSING_LABELS was not parsed; an empty table is not parity"
    assert set(labels) == expected, (
        "MESSAGE_PROCESSING_LABELS must exactly match MessageProcessingStatus"
    )
    assert all(label.strip() and re.search(r"[가-힣]", label) for label in labels.values()), (
        "each message-processing state needs a nonempty Korean label"
    )


def test_message_processing_labels_match_the_backend_contract_and_are_korean() -> None:
    _assert_message_labels(_WEB)


@pytest.mark.parametrize("mutation", ["missing", "unknown", "empty", "untranslated"])
def test_label_sensor_detects_key_and_translation_drift(tmp_path: Path, mutation: str) -> None:
    """Mutate only a temporary copy, proving this sensor inspects content, not its name."""
    source = _WEB.read_text(encoding="utf-8")
    label = _label_map(_WEB, "MESSAGE_PROCESSING_LABELS")[MessageProcessingStatus.PENDING.value]
    original = f"pending: '{label}',"
    replacements = {
        "missing": "",
        "unknown": f"invented_state: '{label}',",
        "empty": "pending: '',",
        "untranslated": "pending: 'pending',",
    }
    changed = source.replace(original, replacements[mutation], 1)
    assert changed != source, "the negative control must actually alter the label table"
    candidate = tmp_path / "manager-conversation-contract.ts"
    candidate.write_text(changed, encoding="utf-8")
    with pytest.raises(AssertionError):
        _assert_message_labels(candidate)


def test_dismissed_label_is_shown_only_for_the_backend_dismissal_vocabulary() -> None:
    """U04: DISMISSED_LABEL renders the stored dismissal, from both the review state and the
    confirm outcome reason, and says that no work was accepted."""
    view = _VIEW.read_text(encoding="utf-8")
    match = re.search(r"export const DISMISSED_LABEL = '([^']+)';", view)
    assert match, "DISMISSED_LABEL was not parsed"
    assert re.search(r"[가-힣]", match.group(1)) and "접수하지 않" in match.group(1)
    assert IntentReviewState.DISMISSED.value == "dismissed"
    surface = _SURFACE.read_text(encoding="utf-8")
    assert "item.review_state === 'dismissed'" in surface and "{DISMISSED_LABEL}" in surface
    assert "outcome.reason_code === 'intent_dismissed') return DISMISSED_LABEL" in view
    assert '"intent_dismissed"' in _ACCEPTANCE.read_text(encoding="utf-8"), (
        "the backend no longer emits intent_dismissed; the web outcome branch is dead"
    )


def test_next_check_labels_match_the_ledger_and_consumer_display_states() -> None:
    """U05: effective labels include disconnected/delayed consumers; only none is silent."""
    labels = _label_map(_CASE_LABELS, "NEXT_CHECK_LABEL")
    assert set(labels) == {state.value for state in NextCheckDisplay}
    silent = {NextCheckState.NONE.value}
    for state, label in labels.items():
        if state in silent:
            assert label == "", f"{state} must not add a reason"
        else:
            assert re.search(r"[가-힣]", label), f"{state} needs a Korean reason"


def test_completion_result_labels_match_the_work_evidence_results() -> None:
    """U04: the review card names exactly the result facts work evidence can require."""
    from src.infrastructure.persistence.manager_work_evidence import MANAGER_RESULT_FACTS

    labels = _label_map(_VIEW, "COMPLETION_RESULT_LABELS")
    assert labels, "COMPLETION_RESULT_LABELS was not parsed; an empty table is not parity"
    assert all(fact.startswith("result:") for fact in MANAGER_RESULT_FACTS.values())
    assert set(labels) == {fact.removeprefix("result:") for fact in MANAGER_RESULT_FACTS.values()}
    assert all(re.search(r"[가-힣]", label) for label in labels.values())
