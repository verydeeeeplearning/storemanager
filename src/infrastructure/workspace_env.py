"""Dedicated signup credential; production never borrows the batch administrator."""

from src.infrastructure.batch_env import ServiceConnFactory

WORKSPACE_PROVISIONING_DSN_ENV = "STOREOS_WORKSPACE_PROVISIONING_DSN"
WORKSPACE_DB_ROLE = "workspace_bootstrap"


class WorkspaceProvisioningConnFactory(ServiceConnFactory):
    def __init__(self, dsn: str) -> None:
        from psycopg.conninfo import conninfo_to_dict

        try:
            role = conninfo_to_dict(dsn).get("user")
        except Exception:
            raise RuntimeError(f"{WORKSPACE_PROVISIONING_DSN_ENV} is invalid") from None
        if role != WORKSPACE_DB_ROLE:
            raise RuntimeError(f"{WORKSPACE_PROVISIONING_DSN_ENV} must use {WORKSPACE_DB_ROLE}")
        super().__init__(dsn)
