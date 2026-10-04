"""PLAN68 M1 매니저 접수 E2E 하네스가 의존하는 사실을 고정한다.

`playwright.manager.config.ts` 스위트는 CI 에서 돌지 않는다(live 스위트와 같은 결정). 따라서
배선이 어긋나도 아무도 모르게 썩을 수 있다. 이 센서는 그 스위트가 기대는 값이 백엔드 dev
상수와 같은지를 상시 확인한다. 값이 달라지면 화면은 열리는데 모든 요청이 403·빈 매장이 되어,
증상이 원인을 가리키지 않는다.
"""

from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import urlsplit

from scripts.dev.run_local_dev_api import DEV_ACTOR_ID, DEV_STORE_ID, LOCAL_DEV_DATABASES

_ROOT = Path(__file__).resolve().parents[2]
_HARNESS = _ROOT / "e2e" / "manager" / "harness.ts"
_CONFIG = _ROOT / "playwright.manager.config.ts"


def _const(name: str) -> str:
    match = re.search(rf"export const {name} = '([^']+)'", _HARNESS.read_text("utf-8"))
    assert match, f"harness.ts 에서 {name} 를 찾지 못했다"
    return match.group(1)


def test_harness_actor_and_store_match_the_dev_api_bypass() -> None:
    assert _const("DEV_ACTOR_ID") == DEV_ACTOR_ID
    assert _const("DEV_STORE_ID") == DEV_STORE_ID


def test_default_databases_are_local_dev_databases() -> None:
    text = _HARNESS.read_text("utf-8")
    dsns = re.findall(r"\?\? '(postgresql://[^']+)'", text)
    assert len(dsns) == 2, dsns
    for dsn in dsns:
        assert urlsplit(dsn).path.lstrip("/") in LOCAL_DEV_DATABASES, dsn


def test_base_url_is_localhost_and_servers_are_never_reused() -> None:
    assert "MANAGER_BASE_URL = `http://localhost:" in _HARNESS.read_text("utf-8")
    config = _CONFIG.read_text("utf-8")
    # 주석에도 같은 문구가 있으므로 설정 줄(쉼표로 끝나는 값)만 센다.
    assert config.count("reuseExistingServer: false,") == 2
    assert "reuseExistingServer: true" not in config
    # fixture 를 끄는 값이 없으면 셸이 닫힌 상태로만 보이고, 스위트는 그 상태를 실패로 본다.
    assert "STOREOS_API_URL: `http://127.0.0.1:${MANAGER_API_PORT}`" in config
    assert "run_manager_demo.py api" in config


def test_manager_suite_does_not_share_ports_with_the_live_suite() -> None:
    live = (_ROOT / "e2e" / "live" / "harness.ts").read_text("utf-8")
    manager = _HARNESS.read_text("utf-8")
    port = re.compile(r"_PORT \?\? (\d+)\)")
    assert not set(port.findall(live)) & set(port.findall(manager))
