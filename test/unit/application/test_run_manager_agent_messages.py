"""Discovery grants no access; current permission failures retire only on DB proof."""

from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4

from src.application.use_cases.run_manager_agent_messages import RunManagerAgentMessages
from src.domain.entities.manager_conversation import DueManagerMessage
from src.domain.errors import PermissionDenied


def test_current_access_is_resolved_for_each_due_message_and_failures_are_bounded():
    tenant, actor, first, second = (str(uuid4()) for _ in range(4))
    due = tuple(DueManagerMessage(tenant, message, actor, "owner") for message in (first, second))
    resolved, retired = [], []

    def access(identity):
        resolved.append(identity.actor_id)
        if len(resolved) == 1:
            raise PermissionDenied("private text must not enter pass errors")
        return SimpleNamespace()

    processing = SimpleNamespace(
        due_messages=lambda **_kwargs: due,
        retire_unprocessable=lambda **kwargs: (
            retired.append(kwargs["message_id"]) or SimpleNamespace()
        ),
    )
    worker = SimpleNamespace(
        execute=lambda *_args, **_kwargs: SimpleNamespace(status="run_requested")
    )
    report = RunManagerAgentMessages(
        processing,
        SimpleNamespace(resolve=access),
        worker,
        owner="worker",
        salt_version="v1",
        limit=10,
        now=lambda: datetime.now(UTC),
    ).run(tenant)
    assert report.outcomes == ((first, "retired"), (second, "run_requested"))
    assert report.errors == () and resolved == [actor, actor] and retired == [first]


def test_permission_failure_without_verified_retirement_is_not_hidden():
    tenant, actor, message = (str(uuid4()) for _ in range(3))

    def deny(_identity):
        raise PermissionDenied("private failure detail")

    report = RunManagerAgentMessages(
        SimpleNamespace(
            due_messages=lambda **_kwargs: (DueManagerMessage(tenant, message, actor, "owner"),),
            retire_unprocessable=lambda **_kwargs: None,
        ),
        SimpleNamespace(resolve=deny),
        SimpleNamespace(),
        owner="worker",
        salt_version="v1",
        limit=10,
    ).run(tenant)
    assert report.errors == ((message, "PermissionDenied"),) and report.outcomes == ()
