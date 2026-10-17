"""PLAN_70 Phase 7 browser fixtures: clock instants, guards and the spec/gateway message contract.

The fixtures (`e2e/manager/fixtures/staff_contact.py`, `responsibilities.py`) run only against the
named synthetic E2E database. These tests need no database: they pin the pure time arithmetic the
hold rule depends on, the refusal to touch any other database, and that the browser spec and the
fixed model agree on the exact approved message.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import ModuleType
from zoneinfo import ZoneInfo

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[2]
_FIXTURES = _REPO_ROOT / "e2e" / "manager" / "fixtures"
_STAFF = _FIXTURES / "staff_contact.py"
_RESPONSIBILITY = _FIXTURES / "responsibilities.py"
KST = ZoneInfo("Asia/Seoul")
OTHER = "postgresql://postgres:postgres@127.0.0.1:55468/storeos_dev_plan68_e2e"
NATIVE = "postgresql://postgres:postgres@127.0.0.1:55468/storeos_dev_plan70_e2e"


def _load(path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(f"p7g_{path.stem}", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def staff() -> ModuleType:
    return _load(_STAFF)


def quiet(moment: datetime) -> bool:
    """Same rule as `app.staff_contact_quiet`: 22:00 <= KST time < 08:00 (next day)."""
    local = moment.astimezone(KST).time()
    return local.hour >= 22 or local.hour < 8


def starts(step_minutes: int = 17):
    first = datetime(2026, 10, 10, 0, 0, tzinfo=UTC)
    return [first + timedelta(minutes=step_minutes * n) for n in range(24 * 60 // step_minutes)]


@pytest.mark.parametrize("window_start", starts())
def test_clock_instants_lie_in_the_reviewed_window_and_on_the_right_side_of_the_hold(
    staff, window_start
):
    window_end = window_start + timedelta(hours=36)
    night = staff.night_instant(window_start)
    release = staff.release_instant(night)
    day = staff.day_instant(window_start)
    assert window_start <= night < release < window_end
    assert window_start <= day < window_end
    assert quiet(night) and not quiet(day) and not quiet(release)
    assert release - night < timedelta(hours=10)  # the next 08:01, never a day later


def test_instants_at_the_exact_boundaries_are_not_skipped_or_doubled(staff):
    at_2330 = datetime(2026, 10, 10, 23, 30, tzinfo=KST)
    assert staff.night_instant(at_2330) == at_2330  # at-or-after keeps the equal instant
    assert staff.release_instant(at_2330) == datetime(2026, 10, 11, 8, 1, tzinfo=KST)
    at_0801 = datetime(2026, 10, 11, 8, 1, tzinfo=KST)
    assert staff.release_instant(datetime(2026, 10, 11, 1, 0, tzinfo=KST)) == at_0801
    assert staff.strictly_after(at_0801, 8, 1) == at_0801 + timedelta(days=1)


def test_clock_sql_embeds_only_a_computed_instant_and_can_restore_the_database_clock(staff):
    moment = datetime(2026, 10, 10, 23, 30, tzinfo=KST)
    sql = staff.clock_sql(moment)
    assert "'2026-10-10T23:30:00+09:00'::timestamptz" in sql
    assert "app.staff_contact_dispatch_now()" in sql
    restored = staff.clock_sql(None)
    assert "clock_timestamp()" in restored and "::timestamptz" not in restored


@pytest.mark.parametrize("module_path", [_STAFF, _RESPONSIBILITY])
def test_fixtures_refuse_any_other_database_before_connecting(module_path, monkeypatch):
    module = _load(module_path)
    monkeypatch.setattr(
        module, "connect", lambda *args, **kwargs: pytest.fail("connected to a refused database")
    )
    command = "probe" if module_path == _RESPONSIBILITY else "seed"
    with pytest.raises(SystemExit):
        module.main([command, OTHER, OTHER, "11111111-1111-1111-1111-111111111111"])


@pytest.mark.parametrize("module_path", [_STAFF, _RESPONSIBILITY])
def test_unknown_fixture_commands_fail_closed(module_path):
    module = _load(module_path)
    with pytest.raises(SystemExit, match="Unknown"):
        module.main(["delete-everything", NATIVE])


def test_staff_fixture_clock_rejects_unknown_actions_before_connecting(staff, monkeypatch):
    monkeypatch.setattr(
        staff, "connect", lambda *args, **kwargs: pytest.fail("connected for an unknown action")
    )
    with pytest.raises(SystemExit, match="unknown action"):
        staff.main(["clock", NATIVE, "now"])


def test_case_ids_must_be_canonical_uuids_before_they_reach_sql(staff, monkeypatch):
    monkeypatch.setattr(staff, "connect", lambda *a, **k: pytest.fail("connected"))
    with pytest.raises(ValueError):
        staff.main(["probe", NATIVE, "x'; DROP TABLE staff; --"])


def test_seed_reads_no_environment_database_and_never_touches_the_approval_path(staff):
    source = _STAFF.read_text(encoding="utf-8")
    # The fixture creates pre-acceptance staffing facts only (see the module docstring).
    forbidden = (
        "manager_staff_contact_preparations(",
        "INSERT INTO approval_requests",
        "INSERT INTO outbox",
        "INSERT INTO notification_deliveries",
        "INSERT INTO manager_cases",
        "INSERT INTO graph_runs",
        "INSERT INTO manager_staff_contact_grants",
    )
    assert all(text not in source for text in forbidden)
    assert source.count("CREATE OR REPLACE FUNCTION") == 1  # the only replaced object


def test_browser_spec_and_fixed_model_agree_on_the_exact_approved_message():
    # The spec compares the approval card to this text, so the TS template must equal the
    # message the fixed model sends to the real tool.
    from scripts.dev.manager_plan70_demo import Plan70DemoGateway

    marker = (
        "[contact t1 vacancy=11111111-2222-4333-8444-555555555555 "
        "to=aaaaaaaa-2222-4333-8444-555555555551 day=2026-10-14]"
    )
    system = json.dumps({"input_kind": "scheduled", "feature_id": "F03", "work_summary": marker})
    from types import SimpleNamespace

    result = Plan70DemoGateway({"APP_ENV": "dev"}).complete(
        SimpleNamespace(
            request_id="p7g-sync",
            raw_payload={"messages": [{"role": "system", "content": system}]},
            tool_schemas=tuple(
                {"function": {"name": name}}
                for name in (
                    "manager_answer",
                    "record_result",
                    "schedule_check",
                    "manager_prepare_staff_contact",
                )
            ),
        ),
        None,
        None,
    )
    message = result.tool_calls[0].arguments["message"]
    assert message == "고정 모델 시연: 결원 대체 근무가 가능한지 앱에서 응답해 주세요. (t1)"
    typescript = (_FIXTURES / "staff-contact.ts").read_text(encoding="utf-8")
    assert (
        "`고정 모델 시연: 결원 대체 근무가 가능한지 앱에서 응답해 주세요. (${tag})`" in typescript
    )


def _web_confirm_labels() -> tuple[dict[str, str], str]:
    """Read the product's `confirmLabel` table (the source of truth for the confirm button name)."""
    import re

    source = (_REPO_ROOT / "web" / "lib" / "manager-conversation-view.ts").read_text(
        encoding="utf-8"
    )
    body = source.split("export function confirmLabel", 1)[1].split("\n}\n", 1)[0]
    by_kind = dict(re.findall(r"if \(kind === '(\w+)'\) return '([^']+)';", body))
    [default] = re.findall(r"\n  return '([^']+)';", body)
    return by_kind, default


def test_browser_accept_helper_clicks_the_button_the_product_names_for_each_draft_kind():
    # p7gfix: the product labels the confirm button per draft kind. A repeating duty is
    # '계속 살피도록 맡기기', so a helper that always waits for '이 업무 맡기기' never finds it.
    import re

    by_kind, default = _web_confirm_labels()
    assert by_kind["responsibility"] == "계속 살피도록 맡기기" and default == "이 업무 맡기기"
    helper = (_FIXTURES / "native-work.ts").read_text(encoding="utf-8")
    table = dict(
        re.findall(
            r"^  (\w+): '([^']+)',$",
            helper.split("CONFIRM_LABEL", 1)[1].split("};", 1)[0],
            re.MULTILINE,
        )
    )
    assert table == by_kind
    assert f"DEFAULT_CONFIRM_LABEL = '{default}'" in helper
    accept = helper.split("export async function acceptNativeWork", 1)[1].split("\nexport ", 1)[0]
    assert "confirmButtonName(draft.kind)" in accept
    assert "name: '이 업무 맡기기'" not in accept
