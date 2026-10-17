"""Pure rules that keep withdrawn and opted-out customers out of a campaign audience.

No campaign leaves the system yet, so these rules decide only what a plan may say about its
audience.  They are written for the dispatcher that will exist later: before a send, the frozen
audience of an approved plan must be checked again with `withdrawn_profile_ids`, and a customer
who appears in its result must not be sent anything.

Three decisions live here so that the opportunity, the plan and the profile save cannot drift:

* `MAXIMUM_OPT_OUT_RATE`: the store-wide opt-out share above which no campaign is proposed.
* `withdrawn_profile_ids`: which members of a frozen audience have withdrawn since it was frozen.
* `resolve_opt_out`: an opt-out is sticky.  Only a marketing consent recorded after the opt-out
  clears it; an ordinary profile sync does not.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime

from src.domain.errors import InvalidValue

#: Share of opted-out profiles above which a store proposes no campaign (5%).
MAXIMUM_OPT_OUT_RATE: float = 0.05


@dataclass(frozen=True)
class AudienceProfile:
    """The two facts about a customer profile that decide whether it may be contacted."""

    profile_id: str
    consented: bool
    opted_out: bool

    def __post_init__(self) -> None:
        if not self.profile_id:
            raise InvalidValue("profile_id is required")


def opt_out_rate(profiles: Sequence[AudienceProfile]) -> float:
    """Share of opted-out profiles, rounded to six places; an empty store has rate 0."""

    return round(sum(profile.opted_out for profile in profiles) / max(len(profiles), 1), 6)


def opt_out_rate_blocks_campaign(rate: float) -> bool:
    return rate > MAXIMUM_OPT_OUT_RATE


def withdrawn_profile_ids(
    frozen_profile_ids: Iterable[str], current: Sequence[AudienceProfile]
) -> tuple[str, ...]:
    """Members of a frozen audience that must no longer be contacted.

    A member is withdrawn when its marketing consent is no longer currently granted or it has
    opted out.  A member that is absent from `current` is also withdrawn, because the safe reading
    of a profile that cannot be found is that nothing proves it may be contacted.
    """

    by_id = {profile.profile_id: profile for profile in current}
    withdrawn: list[str] = []
    for profile_id in dict.fromkeys(frozen_profile_ids):
        profile = by_id.get(profile_id)
        if profile is None or not profile.consented or profile.opted_out:
            withdrawn.append(profile_id)
    return tuple(withdrawn)


def resolve_opt_out(
    *,
    stored_opted_out: bool,
    stored_opted_out_since: datetime | None,
    requested_opted_out: bool,
    consent_recorded_at: datetime | None,
    now: datetime,
) -> tuple[bool, datetime | None]:
    """Return the opt-out state to store and the time it was recorded.

    * A new opt-out is recorded at `now`.
    * A stored opt-out stays when the request merely repeats `False`, which is what a routine
      profile sync does.
    * A stored opt-out is cleared only by a currently granted marketing consent that was
      recorded strictly after the opt-out.  `consent_recorded_at` is `None` when the request
      carries no currently granted consent.
    * A stored opt-out without a recorded time cannot be dated, so it is never cleared.
    """

    for name, value in (
        ("now", now),
        ("stored_opted_out_since", stored_opted_out_since),
        ("consent_recorded_at", consent_recorded_at),
    ):
        if value is not None and (value.tzinfo is None or value.utcoffset() is None):
            raise InvalidValue(f"{name} must be timezone-aware")
    if requested_opted_out:
        return True, (stored_opted_out_since if stored_opted_out else None) or now
    if not stored_opted_out:
        return False, None
    renewed = (
        consent_recorded_at is not None
        and stored_opted_out_since is not None
        and consent_recorded_at > stored_opted_out_since
    )
    if renewed:
        return False, None
    return True, stored_opted_out_since
