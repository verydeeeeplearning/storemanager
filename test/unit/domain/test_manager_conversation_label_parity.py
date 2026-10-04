"""PLAN68 U01: MESSAGE_PROCESSING_LABELS translates exactly the durable message-processing enum."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from src.domain.entities.manager_conversation import MessageProcessingStatus

from test.harness.test_contract_enum_label_parity import _label_map

_ROOT = Path(__file__).resolve().parents[3]
_WEB = _ROOT / "web" / "lib" / "manager-conversation-contract.ts"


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
