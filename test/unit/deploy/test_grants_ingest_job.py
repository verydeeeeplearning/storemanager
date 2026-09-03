"""공고 인입이 **운영에서 실제로 돌 수 있는가** (PLAN_54 C9 Phase 7 · PLAN_34 A.12).

## 🔴 무엇이 있었나 (실측 2026-08-23)

`scripts/workers/run_grants_ingest.py` 는 자기 docstring 첫 줄에 이렇게 적어 두었다 —
*"지원금 공고 인입 배치 진입점 — Cloud Run Job 이 주기적으로 치는 명령"*. 그런데 그 Job 은
없었다. 게다가 **그 스크립트가 배포 이미지에도 없었다**: `deploy/api/Dockerfile` 은
`scripts/` 를 파일 단위로만 복사하는데 그 목록에서 빠져 있었다.

그래서 세 겹이 동시에 비어 있었다 — 이미지에 없고, 잡이 없고, 자격증명이 안 실린다.
결과는 `grants_catalog` 가 영원히 비는 것이고, 그것은 **실패로 보이지 않는다**: F06 은
*"지금 맞는 공고가 없습니다"* 라는 정상 화면을 띄운다. C9 Phase 2–6 이 만든 화면 전부가
그 위에서 아무 데이터 없이 도는 상태였다.

🔒 이 파일은 세 겹을 **각각** 단언한다. 하나만 고치면 나머지 둘이 다른 증상으로 남고,
   그 증상은 전부 "빈 목록" 으로 똑같이 보인다.
"""

from __future__ import annotations

import re
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[3]
_WORKFLOW = _ROOT / ".github" / "workflows" / "backend-deploy.yml"
_DOCKERFILE = _ROOT / "deploy" / "api" / "Dockerfile"
_SCRIPT = "scripts/workers/run_grants_ingest.py"


def _workflow() -> str:
    return _WORKFLOW.read_text(encoding="utf-8")


def test_the_entry_point_still_exists() -> None:
    """🔒 양성 대조 — 대상이 사라지면 아래 전부가 공허하다."""
    assert (_ROOT / _SCRIPT).is_file(), f"`{_SCRIPT}` 가 사라졌다 — 이 파일의 대상이 없다."


def test_the_script_is_in_the_deployed_image() -> None:
    """🔴 **잡을 만들어도 실행 파일이 없으면 죽는다.**

    `deploy/api/Dockerfile` 은 `COPY scripts/<name>` 를 한 줄씩 적는다 — 디렉터리째
    복사하지 않는다. 그 설계는 의도된 것이지만(배포 이미지에 개발 스크립트를 안 넣는다),
    새 배치를 만들 때 **한 줄을 잊으면 조용히 빠진다.**
    """
    dockerfile = _DOCKERFILE.read_text(encoding="utf-8")
    assert f"COPY {_SCRIPT} " in dockerfile, (
        f"`{_SCRIPT}` 가 배포 이미지에 없다. Job 을 만들어도 `python {_SCRIPT}` 가 "
        f"파일을 못 찾아 죽는다."
    )


def test_a_cloud_run_job_runs_the_ingest() -> None:
    """잡이 그 스크립트를 명령으로 갖는다."""
    source = _workflow()
    assert "GRANTS_INGEST_JOB:" in source, "인입 잡 이름이 선언돼 있지 않다."
    assert re.search(r'gcloud run jobs deploy "\$GRANTS_INGEST_JOB"', source), (
        "인입 잡을 만드는 단계가 없다 — 스크립트만 있고 운영에서 도는 것이 없다."
    )
    assert f"--args {_SCRIPT}" in source, f"잡이 `{_SCRIPT}` 를 실행하지 않는다."


def test_the_job_is_scheduled_and_not_executed_at_deploy_time() -> None:
    """🔒 **주기 실행은 Scheduler 가, 배포는 배포만.**

    🔴 배포마다 `execute` 하면 외부 공고 API 를 배포 횟수만큼 치게 되고 그 호출은
       되돌릴 수 없다. 반대로 Scheduler 가 없으면 잡은 만들어졌는데 **아무도 치지 않는다** —
       이 Phase 가 고치려는 상태 그대로다.
    """
    source = _workflow()
    assert re.search(r'gcloud scheduler jobs (create|update) http "\$GRANTS_INGEST_JOB"', source), (
        "인입 잡을 주기적으로 치는 Scheduler 가 없다 — 만들어 두고 부르지 않는 상태다."
    )
    assert 'gcloud run jobs execute "$GRANTS_INGEST_JOB"' not in source, (
        "배포마다 인입을 실행한다 — 외부 API 를 배포 횟수만큼 치게 된다."
    )
    # Cloud Run **Job** 은 URL 이 없다 — Admin API 의 `:run` 을 OAuth 로 친다(OIDC 아님).
    assert ":run" in source and "--oauth-service-account-email" in source, (
        "Job 을 치는 방식이 서비스용(OIDC + 서비스 URL)으로 바뀌었다 — Job 에는 URL 이 없다."
    )


def test_the_ingest_credential_and_owner_dsn_are_wired() -> None:
    """🔴 **자격증명이 없으면 실패가 아니라 0건이 된다.**

    드라이버는 정책·키가 없으면 egress 를 fail-closed 로 막는다. 잡은 성공으로 끝나고
    수집만 0건이다 — 그리고 0건은 이 배치에서 **정상**이다(공고가 없는 날이 있다).
    두 사실이 겹치면 아무 신호도 남지 않는다.

    🔒 소유자 롤 DSN 도 함께 본다. `grants_catalog` 는 전역 행이라 app 롤로는 RLS 가
       INSERT 를 막는다 — app DSN 이 실리면 이 잡은 매일 조용히 아무것도 못 넣는다.
    """
    source = _workflow()
    assert "BIZINFO_CRTFC_KEY" in source, (
        "기업마당 인증키가 운영 시크릿 목록에 없다 — 잡은 성공하고 수집만 0건이 된다."
    )
    assert "BIZINFO_CRTFC_KEY=${BIZINFO_KEY_SECRET_REF}" in source, (
        "인입 잡에 인증키가 실리지 않는다."
    )
    assert "STOREOS_SERVICE_DSN=${MIGRATION_SECRET_REF}" in source, (
        "인입 잡에 소유자 롤 DSN 이 실리지 않는다 — 전역 행 INSERT 가 RLS 에 막힌다."
    )
    assert "STOREOS_APP_DSN" not in _ingest_step(source), (
        "인입 잡에 app DSN 이 실렸다 — 전역 행을 못 쓰는 롤이다."
    )


def _ingest_step(source: str) -> str:
    """인입 단계 본문만 — 다른 단계의 같은 문자열에 헛맞지 않게."""
    start = source.index("Deploy and schedule the grant ingest job")
    end = source.index("- name:", start + 10)
    return source[start:end]


def test_the_schedule_is_daily_not_per_minute() -> None:
    """🔒 주기가 tick(매분)을 따라가지 않는지 본다.

    공고는 하루 단위로 뜨고 신선도(`ttl_days`)도 일 단위다. 매분 치면 외부 API 쿼터만
    쓰고, 그 쿼터 소진은 **다른 기능의 수집까지** 죽인다.
    """
    step = _ingest_step(_workflow())
    schedule = re.search(r'--schedule "([^"]+)"', step)
    assert schedule, "인입 스케줄을 못 읽었다."
    assert schedule.group(1) != "* * * * *", "인입을 매분 친다 — tick 과 같은 주기다."
    assert "$GRANTS_INGEST_SCHEDULE" in step, "주기가 상수로 박혔다 — 조정할 자리가 없다."
