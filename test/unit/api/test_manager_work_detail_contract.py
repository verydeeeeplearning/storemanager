from src.infrastructure.api.manager_contracts import BriefingItemDTO, CaseDetailDTO


def test_work_detail_has_distinct_stop_waiting_and_consumer_evidence():
    fields = CaseDetailDTO.model_fields
    assert {
        "stop_progress",
        "due_at",
        "waiting_for",
        "next_check_display",
        "reassessment_pending",
    } <= fields.keys()
    assert "next_check_state" in BriefingItemDTO.model_fields
