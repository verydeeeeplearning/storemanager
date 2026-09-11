from pathlib import Path

DOC = (
    Path(__file__).resolve().parents[3]
    / "docs"
    / "release"
    / "plan66"
    / "support-operations-handoff.md"
)


def test_support_handoff_is_an_executable_contract_without_invented_contacts() -> None:
    text = DOC.read_text(encoding="utf-8")
    for phrase in (
        "received → assigned → answered → customer_confirmed → closed",
        "사건번호",
        "append-only",
        "active membership",
        "platform",
        "외부 티켓",
        "수동 SQL",
        "SUP-03 인수 미완료",
    ):
        assert phrase in text
    assert "@example" not in text
    assert "010-" not in text
