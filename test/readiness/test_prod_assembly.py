"""prod 조립이 **어디서 막히는가** — 순서까지 못박는다 (PLAN_60 P1.1).

## 왜 필요한가

`APP_ENV=prod` 로 이 앱을 조립해 본 적이 없었다. 진단(2026-08-27)이 코드를 읽어 차단 두
곳을 지목했지만, **읽은 것과 돌려 본 것은 다르다** — 실제로 돌려 보니 그 둘 **앞에** 설정
게이트가 일곱 개 있었고, 그중 둘(MCP·샌드박스)은 GCP 의존으로 분류돼 있었는데 **아니었다.**

## 🔒 왜 서브프로세스인가

세 가지를 동시에 만족해야 한다:

1. **레포 `.env` 를 상속하면 안 된다.** 실 키가 섞이면 *"더미로 떴다"* 가 거짓이 되고,
   무엇이 진짜 필요한지 알 수 없게 된다.
2. **조립은 프로세스 전역 상태를 만진다.** 같은 인터프리터에서 여러 번 조립하면 앞의
   조립이 뒤를 오염시킨다.
3. **값이 로그·assertion 에 새면 안 된다.** 이름과 오류 종류만 오간다.

## ⚠️ "떴다" 는 "동작한다" 가 아니다

여기서 쓰는 매니페스트는 **모양만 유효한 더미**다. 이걸로 뜬 프로세스는 첫 MCP 호출에서
죽는다. 이 파일이 재는 것은 **조립이 성립하는가** 하나뿐이고, 그 구별을 흐리면 이 레포가
이미 겪은 `[[wiring-exists-vs-wiring-runs]]` 가 된다.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = [pytest.mark.readiness]

_ROOT = Path(__file__).resolve().parents[2]
_PY = _ROOT / ".venv" / "Scripts" / "python.exe"
_DUMMY_DSN = "postgresql://dummy:dummy@127.0.0.1:1/dummy"
_DEPLOY_ID = "0.0.0-assembly-probe"


def _sandbox_profiles() -> str:
    """readiness 프로필은 **격리**여야 한다 — 능력·네트워크·크레덴셜이 전부 비어야 통과."""
    return json.dumps(
        {
            "readiness": {
                "image_ref": "registry.invalid/runner@sha256:" + "a" * 64,
                "allowed_capabilities": ["readiness"],
                "network_allowlist": [],
                "credential_refs": [],
                "limits": {
                    "cpu_millis": 1000,
                    "memory_mb": 512,
                    "max_processes": 8,
                    # ⚠️ probe timeout(2000) 보다 크면 거부된다
                    "timeout_ms": 2000,
                    "max_output_bytes": 65536,
                    "max_artifact_bytes": 1048576,
                },
            }
        }
    )


def _mcp_manifest() -> str:
    """🥇 이것이 R-1 판정의 핵심이다 — 매니페스트는 **검수 산출물**이지 외부 서비스가 아니다.

    서버·도구·스키마 해시를 핀으로 박은 JSON 이고, GCP 없이 여기서 만들어 통과시킨다.
    """
    from src.infrastructure.mcp import schema_hash

    schema_in = {
        "type": "object",
        "properties": {"query": {"type": "string"}},
        "required": ["query"],
        "additionalProperties": False,
    }
    schema_out = {
        "type": "object",
        "properties": {"items": {"type": "array", "items": {"type": "string"}}},
        "required": [],
        "additionalProperties": False,
    }
    return json.dumps(
        {
            "version": "assembly-probe",
            "servers": [
                {
                    "name": "probe",
                    "url": "https://mcp.invalid/mcp",
                    "version": "0.0.0",
                    "protocol_version": "2025-06-18",
                    "tools": [
                        {
                            "exposed_name": "mcp_search",
                            "remote_name": "search",
                            "version": "0.0.0",
                            "category": "read",
                            "action_risk_tier": "R1",
                            "allowed_capabilities": ["mon03"],
                            "input_schema": schema_in,
                            "input_schema_hash": schema_hash(schema_in),
                            "output_schema": schema_out,
                            "output_schema_hash": schema_hash(schema_out),
                            "trusted_projection_fields": ["items"],
                            "idempotent": True,
                        }
                    ],
                }
            ],
        }
    )


def _artifact_manifest() -> str:
    """🔒 digest 는 **이 리비전의 `src/` 에서 계산**된다 — 손으로 박으면 조용히 어긋난다."""
    sys.path.insert(0, str(_ROOT / "scripts"))
    from run_local_dev_api import local_runtime_artifacts
    from src.infrastructure.runtime.artifact_manifest import compose_runtime_artifact_manifest
    from src.infrastructure.runtime.executable_digest import current_executable_digest

    return compose_runtime_artifact_manifest(
        local_runtime_artifacts(),
        deployment_id=_DEPLOY_ID,
        executable_digest=current_executable_digest(),
    )


def _prod_env() -> dict[str, str]:
    """조립이 요구하는 **전부**. 🔒 값은 더미이고 실 자원을 가리키지 않는다."""
    return {
        "APP_ENV": "prod",
        "PATH": os.environ.get("PATH", ""),
        "SYSTEMROOT": os.environ.get("SYSTEMROOT", ""),
        "PYTHONIOENCODING": "utf-8",
        # ── 시크릿·DB
        "TICK_SHARED_SECRET": "probe-tick-secret-not-real-0123456789abcdef",
        "DATABASE_URL": _DUMMY_DSN,
        "STOREOS_SERVICE_DSN": _DUMMY_DSN,
        "SUPABASE_URL": "https://dummy.supabase.co",
        "SUPABASE_SERVICE_ROLE_KEY": "dummy-service-role-not-real",
        "SUPABASE_PUBLISHABLE_KEY": "dummy-publishable-not-real",
        "STOREOS_PHONE_HASH_PEPPER": "probe-pepper-at-least-16-chars",
        "AT_REST_KEY": "probe-at-rest-key-not-real-0123456789",
        "TOOL_RECEIPT_HMAC_KEY": "probe-receipt-hmac-not-real-0123456789abcdef",
        # ── 런타임 아티팩트
        "SERVICE_VERSION": _DEPLOY_ID,
        "RUNTIME_CANARY_SALT_VERSION": _DEPLOY_ID,
        "RUNTIME_ARTIFACT_MANIFEST_JSON": _artifact_manifest(),
        # ── 외부 API 키
        "NAVER_CLIENT_ID": "probe-naver-id",
        "NAVER_CLIENT_SECRET": "probe-naver-secret",
        "OPENAI_API_KEY": "sk-probe-not-real",
        "DEEPSEEK_API_KEY": "probe-deepseek-not-real",
        # ── outbox
        "TICK_OUTBOX_DISPATCHER": "http",
        "OUTBOX_DISPATCH_ENDPOINT": "https://outbox.invalid/dispatch",
        "OUTBOX_DISPATCH_HMAC_KEY": "probe-outbox-hmac-not-real-0123456789abcdef",
        # ── scoped credentials (모양이 엄격하다)
        "STOREOS_SCOPED_CREDENTIALS_JSON": json.dumps(
            {"00000000-0000-4000-8000-000000000001": {"cred://probe/sandbox": "probe-secret"}}
        ),
        # ── B1 · B2 — **검수 산출물**이지 살아 있는 서비스가 아니다
        "MCP_ENABLED": "true",
        "MCP_MANIFEST_JSON": _mcp_manifest(),
        "SANDBOX_ENABLED": "true",
        # ⚠️ 경로·userinfo 가 붙으면 거부된다 — origin 만
        "SANDBOX_CONTROL_ENDPOINT": "https://sandbox.invalid",
        "SANDBOX_CONTROL_CREDENTIAL_REF": "cred://probe/sandbox",
        # ── readiness 프로브 계약
        "SANDBOX_EXECUTION_PROFILES_JSON": _sandbox_profiles(),
        "RUNTIME_LIVE_DEPENDENCY_PROBES_JSON": json.dumps(
            {
                "schema_version": 1,
                "tenant_id": "probe-tenant",
                "timeout_ms": 2000,
                "mcp": {
                    "server_name": "probe",
                    "tool_name": "mcp_search",
                    "arguments": {"query": "readiness"},
                    "expected_projection_sha256": "sha256:" + "a" * 64,
                },
                "sandbox": {
                    "health_path": "/v1/readiness",
                    "execution_path": "/v1/readiness/execute",
                    "profile": "readiness",
                    "health_evidence_ref": "readiness:sandbox-health-v1",
                    "execution_evidence_ref": "readiness:sandbox-execute-v1",
                },
                "outbox": {"path": "/v1/readiness", "evidence_ref": "readiness:outbox-v1"},
            }
        ),
    }


_CHILD = r"""
import sys, io, traceback
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")


def probe(name, fn):
    print("### " + name)
    try:
        for key, value in (fn() or {}).items():
            print(key + "=" + str(value))
        print("RESULT=OK")
    except BaseException as exc:
        print("RESULT=FAIL")
        print("TYPE=" + type(exc).__name__)
        print("MSG=" + " ".join(str(exc).split())[:220])
        frames = [f for f in traceback.extract_tb(exc.__traceback__) if "src" in f.filename]
        if frames:
            print("AT=" + frames[-1].filename.split("src")[-1].replace("\\", "/"))


def _mcp():
    from src.infrastructure.composition import build_secure_mcp_runtime_from_env
    runtime = build_secure_mcp_runtime_from_env()
    return {"SERVERS": len(getattr(getattr(runtime, "manifest", None), "servers", ()))}


def _sandbox():
    from src.infrastructure.composition import build_remote_sandbox_from_env
    build_remote_sandbox_from_env()
    return {}


def _tick():
    from src.infrastructure.composition import build_tick_runtime
    build_tick_runtime()
    return {}


def _app():
    from src.infrastructure.api.main import create_app
    app = create_app(readiness_probe=lambda: [])
    return {"PATHS": len(app.openapi().get("paths", {}))}


# 🔒 순서는 **가벼운 것부터**. `create_app` 이 가장 무겁고 가장 많은 것을 조립하므로 맨 뒤다.
probe("mcp", _mcp)
probe("sandbox", _sandbox)
probe("tick", _tick)
probe("app", _app)
"""


def _run_all_probes() -> dict[str, dict[str, str]]:
    """네 탐침을 **한 자식 프로세스에서** 돌린다.

    🔴 **처음엔 탐침마다 프로세스를 나눴다가 CI 를 30분 한도로 밀어냈다** (실측 2026-08-28:
       23.2분 → 30.5분 timeout). 원인은 앱 import 가 **네 번**이었던 것 — 로컬에서 88초인
       것이 CI 에서는 +7분이었다. ⚠️ 그리고 timeout 은 *"실패"* 가 아니라 **"끝나지 않았다"**
       라서, 그 실행은 통과에 대해서도 실패에 대해서도 아무 말을 하지 않았다
       (`[[red-gate-hides-defects]]`).

    🔒 한 프로세스로 합칠 때의 위험은 **앞 탐침이 뒤를 오염시키는 것**이다. 그래서
       `create_app` 을 **맨 뒤**에 둔다 — 그것이 가장 많은 것을 조립하므로, 앞의 가벼운
       빌더들이 그 결과를 바꾸는 쪽이지 반대가 아니다. 합치기 전후의 네 결과가 같음을
       확인했다(mcp OK · sandbox OK · tick FAIL/DeepAgent · app FAIL/MockAdapter).
    """
    proc = subprocess.run(
        [str(_PY), "-c", _CHILD],
        cwd=_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=_prod_env(),
        timeout=300,
    )
    results: dict[str, dict[str, str]] = {}
    current: dict[str, str] | None = None
    for line in (proc.stdout or "").splitlines():
        if line.startswith("### "):
            current = {}
            results[line[4:].strip()] = current
        elif current is not None and "=" in line and line.split("=", 1)[0].isupper():
            key, value = line.split("=", 1)
            current.setdefault(key, value)
    if not results:  # 자식이 아예 못 떴다 — 값은 싣지 않는다
        crash = {"RESULT": "CRASH", "MSG": " ".join((proc.stderr or "").split())[-300:]}
        results = {name: crash for name in ("mcp", "sandbox", "tick", "app")}
    return results


@pytest.fixture(scope="module")
def probes() -> dict[str, dict[str, str]]:
    """조립 탐침 결과. 🔒 **모듈당 한 번만** 돈다 — 이 파일의 비용 전부가 여기 있다."""
    return _run_all_probes()


def test_reviewed_mcp_manifest_satisfies_the_prod_contract(probes) -> None:
    """🥇 **R-1 판정의 절반** — MCP 는 *검수 산출물*을 요구하지 살아 있는 서버를 요구하지 않는다.

    `build_secure_mcp_runtime_from_env` 의 docstring 이 의도를 적고 있다 —
    *"production cannot silently **omit** it."* 요점은 *"MCP 가 살아 있어야 한다"* 가 아니라
    **"모르고 빠뜨릴 수 없다"** 이고, 핀으로 박은 매니페스트가 그 요구를 만족시킨다.
    여기 쓰는 `https://mcp.invalid` 는 **닿지 않는 주소**이고, 그런데도 조립은 성립한다.

    🔒 누가 이 계약을 *"실제 접속"* 으로 좁히면 여기가 빨개진다. 그때는 테스트를 고치는
    것이 아니라 **종착점 정의(PLAN_60 §1 T1 · U4)를 다시 받아야 한다** — GCP 없이는
    prod 조립이 불가능해지기 때문이다.

    ⚠️ **조립이 성립한다 ≠ 동작한다.** 이 매니페스트로 뜬 프로세스는 첫 MCP 호출에서
    죽는다. 그 구별은 T2(부재 시 동작 선언)가 따로 들고 있어야 한다.
    """
    result = probes["mcp"]
    assert result.get("RESULT") == "OK", (
        f"MCP 런타임 조립이 실패했다: {result.get('TYPE')} — {result.get('MSG', '')[:180]}\n"
        f"at {result.get('AT', '?')}"
    )
    # 🔒 양성 대조 — 매니페스트가 실제로 서버를 실었는가. 0이면 위 OK 가 공허하다.
    assert int(result.get("SERVERS", "0")) >= 1, "매니페스트가 서버를 하나도 안 실었다"


def test_reviewed_sandbox_profile_satisfies_the_prod_contract(probes) -> None:
    """🥇 **R-1 판정의 나머지 절반** — 샌드박스도 *검수 산출물*이다.

    `https://sandbox.invalid` 는 응답하지 않는 주소인데 어댑터 조립은 성립한다. 실제 실행
    서비스는 **런타임에** 필요하지 조립에는 필요 없다.

    ⚠️ 계약은 좁다 — endpoint 에 **경로·userinfo 가 붙으면 거부**되고, credential ref 는
    `cred://host/path` 여야 한다. 그 좁음이 이 테스트를 살아 있게 한다(뮤테이션으로 확인).
    """
    result = probes["sandbox"]
    assert result.get("RESULT") == "OK", (
        f"샌드박스 어댑터 조립이 실패했다: {result.get('TYPE')} — {result.get('MSG', '')[:180]}\n"
        f"at {result.get('AT', '?')}"
    )


def test_payment_adapter_is_the_first_code_gap(probes) -> None:
    """🔴 **A1** — 실 `PaymentGatewayPort` 어댑터가 없어 API **전체**가 안 뜬다.

    `create_app` 이 `build_onboarding_service` 를 **무조건** 부르므로 결제 하나가 앱 전부를
    막는다. 선행은 D3(PG 벤더 선정)이고 그것이 이 계획 최장 리드타임이다.

    🔒 이 단언은 **공백을 등재**한다(`[[register-gaps-as-sensors]]`). 어댑터가 생기면 여기가
    빨개지고, 그때 이 테스트를 지우는 것이 아니라 **T1 쪽으로 옮겨 적어야** 한다.
    """
    result = probes["app"]
    assert result.get("RESULT") == "FAIL", (
        "prod 조립이 성공했다 — A1 이 해소됐다는 뜻이다. "
        "`test_prod_assembly_succeeds_with_reviewed_artifacts` 의 awaiting_impl 을 풀고 "
        "PLAN_60 P1 Exit 를 판정하라."
    )
    assert result.get("TYPE") == "MockAdapterInProduction", (
        f"기대한 A1 이 아니라 {result.get('TYPE')} 에서 막혔다: {result.get('MSG', '')[:160]}\n"
        f"at {result.get('AT', '?')}"
    )


def test_deep_agent_runtime_has_no_production_supplier(probes) -> None:
    """🔴 **A2** — `/tick` 이 요구하는 런타임을 **넘겨주는 호출자가 0건**이다.

    ⚠️ A1 이 이것을 가리고 있다 — `create_app` 이 결제에서 먼저 죽으므로 그 뒤는 *"실패"*
    가 아니라 **"실행된 적 없음"** 이다(`[[red-gate-hides-defects]]`). 그래서 여기서는
    `build_tick_runtime()` 을 **직접** 불러 따로 관측한다.

    🔒 고칠 때 `[[hard-fail-default-needs-a-supplier]]` 를 기억하라 — 옵션 인자를 안 넘기면
    "미설정" 이 아니라 **동작**이 된다. 주입을 더하면 **안 넘기는 쪽도** 단언하라.
    """
    result = probes["tick"]
    assert result.get("RESULT") == "FAIL", (
        "`build_tick_runtime()` 이 prod 에서 조립됐다 — A2 가 해소됐다는 뜻이다. "
        "주입 지점의 양성 대조(안 넘기면 여전히 막히는가)를 함께 확인하고 이 센서를 옮겨 적어라."
    )
    assert "Deep Agent runtime" in result.get("MSG", ""), (
        f"기대한 A2 가 아니라 다른 곳에서 막혔다: {result.get('MSG', '')[:160]}\n"
        f"at {result.get('AT', '?')}"
    )


@pytest.mark.awaiting_impl("PLAN_60 P1.3·P1.4 — deep_agent_runtime 주입 + 실 결제 어댑터 골격")
def test_prod_assembly_succeeds_with_reviewed_artifacts(probes) -> None:
    """§1 T1 — `APP_ENV=prod` + 더미 시크릿으로 앱이 조립된다.

    ⚠️ **더미로 뜨는 것은 "동작한다" 가 아니다.** 조립이 성립한다는 뜻이고, 실제 동작은
    실 값 + 실 자원이 필요하다. T2(부재 시 동작 선언)·T3(게이트→활성화 지도)가 그 구별을
    따로 들고 있어야 한다.
    """
    result = probes["app"]
    assert result.get("RESULT") == "OK", (
        f"{result.get('TYPE')}: {result.get('MSG', '')[:200]} at {result.get('AT', '?')}"
    )
    assert int(result.get("PATHS", "0")) > 100
