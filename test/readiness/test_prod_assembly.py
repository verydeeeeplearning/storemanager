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
# 🔴 **`sys.executable` 이어야 한다 — 경로를 지어내면 안 된다** (CI 실측 2026-08-29).
#    여기 `.venv/Scripts/python.exe` 를 박아 뒀더니 로컬은 초록인데 CI 가 통째로 빨갰다:
#    Linux 러너에는 `Scripts/` 가 없고(`bin/`), uv 가상환경 위치도 다를 수 있다.
#    로컬 초록이 **"내 기계에서"** 라는 진술이 되는 정확한 모양이다
#    ([[ambient-state-makes-local-green-lie]]).
#    ⚠️ 이것은 env 격리와 무관하다 — 자식은 여전히 **깨끗한 env** 로 띄운다(아래 `_prod_env`).
_PY = sys.executable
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
    sys.path.insert(0, str(_ROOT / "scripts" / "dev"))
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


def _app_with_stub_vendor():
    # 벤더 자리만 메우고 다시 세운다 — **문 뒤에 무엇이 있는지** 재려는 것이다.
    #
    # 🔒 꽂는 곳은 이 자식 프로세스뿐이다. 레포의 `VENDOR_TRANSPORTS` 는 비어 있는 채고,
    #    그 부재는 `test_payment_gateway.py::test_no_vendor_transport_is_registered_yet`
    #    가 따로 지킨다.
    # 🔒 env 도 여기서 넣는다. `_prod_env()` 에 넣으면 **바로 앞 탐침(app)이 통과해 버려**
    #    "첫 공백이 벤더" 라는 단언이 공허해진다 — 두 탐침이 서로를 지운다.
    import os
    from src.infrastructure.drivers import payment_gateway as pg

    class _StubTransport:
        vendor = "probe"

        def issue(self, *, customer_key, auth_key, idempotency_key):
            raise NotImplementedError("조립만 재는 탐침이다 — 호출되면 안 된다")

        def revoke(self, *, customer_key, billing_key, idempotency_key):
            raise NotImplementedError("조립만 재는 탐침이다 — 호출되면 안 된다")

    pg.VENDOR_TRANSPORTS["probe"] = lambda credentials: _StubTransport()
    os.environ["PAYMENT_GATEWAY_VENDOR"] = "probe"
    os.environ["PAYMENT_GATEWAY_API_KEY"] = "probe-not-a-real-credential"

    from src.infrastructure.api.main import create_app
    app = create_app(readiness_probe=lambda: [])
    return {"PATHS": len(app.openapi().get("paths", {}))}


# 🔒 순서는 **가벼운 것부터**. `create_app` 이 가장 무겁고 가장 많은 것을 조립하므로 맨 뒤다.
# ⚠️ `app_with_stub_vendor` 는 **`app` 뒤여야 한다.** 그것이 `os.environ` 과 벤더 등록부를
#    바꾸므로, 앞에 두면 `app` 탐침이 그 상태를 물려받아 "첫 공백이 벤더" 가 거짓이 된다.
probe("mcp", _mcp)
probe("sandbox", _sandbox)
probe("tick", _tick)
probe("app", _app)
probe("app_with_stub_vendor", _app_with_stub_vendor)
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
        [_PY, "-c", _CHILD],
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
    """🔴 **A1** — prod 조립이 **처음** 걸리는 자리. 이제 코드가 아니라 **사람 결정**이다.

    ⚠️ **"첫" 과 "유일한" 은 다르다.** 이 단언은 *첫 공백이 벤더*임만 증명한다 — 벤더 뒤에
       또 다른 `APP_ENV=prod requires …` 가 있을 수 있고, 그러면 *"사람 결정만 남았다"* 는
       보고가 틀린 것이 된다. 그 *"유일한"* 은 아래
       `test_the_payment_vendor_is_the_only_thing_left_behind_t1` 이 따로 잰다
       (한때 이 자리에 근거 없이 적혀 있던 말이다).

    ## 무엇이 바뀌었나 (PLAN_60 P1.4, 2026-08-29)

    종전에는 `MockAdapterInProduction` 에서 막혔다 — `build_onboarding_service` 가 모의
    어댑터를 **무조건** 조립했고, 그 모의는 prod 에서 생성 자체를 거부하기 때문이다. 그
    오류는 모의 클래스 이름만 가리켜 **원인을 말해 주지 않았다**(지도 어댑터가 똑같은
    모양이었고 `build_map_search_adapter` 가 같은 방식으로 풀었다).

    이제 벤더 중립 어댑터(`BillingKeyPaymentGateway`)가 서 있고, 막는 것은 **B1(PG 벤더
    선정)** 이다. 오류가 그 사실을 그대로 말한다.

    🥇 **바뀐 것은 "왜 못 뜨는가" 의 정확도다.** 코드 공백 → 사람 결정. 그 구별이 없으면
    다음 사람이 어댑터를 또 짠다.

    🔒 이 단언은 **공백을 등재**한다(`[[register-gaps-as-sensors]]`). 벤더가 정해져
    `VENDOR_TRANSPORTS` 에 전송이 들어가면 여기가 빨개지고, 그때 이 테스트를 지우는 것이
    아니라 **T1 쪽으로 옮겨 적어야** 한다.
    """
    result = probes["app"]
    assert result.get("RESULT") == "FAIL", (
        "prod 조립이 성공했다 — A1 이 해소됐다는 뜻이다. "
        "`test_prod_assembly_succeeds_with_reviewed_artifacts` 의 awaiting_impl 을 풀고 "
        "PLAN_60 P1 Exit 를 판정하라."
    )
    message = result.get("MSG", "")
    assert "PAYMENT_GATEWAY_VENDOR" in message, (
        f"기대한 A1(벤더 미선정)이 아니라 {result.get('TYPE')} 에서 막혔다: {message[:160]}\n"
        f"at {result.get('AT', '?')}"
    )
    assert result.get("TYPE") != "MockAdapterInProduction", (
        "모의 어댑터가 다시 무조건 조립되고 있다 — 그 오류는 원인(벤더 미선정)을 "
        "말해 주지 않아서 다음 사람이 어댑터를 또 짜게 만든다"
    )


def test_the_payment_vendor_is_the_only_thing_left_behind_t1(probes) -> None:
    """🥇 **문 뒤에 무엇이 있나** — 벤더를 고르지 않고 그 자리만 메워서 잰다.

    ## 왜 이 테스트가 따로 필요한가

    바로 위 `test_payment_adapter_is_the_first_code_gap` 이 증명하는 것은 *"**첫** 공백이
    벤더"* 다. 그런데 그 docstring 은 *"prod 조립의 **유일한** 잔여 차단"* 이라고 적는다.
    **두 문장은 다르다** — 벤더를 고른 다음 33번째 `APP_ENV=prod requires …` 를 만날
    수도 있고, 그러면 *"사람 결정만 남았다"* 는 보고가 틀린 것이 된다.

    🔴 이 레포는 그 구별에서 이미 한 번 틀렸다. 초판 진단이 *"차단 두 곳"* 이라고 적었는데
    실측하면 `composition.py` 한 파일에만 prod 게이트가 **32곳**이었고, 지목된 둘 중 둘이
    오분류였다(재진단 §3.3). **읽어서는 안 보이고 돌려야 보인다.**

    ## 무엇을 재나

    자식 프로세스 안에서만 `VENDOR_TRANSPORTS` 에 더미 전송을 꽂고 `create_app()` 을 다시
    부른다. 성공하면 **벤더 뒤에 코드 공백이 없다**는 뜻이다.

    🔒 **이것은 T1 이 아니다.** 여기 초록은 *"prod 가 준비됐다"* 가 아니라
    *"남은 것이 코드가 아니다"* 만 말한다. T1 은 **실제 벤더 전송**으로 조립되는 것이고
    그 단언은 `test_prod_assembly_succeeds_with_reviewed_artifacts` 가 들고 있다(아직 RED).
    ⚠️ 이 둘을 섞으면 게이트가 자기 반대를 증거로 쓰게 된다.

    ## 이 단언이 빨개지면

    벤더 뒤에 **새 코드 공백이 생겼다**는 뜻이다. 그때 할 일은 이 테스트를 무르게 하는 것이
    아니라, 그 공백을 `PLAN_60 P1` 으로 되돌리고 *"남은 것은 사람 결정뿐"* 이라는 보고를
    **철회**하는 것이다.
    """
    result = probes.get("app_with_stub_vendor", {})
    assert result.get("RESULT") == "OK", (
        "더미 벤더 전송을 꽂아도 prod 조립이 실패한다 — 즉 **벤더 뒤에 코드 공백이 더 있다**. "
        f"{result.get('TYPE')}: {result.get('MSG', '')[:200]} "
        f"at {result.get('AT', '?')} — "
        "🔴 '남은 것은 사람 결정(B1)뿐' 이라는 보고를 철회하고 이 공백을 PLAN_60 P1 으로 "
        "되돌려라."
    )
    # 🔒 양성 대조 — 조립이 "성공" 했는데 라우트가 0이면 위 OK 는 공허하다.
    assert int(result.get("PATHS", "0")) >= 100, (
        f"조립은 성공했다는데 라우트가 {result.get('PATHS')}개다 — 탐침이 앱을 덜 세웠거나 "
        "마운트가 조용히 사라졌다."
    )


def test_prod_tick_assembles_without_an_in_tick_deep_agent_runtime(probes) -> None:
    """✅ **A2 해소** — `/tick` 은 더 이상 in-tick 조사 런타임을 요구하지 않는다.

    ## 무엇이 바뀌었나 (PLAN_60 P1.3, 2026-08-29)

    종전에 이 자리는 *"`/tick` 이 요구하는 런타임을 **넘겨주는 호출자가 0건**"* 을 등재하던
    센서였다. 조사가 tick **밖**으로 옮겨지면서(사용자 결정 2026-08-28) 그 요구는 걷혔고,
    이 탐침은 `RESULT=OK` 로 뒤집혔다 — 그래서 **지우지 않고 옮겨 적는다.**

    🔒 `[[hard-fail-default-needs-a-supplier]]` — 이제 중요한 것은 *"없어도 뜬다"* 가
    **조용한 미배선**이 되지 않는 것이다. 그 자리는
    `test/unit/deploy/test_dossier_worker_entrypoint.py` 가 지킨다: 진입점 · composition
    빌더 · 런타임 이미지 COPY · 배포 Job 등재 · **저장소 없이 만들어지지 않음**.

    ⚠️ 그 파일이 사라지면 이 완화는 그냥 구멍이 된다. 여기서 그 존재를 함께 못박는다.
    """
    result = probes["tick"]
    assert result.get("RESULT") == "OK", (
        f"prod `/tick` 조립이 실패했다: {result.get('TYPE')} — {result.get('MSG', '')[:180]}\n"
        f"at {result.get('AT', '?')}"
    )
    assert "Deep Agent runtime" not in result.get("MSG", ""), (
        "in-tick 조사 런타임 요구가 되살아났다 — 그것을 넘겨주는 production 코드는 없다"
    )
    replacement = _ROOT / "test" / "unit" / "deploy" / "test_dossier_worker_entrypoint.py"
    assert replacement.exists(), (
        "완화의 대체 센서가 사라졌다 — 조사가 아무 데서도 안 도는 것이 "
        "아무 신호도 내지 않는 상태로 돌아간다([[register-gaps-as-sensors]])"
    )


@pytest.mark.awaiting_impl(
    "PLAN_60 P1.4 — B1(결제 벤더) 결정 대기. 그날 할 일 셋(2026-08-30 실측 확인): "
    "① VENDOR_TRANSPORTS 에 실 전송 등록 "
    "② _prod_env() 에 PAYMENT_GATEWAY_VENDOR·PAYMENT_GATEWAY_API_KEY 추가 "
    "③ 이 마커 제거. 그러면 이 테스트가 초록이 되고 "
    "test_payment_adapter_is_the_first_code_gap 이 빨개진다 — 지우지 말고 옮겨 적어라."
)
def test_prod_assembly_succeeds_with_reviewed_artifacts(probes) -> None:
    """§1 T1 — `APP_ENV=prod` + 더미 시크릿으로 앱이 조립된다.

    ⚠️ **더미로 뜨는 것은 "동작한다" 가 아니다.** 조립이 성립한다는 뜻이고, 실제 동작은
    실 값 + 실 자원이 필요하다. T2(부재 시 동작 선언)·T3(게이트→활성화 지도)가 그 구별을
    따로 들고 있어야 한다.

    ## 🔴 이 본문은 **한 번도 실행된 적이 없다** — 그래서 미리 돌려 봤다

    `awaiting_impl` 은 자동 skip 이라, 이 단언이 옳은지는 마커를 떼는 날 **처음** 드러난다.
    그날 아무도 없는 자리에서 틀린 것을 발견하면 인수인계가 그 자리에서 막힌다.

    그래서 벤더가 정해진 날을 흉내 내 봤다(위 마커의 ①②③ 을 임시로 적용 후 원복):

    | | 지금 | 흉내 낸 뒤 |
    |---|---|---|
    | 이 테스트(T1) | SKIPPED | ✅ **GREEN** |
    | `..._first_code_gap` | GREEN | 🔴 **RED** — *"prod 조립이 성공했다 — A1 이 해소됐다"* |

    🥇 **둘 다여야 인수인계다.** 형제가 초록으로 남으면 그날 이후로도 *"아직 벤더가 없다"*
    라고 계속 말하게 된다 — 그 실패는 조용하고, 다음 사람은 그것을 사실로 읽는다.
    """
    result = probes["app"]
    assert result.get("RESULT") == "OK", (
        f"{result.get('TYPE')}: {result.get('MSG', '')[:200]} at {result.get('AT', '?')}"
    )
    assert int(result.get("PATHS", "0")) > 100
