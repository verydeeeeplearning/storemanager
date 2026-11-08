"""독립 프로세스에서 실제 worker 진입점 한 차례. 허용한 합성 조립만 선택합니다."""

import logging

from scripts.workers.run_agent_dispatcher import main

from test.support.plan76_p5_seoul import worker

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    raise SystemExit(main(build=worker))
