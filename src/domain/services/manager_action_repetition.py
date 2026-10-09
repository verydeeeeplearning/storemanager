"""The third consecutive equal business action requires human handover."""

from collections.abc import Sequence

MAX_SAME_ACTION_REPEATS = 2


def is_repeated_action(previous: Sequence[object], current: object) -> bool:
    """Compare validated signatures; callers own their durable history and authority."""
    recent = previous[-MAX_SAME_ACTION_REPEATS:]
    return len(recent) == MAX_SAME_ACTION_REPEATS and all(item == current for item in recent)
