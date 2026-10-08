"""`/tick` 이 api 가 아니라 worker 표면에 있다 (PLAN_62 Phase 3 · D62-04).

## 왜 이 센서가 필요한가

라우트를 옮기는 것은 되돌리기 쉽다. 누가 편의를 위해 api 에 `/tick` 을 다시 달면 자율 실행
루프와 사용자 요청이 다시 같은 프로세스를 나눠 쓰게 되는데, **그 상태는 평상시에 아무
증상도 내지 않는다.** 부하가 겹치는 순간에만 대시보드가 느려지고, 그때는 원인이 라우트
위치라는 것이 보이지 않는다.

## 세 방향을 함께 본다

1. api 에 `/tick` 이 **없다**
2. worker 에 `/tick` 이 **있다**
3. worker 가 `create_app` 을 **부르지 않는다**

셋째가 특히 중요하다. worker 가 편의상 `create_app` 을 재사용하면 제품 서비스 30여 개가
함께 조립되고, 그 안의 `build_onboarding_service` 가 결제 벤더 게이트에 걸린다. 그러면
worker 도 사람 결정을 기다리게 되어 **벤더 결정 전에 자율 루프를 검증한다**는 이 계획의
전제(D62-05)가 무너진다.
"""

from __future__ import annotations

import ast
import re
import subprocess
from pathlib import Path

import pytest

API_MAIN = Path("src/infrastructure/api/main.py")
WORKER_MAIN = Path("src/infrastructure/api/worker_main.py")
SHARED = Path("src/infrastructure/api/internal_surface.py")
RUNTIME_TF = Path("infra/terraform/modules/runtime/main.tf")


def _route_paths(source: str) -> set[str]:
    """`@app.<verb>("<path>")` 데코레이터에서 경로를 뽑는다.

    ⚠️ AST 로 읽는다. 문자열 검색이면 주석에 적힌 `/tick` 도 잡혀서, 이 파일이 주석으로
    설명을 남기는 순간 스스로 빨개진다.
    """
    paths: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            continue
        for decorator in node.decorator_list:
            if not isinstance(decorator, ast.Call):
                continue
            func = decorator.func
            if not isinstance(func, ast.Attribute):
                continue
            value = func.value
            if not (isinstance(value, ast.Name) and value.id == "app"):
                continue
            if func.attr not in {"get", "post", "put", "patch", "delete"}:
                continue
            if decorator.args and isinstance(decorator.args[0], ast.Constant):
                literal = decorator.args[0].value
                if isinstance(literal, str):
                    paths.add(literal)
    return paths


@pytest.fixture(scope="module")
def api_routes() -> set[str]:
    return _route_paths(API_MAIN.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def worker_routes() -> set[str]:
    return _route_paths(WORKER_MAIN.read_text(encoding="utf-8"))


def test_the_api_surface_no_longer_serves_tick(api_routes: set[str]) -> None:
    assert "/tick" not in api_routes, (
        "`/tick` 이 api 표면에 되살아났다. 자율 실행 루프가 사용자 요청과 같은 프로세스를 "
        "나눠 쓰게 되고, 그 상태는 부하가 겹칠 때까지 아무 증상도 내지 않는다(D62-04)."
    )


def test_the_worker_surface_serves_tick(worker_routes: set[str]) -> None:
    assert "/tick" in worker_routes, (
        f"worker 에 `/tick` 이 없다. 있는 것: {sorted(worker_routes)}\n"
        "라우트가 어느 쪽에도 없으면 Scheduler 가 404 를 받는다. 404 는 재시도되지 않으므로 "
        "자율 루프가 **조용히 멈춘다**."
    )


def test_the_worker_carries_only_the_operational_surface(worker_routes: set[str]) -> None:
    """worker 가 제품 라우트를 들고 있지 않은가.

    들고 있으면 사용자 요청이 도달할 수 있는 표면이 하나 늘어난다. worker 는 내부 전용
    ingress 로 닫혀 있지만, 그 설정 하나가 유일한 방어가 되는 상태를 만들지 않는다.
    """
    assert worker_routes <= {"/tick"}, (
        f"worker 가 운영 표면 밖의 라우트를 들고 있다: {sorted(worker_routes - {'/tick'})}\n"
        "생존·준비 확인은 `internal_surface.install_health_routes` 가 붙인다."
    )


def test_the_worker_does_not_assemble_the_product_app() -> None:
    """🔴 worker 가 `create_app` 을 부르지 않는가.

    부르면 제품 서비스 30여 개가 함께 조립되고 그 안의 `build_onboarding_service` 가 결제
    벤더 게이트에 걸린다. 그러면 worker 도 사람 결정을 기다리게 되어, **벤더 결정 전에
    자율 루프를 검증한다**는 D62-05 의 전제가 무너진다.
    """
    source = WORKER_MAIN.read_text(encoding="utf-8")
    tree = ast.parse(source)
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            imported.update(alias.name for alias in node.names)
    forbidden = {"create_app", "build_onboarding_service", "build_payment_gateway_adapter"}
    leaked = sorted(imported & forbidden)
    assert not leaked, (
        f"worker 가 제품 조립을 끌어들인다: {leaked}\n"
        "그 순간 worker 도 결제 벤더 결정을 기다리게 된다(D62-05)."
    )


def test_both_surfaces_share_one_authenticator() -> None:
    """인증 구현이 하나인가.

    🔒 api 와 worker 가 각자 인증을 구현하면 두 사본이 갈리고, 한쪽만 느슨해져도 평상시에는
    아무 증상이 없다. 그 차이는 누가 시도해 볼 때 처음 드러난다.
    """
    shared = SHARED.read_text(encoding="utf-8")
    assert "def make_internal_authorizer" in shared, "공통 인증기가 사라졌다"
    for path in (API_MAIN, WORKER_MAIN):
        source = path.read_text(encoding="utf-8")
        assert "make_internal_authorizer" in source, (
            f"{path} 가 공통 인증기를 쓰지 않는다. 자체 구현이 생기면 두 사본이 갈린다."
        )
        assert "hmac.compare_digest" not in source, (
            f"{path} 에 자체 토큰 비교가 생겼다. 인증은 `internal_surface` 하나가 소유한다."
        )


def test_the_scheduler_targets_the_worker_service() -> None:
    """Scheduler 가 worker 를 치는가.

    🔴 라우트를 옮기고 이 대상을 안 바꾸면 Scheduler 가 없어진 경로를 계속 친다. 결과는
    오류가 아니라 404 이고, 404 는 재시도되지 않으므로 자율 루프가 조용히 멈춘다.
    """
    source = RUNTIME_TF.read_text(encoding="utf-8")
    target_lines = [line for line in source.splitlines() if "/tick" in line and "uri" in line]
    assert target_lines, "Scheduler 의 tick 대상 줄을 찾지 못했다"
    assert all('shared_image["worker"]' in line for line in target_lines), (
        "Scheduler 가 worker 가 아닌 것을 친다:\n" + "\n".join(target_lines)
    )


def test_the_worker_is_never_publicly_invokable() -> None:
    """worker 가 공개되지 않았는가.

    공개하면 누구나 자율 실행 루프를 발화시킬 수 있고, 앱 수준 인증이 유일한 방어가 된다.
    """
    source = RUNTIME_TF.read_text(encoding="utf-8")
    public_blocks = [
        block
        for block in source.split("resource ")
        if "allUsers" in block and "google_cloud_run_v2_service_iam_member" in block
    ]
    assert public_blocks, "공개 바인딩 블록을 찾지 못했다"
    for block in public_blocks:
        assert '"worker"' not in block, "worker 가 공개 호출 대상에 들어 있다:\n" + block[:400]


# ── 호출하는 쪽: api 표면에 `/tick` 을 겨누는 호출이 없다 (PLAN_70 D-25) ──────────────────────────

_ROOT = Path(__file__).resolve().parents[3]

#: 🔒 낡은 호출 중 **고치지 못하고 남겨 둔 것**. 파일 -> 사유. 고쳐서 호출이 사라지면
#: `test_the_stale_tick_callers_register_is_not_stale` 이 등재를 지우라고 실패한다.
_KNOWN_STALE_TICK_CALLERS: dict[str, str] = {
    "e2e/live/tests/08-schedule-and-payroll.spec.ts": (
        "D-56: `runTick` 이 `playwright.live.config.ts` 가 띄우는 api 앱의 `/tick` 을 부른다(404). "
        "Playwright 는 같은 프로세스에서 tick 을 부를 수 없어 로컬 worker 진입점이 필요하다. "
        "그 진입점이 생기면 이 등재를 지운다."
    ),
}

#: TypeScript 쪽 호출: 템플릿 문자열의 `${..API_PORT}/tick`. Playwright 는 같은 프로세스에서 tick 을
#: 부를 수 없어 HTTP 로 겨누는데, 그 포트의 서버가 api 앱이면 404 다.
_TS_API_TICK = re.compile(r"\$\{[A-Z_]*API_PORT\}/tick")


def _tracked(prefixes: tuple[str, ...], suffix: str) -> list[str]:
    """추적·신규 파일. `-z` 가 없으면 한글 경로가 escape 돼 통째로 빠진다."""
    result = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", *prefixes],
        capture_output=True,
        text=True,
        encoding="utf-8",
        cwd=_ROOT,
        check=True,
    )
    return sorted(p for p in result.stdout.split("\0") if p.endswith(suffix))


def _python_calls_aimed_at_the_api_tick(source: str) -> list[int]:
    """`urllib.request.Request(<API_BASE 또는 API_PORT 로 만든 URL>/tick)` 호출의 줄 번호.

    AST 로 읽는다. 문자열 검색이면 주석과 독스트링에 적힌 `/tick` 설명도 잡혀서, 이 시험이
    고쳐진 코드의 설명 때문에 빨개진다.
    """
    lines: list[int] = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
        if name != "Request" or not node.args:
            continue
        url = ast.unparse(node.args[0])
        if ("API_BASE" in url or "API_PORT" in url) and "/tick" in url:
            lines.append(node.lineno)
    return lines


def _stale_tick_callers() -> dict[str, list[int]]:
    found: dict[str, list[int]] = {}
    for path in _tracked(("scripts",), ".py"):
        lines = _python_calls_aimed_at_the_api_tick((_ROOT / path).read_text(encoding="utf-8"))
        if lines:
            found[path] = lines
    for path in _tracked(("e2e",), ".ts"):
        text = (_ROOT / path).read_text(encoding="utf-8")
        lines = [text.count("\n", 0, match.start()) + 1 for match in _TS_API_TICK.finditer(text)]
        if lines:
            found[path] = lines
    return found


def test_the_caller_probe_is_not_blind() -> None:
    """🔒 양성·음성 대조. 탐침이 늘 빈 결과를 내면 아래 규칙은 아무것도 지키지 못한다."""
    flagged = [
        'urllib.request.Request(f"{API_BASE}/tick", data=b"{}", method="POST")',
        'Request(API_BASE + "/tick")',
        'Request(f"http://127.0.0.1:{LIVE_API_PORT}/tick")',
    ]
    for code in flagged:
        assert _python_calls_aimed_at_the_api_tick(code) == [1], code
    clean = [
        'Request(f"{WORKER_BASE}/tick")',  # 다른 표면
        'Request(f"{API_BASE}/healthz")',  # 다른 경로
        '"""API_BASE 의 /tick 은 없다."""\nx = 1',  # 설명 문장
        '# Request(f"{API_BASE}/tick")\nx = 1',  # 주석
    ]
    for code in clean:
        assert _python_calls_aimed_at_the_api_tick(code) == [], code
    assert _TS_API_TICK.search("`http://127.0.0.1:${LIVE_API_PORT}/tick`")
    assert not _TS_API_TICK.search("`http://127.0.0.1:${LIVE_API_PORT}/healthz`")
    assert not _TS_API_TICK.search("`http://127.0.0.1:${WORKER_PORT}/tick`")
    assert len(_tracked(("scripts",), ".py")) > 50 and len(_tracked(("e2e",), ".ts")) > 20


def test_no_caller_aims_tick_at_the_api_surface() -> None:
    """🔴 api 앱에는 `/tick` 이 없다 - 거기로 쏘는 호출은 404 를 받는다.

    실측(PLAN_70 D-25): 시연 시드가 `API_BASE`(= `run_local_dev_api.py` 의 api 앱)로 `/tick` 을
    쏘았고, 404 본문에는 `errors` 목록이 없어서 시드가 '골든 평가 외 오류' 로 올려 매번 실패했다.
    tick 은 worker 앱(`worker_main.py`)이 소유한다.
    """
    offenders = {
        path: lines
        for path, lines in _stale_tick_callers().items()
        if path not in _KNOWN_STALE_TICK_CALLERS
    }
    assert offenders == {}, (
        "api 표면으로 `/tick` 을 겨누는 호출이 있다(404): "
        + ", ".join(f"{path}:{lines}" for path, lines in sorted(offenders.items()))
        + "\n프로세스 안에서 `build_tick_runtime()` 을 부르거나 worker 진입점을 쓴다."
    )


def test_the_stale_tick_callers_register_is_not_stale() -> None:
    """등재는 문제보다 오래 살지 않는다 - 호출이 사라졌으면 등재를 지운다."""
    found = _stale_tick_callers()
    for path, reason in _KNOWN_STALE_TICK_CALLERS.items():
        assert reason.strip(), f"{path}: 사유가 비었다"
        assert path in found, f"{path} 의 낡은 `/tick` 호출이 없어졌다 - 등재를 지워라"
