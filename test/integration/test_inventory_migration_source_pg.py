"""The official runner preserves CRLF bytes while Python fixture reads normalize them."""

from pathlib import Path

import pytest

pytestmark = pytest.mark.integration
MIGRATIONS = Path(__file__).resolve().parents[2] / "src/infrastructure/persistence/migrations"


def function_source(text, name):
    start = text.index(f"CREATE OR REPLACE FUNCTION app.{name}()")
    return text[start : text.index("END $$;", start) + len("END $$;")]


def test_forward_inventory_authority_accepts_crlf_installed_bodies(pg_admin):
    names = ("require_inventory_apportionment_authority", "require_manager_agent_case_tool_receipt")
    original = {
        name: pg_admin.execute(
            "SELECT pg_get_functiondef(%s::regprocedure)", (f"app.{name}()",)
        ).fetchone()["pg_get_functiondef"]
        for name in names
    }
    previous = (MIGRATIONS / "0325_p71_native_inventory_apportionment.sql").read_text(
        encoding="utf8"
    )
    forward = (MIGRATIONS / "0329_p71_accepted_inventory_objective.sql").read_text(encoding="utf8")
    start = forward.index("DO $$\nDECLARE installed text;\n  case_anchor")
    block = forward[start : forward.index("END $$;", start) + len("END $$;")]
    try:
        for name in names:
            source = function_source(previous, name)
            if name == names[0]:
                source = source.replace(
                    "AND task.child_case_id=NEW.case_id",
                    "AND task.child_case_id=NEW.case_id AND task.inventory_demand_id=NEW.demand_id",
                )
            pg_admin.execute(source.replace("\n", "\r\n"))
        pg_admin.execute(block)
        installed = pg_admin.execute(
            "SELECT pg_get_functiondef("
            "'app.require_inventory_apportionment_authority()'::regprocedure)"
        ).fetchone()["pg_get_functiondef"]
        assert "app.accepted_inventory_task_target" in installed
        assert "task.inventory_demand_id=NEW.demand_id" in installed
        assert "run.lease_owner IS DISTINCT FROM NEW.producer_lease_owner" in installed
        assert "inventory assignment requires all current delegation evidence" in installed
    finally:
        for source in original.values():
            pg_admin.execute(source)
