"""An owner's bounded answer is input for rechecking, never execution approval."""

from dataclasses import dataclass
from datetime import datetime

from src.domain.entities.redacted_summary import normalize_summary_body
from src.domain.errors import InvalidValue

MAX_QUESTION_REPLY_BYTES = 2000


def validate_question_reply(body: str, idempotency_key: str) -> str:
    if not isinstance(body, str) or not body.strip():
        raise InvalidValue("question reply must be nonempty and bounded")
    try:
        if len(body.encode()) > MAX_QUESTION_REPLY_BYTES:
            raise InvalidValue("question reply must be nonempty and bounded")
    except UnicodeError as exc:
        raise InvalidValue("question reply must be valid UTF8") from exc
    if (
        not isinstance(idempotency_key, str)
        or not 8 <= len(idempotency_key) <= 200
        or any(not 33 <= ord(char) <= 126 for char in idempotency_key)
    ):
        raise InvalidValue("question reply requires a bounded printable idempotency key")
    return normalize_summary_body(body)


@dataclass(frozen=True)
class ManagerQuestionReply:
    note_id: str
    case_id: str
    store_id: str
    response_ref: str
    case_version: int
    next_check_at: datetime
