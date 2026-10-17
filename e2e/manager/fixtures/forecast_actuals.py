"""Prepare a synthetic historical forecast through the real service; no evaluation is seeded."""

import json
import sys
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from scripts.dev.manager_plan70_demo import guard_plan70_dsn  # noqa: E402
from scripts.dev.run_local_dev_api import DEV_ACTOR_ID, DEV_STORE_ID, DEV_TENANT_ID  # noqa: E402
from scripts.e2e.manager_test_profile import connect  # noqa: E402
from src.application.use_cases.product_actions import ProductIdentity  # noqa: E402
from src.domain.entities.phase2_growth import DemandSample  # noqa: E402
from src.domain.services.korea_time import KST  # noqa: E402
from src.infrastructure.api.internal_operations import (
    PostgresInternalOperationsService,  # noqa: E402
)

dsn = sys.argv[1]
guard_plan70_dsn(dsn)
if urlsplit(dsn).port != 55570:
    raise SystemExit("forecast fixture only uses the owned 55570 container")
today = datetime.now(KST).date()
cutoff = today - timedelta(days=4)
service = PostgresInternalOperationsService(lambda: connect(dsn))
forecast = service.create_demand_forecast(
    ProductIdentity(DEV_TENANT_ID, DEV_ACTOR_ID, "owner", DEV_STORE_ID),
    store_id=DEV_STORE_ID,
    pos_samples=(DemandSample(DEV_TENANT_ID, "daily", 10, 0.9, "pos", cutoff),),
    user_samples=(),
    quality_threshold=0.8,
    units_per_staff=10,
    order_days=2,
    season_multiplier=1,
    horizon="2d",
    training_cutoff=cutoff,
    target_start=cutoff + timedelta(days=1),
)
print(
    json.dumps(
        {
            "forecast_id": forecast.forecast_id,
            "days": [(cutoff + timedelta(days=i)).isoformat() for i in (1, 2)],
        }
    )
)
