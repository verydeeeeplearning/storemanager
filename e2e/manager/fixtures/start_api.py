"""Start the existing demo API with only the synthetic E2E connection profile."""

from __future__ import annotations

import os
import sys
from collections.abc import MutableMapping
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from scripts.dev.run_manager_demo import main, refuse_in_production  # noqa: E402
from scripts.e2e.manager_test_profile import guard  # noqa: E402


def configure_environment(env: MutableMapping[str, str]) -> None:
    refuse_in_production(env)
    app, admin = env.get("DATABASE_URL", ""), env.get("STOREOS_SERVICE_DSN", "")
    guard(app)
    guard(admin)
    for name in ("PGSERVICE", "PGSERVICEFILE", "PGOPTIONS", "PGSYSCONFDIR"):
        env.pop(name, None)
    env.update(
        DATABASE_URL=app,
        STOREOS_APP_DSN=app,
        STOREOS_SERVICE_DSN=admin,
        MANAGER_MESSAGE_MAINTENANCE_DSN=admin,
        PGHOSTADDR="127.0.0.1",
    )


if __name__ == "__main__":
    configure_environment(os.environ)
    raise SystemExit(main(["api"]))
