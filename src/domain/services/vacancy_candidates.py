"""Deterministic F03 vacancy candidate evidence and fair ordering."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class VacancyCandidateInput:
    """Authoritative facts used for one vacancy ranking snapshot."""

    staff_id: str
    availability_verified: bool
    has_committed_overlap: bool
    labor_violation_codes: tuple[str, ...]
    recent_burden_minutes: int
    is_affected_staff: bool = False
    preferred: bool = False
    avoid: bool = False


@dataclass(frozen=True)
class CandidateEvidence:
    code: str
    kind: Literal["hard", "soft"]
    outcome: Literal["pass", "fail", "info"]
    detail: str


@dataclass(frozen=True)
class RankedVacancyCandidate:
    staff_id: str
    eligible: bool
    rank: int | None
    recent_burden_minutes: int
    burden_delta_from_least: int | None
    hard_evidence: tuple[CandidateEvidence, ...]
    soft_evidence: tuple[CandidateEvidence, ...]


def rank_vacancy_candidates(
    candidates: tuple[VacancyCandidateInput, ...],
) -> tuple[RankedVacancyCandidate, ...]:
    """Filter hard failures, then order by burden, preference, avoidance, and id.

    Candidate responses are deliberately not an input. A decline or no-response can
    stop the current contact attempt, but can never become a future fairness penalty.
    """

    eligible_inputs = [
        item
        for item in candidates
        if item.availability_verified
        and not item.is_affected_staff
        and not item.has_committed_overlap
        and not item.labor_violation_codes
    ]
    least_burden = min((item.recent_burden_minutes for item in eligible_inputs), default=None)
    ordered = sorted(
        eligible_inputs,
        key=lambda item: (
            item.recent_burden_minutes,
            0 if item.preferred else 1,
            1 if item.avoid else 0,
            item.staff_id,
        ),
    )
    rank_by_staff = {item.staff_id: index + 1 for index, item in enumerate(ordered)}

    result: list[RankedVacancyCandidate] = []
    for item in candidates:
        hard = (
            CandidateEvidence(
                "affected_staff_excluded",
                "hard",
                "fail" if item.is_affected_staff else "pass",
                "the absent employee cannot replace their own shift"
                if item.is_affected_staff
                else "candidate is not the absent employee",
            ),
            CandidateEvidence(
                "availability_verified",
                "hard",
                "pass" if item.availability_verified else "fail",
                "employee-submitted availability contains the full shift"
                if item.availability_verified
                else "availability is missing or does not contain the full shift",
            ),
            CandidateEvidence(
                "committed_shift_overlap",
                "hard",
                "fail" if item.has_committed_overlap else "pass",
                "candidate has an overlapping committed shift"
                if item.has_committed_overlap
                else "no overlapping committed shift",
            ),
            CandidateEvidence(
                "labor_constraints",
                "hard",
                "fail" if item.labor_violation_codes else "pass",
                ",".join(item.labor_violation_codes)
                if item.labor_violation_codes
                else "deterministic labor constraints passed",
            ),
        )
        soft = (
            CandidateEvidence(
                "recent_burden",
                "soft",
                "info",
                f"committed minutes in trailing 28 days={item.recent_burden_minutes}",
            ),
            CandidateEvidence(
                "employee_preference",
                "soft",
                "info",
                "preferred" if item.preferred else "neutral",
            ),
            CandidateEvidence(
                "employee_avoidance",
                "soft",
                "info",
                "avoid" if item.avoid else "neutral",
            ),
        )
        rank = rank_by_staff.get(item.staff_id)
        result.append(
            RankedVacancyCandidate(
                staff_id=item.staff_id,
                eligible=rank is not None,
                rank=rank,
                recent_burden_minutes=item.recent_burden_minutes,
                burden_delta_from_least=(
                    item.recent_burden_minutes - least_burden
                    if rank is not None and least_burden is not None
                    else None
                ),
                hard_evidence=hard,
                soft_evidence=soft,
            )
        )
    return tuple(
        sorted(
            result,
            key=lambda item: (
                0 if item.eligible else 1,
                item.rank if item.rank is not None else 0,
                item.staff_id,
            ),
        )
    )
