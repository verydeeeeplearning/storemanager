"""발급한 DSN 이 **실제 소비자의 검사**를 통과하는지 고정한다.

🔴 **왜 검사를 다시 구현하지 않는가.** `provision_db_credentials.new_password` 가 만족해야
하는 규칙은 `migrate_storeos.production_app_password` 안에 있다. 여기서 그 규칙을 다시 적으면
두 구현이 **함께** 틀릴 수 있고, 그때 테스트는 초록이면서 프로덕션은 실패한다. 그래서 실제
함수를 불러 판정을 맡긴다.

⚠️ `new_password` 는 무작위다. 한 번 통과하는 것은 증거가 되지 못한다 — 네 가지 문자 종류를
보장하지 않는 생성기도 대부분의 시도에서는 통과한다. 그래서 여러 번 돌린다.
"""

from __future__ import annotations

import importlib.util
import string
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.db.migrate_storeos import (  # noqa: E402
    production_app_password,
    production_workspace_password,
)


def _load_provisioner():
    """`scripts/ops/` 에는 패키지 초기화 파일이 없으므로 경로로 적재한다."""
    path = ROOT / "scripts" / "ops" / "provision_db_credentials.py"
    spec = importlib.util.spec_from_file_location("provision_db_credentials", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


PROVISIONER = _load_provisioner()


@pytest.mark.parametrize("attempt", range(64))
def test_generated_dsn_satisfies_the_real_production_validator(attempt: int) -> None:
    password = PROVISIONER.new_password()
    dsn = PROVISIONER.dsn(role="app", password=password, host="10.0.0.1", database="storeos")
    # 소비자는 env 에서 읽으므로 같은 모양으로 넘긴다.
    assert production_app_password({"STOREOS_APP_DSN": dsn}) == password


def test_the_validator_guard_can_actually_fire() -> None:
    """센서가 무엇이든 통과시키지 않는지 확인한다.

    이 단정이 없으면 위 테스트가 *"검사가 사실상 아무것도 안 한다"* 는 경우와 구별되지 않는다.
    """
    weak = PROVISIONER.dsn(role="app", password="app", host="10.0.0.1", database="storeos")
    with pytest.raises(RuntimeError, match="strong non-default"):
        production_app_password({"STOREOS_APP_DSN": weak})


def test_password_uses_only_uri_unreserved_punctuation() -> None:
    """DSN 은 URL 이다. 예약문자가 섞이면 파싱이 조용히 어긋난다."""
    reserved = set(string.punctuation) - set("-._~")
    for _ in range(64):
        assert not (set(PROVISIONER.new_password()) & reserved)


def test_dsn_requires_encrypted_transport() -> None:
    """인스턴스가 `ENCRYPTED_ONLY` 이므로 `sslmode` 가 빠지면 접속이 거부된다."""
    built = PROVISIONER.dsn(role="app", password="Aa1-xyz", host="10.0.0.1", database="storeos")
    assert built.endswith("?sslmode=require")


def test_pre_migration_producer_supplies_the_dedicated_signup_credential(monkeypatch):
    values = {}
    monkeypatch.setattr(PROVISIONER, "ensure_database", lambda *_: None)
    monkeypatch.setattr(PROVISIONER, "set_password", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(PROVISIONER, "put_secret", lambda name, value: values.update({name: value}))
    PROVISIONER.stage_pre("10.0.0.1", "synthetic-token")
    password = production_workspace_password(
        {
            "STOREOS_WORKSPACE_PROVISIONING_DSN": values["storeos-workspace-provisioning-dsn"],
        }
    )
    assert password and values["storeos-workspace-provisioning-dsn"].endswith("?sslmode=require")
    assert values["storeos-workspace-provisioning-dsn"] != values["storeos-app-dsn"]
