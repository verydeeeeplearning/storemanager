from src.domain.services.vacancy_candidates import (
    VacancyCandidateInput,
    rank_vacancy_candidates,
)


def test_vacancy_candidates_filter_hard_failures_and_order_by_recent_burden():
    ranked = rank_vacancy_candidates(
        (
            VacancyCandidateInput("busy", True, False, (), 480),
            VacancyCandidateInput("least", True, False, (), 60),
            VacancyCandidateInput("missing", False, False, (), 0),
            VacancyCandidateInput("overlap", True, True, (), 0),
            VacancyCandidateInput("labor", True, False, ("weekly_hours_exceeded",), 0),
        )
    )

    assert [(item.staff_id, item.rank) for item in ranked[:2]] == [
        ("least", 1),
        ("busy", 2),
    ]
    assert {item.staff_id for item in ranked if not item.eligible} == {
        "missing",
        "overlap",
        "labor",
    }
    assert ranked[1].burden_delta_from_least == 420


def test_decline_and_no_response_are_not_candidate_scoring_inputs():
    candidate = VacancyCandidateInput("staff-a", True, False, (), 120)

    first = rank_vacancy_candidates((candidate,))
    replay = rank_vacancy_candidates((candidate,))

    assert first == replay
    assert all("response" not in evidence.code for evidence in first[0].soft_evidence)
