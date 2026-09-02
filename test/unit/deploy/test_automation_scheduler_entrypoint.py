"""자동화 스케줄러 Job — **자율 run 의 요청자를 서비스 주체로** (PLAN_60 P2.7 · 진단 A4).

## 무엇을 풀었나

`build_automation_event_worker` 는 실물이 있는데 **부르는 곳이 시연 시드뿐**이었다.
그리고 그 워커는 편의 기능이 아니라 **인가 경계**다:

제품 경로가 만든 run 은 `actor_id=점주` 를 싣는다. 그 run 의 에이전트가 집행하면 승인
행의 `requester_actor_id` 가 점주가 되고, 검토함 질의는 `requester_actor_id <> 조회자`
로 **그 행을 제외한다.** 🔒 그 제외는 결함이 아니라 **직무분리**다 — 고칠 자리는 질의가
아니라 요청자이고, 자율 run 은 **서비스 주체**가 소유해야 한다.

⚠️ 그래서 이 Job 이 없으면 증상이 *"승인 요청이 안 보인다"* 하나뿐이고, 그것은 *"승인할
것이 없다"* 와 구별되지 않는다([[red-gate-hides-defects]]).

## 🔒 셋이 **함께** 있어야 자동화가 실제로 발화한다

진입점 · 배포 Job · Scheduler. 하나만 빠져도 증상이 다르고 전부 조용하다.
"""

from __future__ import annotations

from pathlib import Path

_ROOT = Path(__file__).resolve().parents[3]
_ENTRYPOINT = _ROOT / "scripts" / "workers" / "run_automation_scheduler.py"
_DEPLOY = _ROOT / ".github" / "workflows" / "backend-deploy.yml"
_DOCKERFILE = _ROOT / "deploy" / "api" / "Dockerfile"


def test_entrypoint_exists_and_the_deploy_knows_it() -> None:
    assert _ENTRYPOINT.exists(), f"{_ENTRYPOINT.name} 이 없다"
    deploy = _DEPLOY.read_text(encoding="utf-8")
    assert "scripts/workers/run_automation_scheduler.py" in deploy, (
        "배포 워크플로가 자동화 스케줄러 Job 을 모른다"
    )
    assert "AUTOMATION_SCHEDULE" in deploy, (
        "Job 만 있고 Scheduler 가 없으면 아무도 그것을 치지 않는다 — "
        "배포는 성공하고 자동화는 영원히 안 돈다"
    )


def test_the_entrypoint_is_actually_in_the_runtime_image() -> None:
    """🔴 `scripts/` 는 **파일 단위로만** 복사된다 — Job 을 만들어도 실행 파일이 없다."""
    dockerfile = _DOCKERFILE.read_text(encoding="utf-8")
    assert "scripts/workers/run_automation_scheduler.py" in dockerfile, (
        "런타임 이미지에 자동화 스케줄러 진입점이 없다"
    )


def test_the_schedule_is_fine_grained_enough_for_minute_crons() -> None:
    """🚨 **주기가 성긴 것이 곧 누락이다.**

    `automation_registry.cron_expr` 는 **분** 단위로 걸린다. Scheduler 를 그보다 드물게
    치면 그 사이에 걸린 일정이 **조용히 건너뛰어진다** — 오류가 아니라 침묵이다.

    🔒 `event_id` 가 분에 결속돼 있어 자주 치는 것은 안전하다(같은 분의 재실행은 run 을
    복제하지 않는다). 그러니 성긴 쪽만 위험하다.
    """
    deploy = _DEPLOY.read_text(encoding="utf-8")
    line = next(ln for ln in deploy.splitlines() if ln.strip().startswith("AUTOMATION_SCHEDULE:"))
    assert "'* * * * *'" in line, (
        f"자동화 Scheduler 의 기본 주기가 매분이 아니다: {line.strip()}\n"
        "분 단위 cron 이 등록될 수 있으므로 그보다 드물게 치면 일정이 누락된다."
    )


def test_the_required_deploy_vars_include_the_new_job() -> None:
    """🔒 빈 값 변수로 조용히 배포되지 않게([[github-free-tier-silent-walls]])."""
    deploy = _DEPLOY.read_text(encoding="utf-8")
    assert "AUTOMATION_JOB AUTOMATION_SCHEDULE" in deploy, (
        "필수 변수 검사 목록에 자동화 Job 이 없다 — 빈 값으로 배포될 수 있다"
    )


def test_the_job_is_not_executed_on_every_deploy() -> None:
    """🔒 배포마다 `execute` 하지 않는다 — 배포 횟수만큼 승인 요청이 생긴다."""
    deploy = _DEPLOY.read_text(encoding="utf-8")
    block = deploy[deploy.index("Deploy and schedule the automation scheduler job") :]
    if "\n      - name:" in block:
        block = block[: block.index("\n      - name:")]
    assert 'jobs execute "$AUTOMATION_JOB"' not in block, (
        "배포 스텝이 Job 을 직접 실행한다 — 주기 실행은 Scheduler 가 소유한다"
    )


# ---------------------------------------------------------------------------
# PLAN_60 P2.4 · 진단 A3 — Job 이 **발화할 것을 만드는가**
# ---------------------------------------------------------------------------
#
# 🔴 P2.7 이 스케줄러를 세웠지만 등록부를 채우는 production 경로가 없어서, 이 Job 은
#    매분 *"발화 0건"* 을 보고했고 그것은 한가한 분과 구별되지 않았다. 아래 셋이
#    **함께** 있어야 새 매장의 기본 자동화가 실제로 선다.


def test_the_job_provisions_before_it_fires() -> None:
    """🔒 순서가 중요하다 — 뒤에 두면 **한 주기 늦게** 발화한다(매분이라 무해해 보이지만,

    그 무해함이 *"프로비저닝이 아예 안 돌았다"* 와 같은 얼굴이 된다).
    """
    source = _ENTRYPOINT.read_text(encoding="utf-8")
    assert "build_automation_provisioner" in source, (
        "Job 이 프로비저너를 부르지 않는다 — 스케줄러는 있는 것만 발화한다"
    )
    assert source.index("build_automation_provisioner()") < source.index("scheduler.run_once()"), (
        "프로비저닝이 발화 뒤에 있다 — 새 매장은 한 주기를 통째로 건너뛴다"
    )


def test_the_automation_job_gets_the_service_role_dsn() -> None:
    """🔴 이것이 없으면 프로비저닝이 **조용히** 안 된다.

    `proactive_service_principals` 에는 `app` 역할의 INSERT 권한이 없다(0069). 그래서
    Job 이 `RUNTIME_SECRET_MAP` 만 받으면 `build_automation_provisioner()` 가 `None`
    이거나(개발) 예외다(prod) — 어느 쪽이든 **새 매장이 영원히 조용하다.**
    """
    deploy = _DEPLOY.read_text(encoding="utf-8")
    block = deploy[deploy.index("Deploy and schedule the automation scheduler job") :]
    if "\n      - name:" in block:
        block = block[: block.index("\n      - name:")]
    assert "STOREOS_SERVICE_DSN=${MIGRATION_SECRET_REF}" in block, (
        "자동화 Job 에 service-role DSN 이 없다 — 서비스 주체를 만들 수 없다"
    )
    assert '--set-secrets "$automation_secrets"' in block, (
        "Job 이 여전히 $RUNTIME_SECRET_MAP 만 받는다 — 위에서 만든 목록이 쓰이지 않는다"
    )


def test_the_public_api_service_never_gets_the_service_role_dsn() -> None:
    """🔒 **그 비대칭이 요점이다.** 앱이 *"사람이 아닌 주체"* 를 스스로 발급할 수 있으면

    승인 직무분리(자기 요청을 자기가 승인 불가)가 우회된다. 그래서 service-role DSN 은
    Job 에만 간다 — 리뷰된 `RUNTIME_SECRET_MAP` 키 목록에는 **없어야 한다.**
    """
    deploy = _DEPLOY.read_text(encoding="utf-8")
    required = deploy[deploy.index("required=(STOREOS_APP_DSN") :]
    required = required[: required.index(")\n")]
    assert "STOREOS_SERVICE_DSN" not in required, (
        "리뷰된 런타임 시크릿 목록에 service-role DSN 이 들어갔다 — "
        "공개 API 서비스가 서비스 주체를 발급할 수 있게 된다"
    )
