"""Fresh dispatcher process with the actual scoped PostgreSQL owner."""

import logging
import os

from scripts.workers.run_agent_dispatcher import main

from test.support.plan76_p6b_seoul import worker

logging.basicConfig(level=logging.INFO)
raise SystemExit(
    main(build=lambda: worker(os.environ["STOREOS_P6B_TENANT"], os.environ["STOREOS_P6B_ACTOR"]))
)
