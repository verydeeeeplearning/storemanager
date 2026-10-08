"""배포 워크플로가 읽는 GitHub 변수를 Terraform 출력에서 파생시킨다.

## 🔴 왜 이것이 필요한가

실측(2026-09-03): `.github/workflows/backend-deploy.yml` 과 `web-deploy.yml` 이 읽는
변수 51개 중 `production` 환경에 실재하는 것은 **2개**였다(`GCP_PROJECT_ID`·`GCP_REGION`,
저장소 수준은 `total_count` 0). 그 상태에서 워크플로는 첫 단계에서 죽는다.

⚠️ 즉 **인프라를 아무리 고쳐도 프로덕션에 도달하지 못한다.** 그리고 `terraform apply`
만으로는 부팅 가능한 리비전이 나오지 않으므로(`modules/runtime/main.tf` 의 `lifecycle`
주석 참조), 이 워크플로가 도는 것이 프로덕션 진입의 유일한 경로다.

## 🔒 왜 손으로 적지 않는가

값을 콘솔에 손으로 넣으면 Terraform 선언과 GitHub 변수라는 **두 번째 목록**이 생기고,
목록이 둘이면 언젠가 갈라진다. 갈라졌을 때의 증상은 원인을 닮지 않는다 — 예를 들어
스케줄 하나가 어긋나면 배포는 성공하고 그 Job 만 다른 시각에 돌며, 그 차이는 며칠 뒤
데이터에서만 보인다.

## 이 스크립트가 하지 않는 것

🔴 **아무것도 바꾸지 않는다.** `gh variable set` 명령을 **찍기만** 한다. GitHub 설정을
바꾸는 것은 사람의 판단이 필요한 외부 변경이므로, 실행은 사람이 한다.

🔒 **비밀은 다루지 않는다.** 여기서 나오는 값은 전부 식별자·이름·cron 표현이다.
비밀은 GitHub 변수가 아니라 Secret Manager 로 가고, 이 스크립트는 그 **참조**만 만든다.

사용법:

    uv run python scripts/ops/emit_github_variables.py            # 화면에 찍는다
    uv run python scripts/ops/emit_github_variables.py --out x.sh # 파일로 받는다
"""

from __future__ import annotations

import argparse
import json
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
TF_DIR = ROOT / "infra" / "terraform" / "envs" / "prod"
REPOSITORY = "verydeeeeplearning/storemanager"
ENVIRONMENT = "production"

#: 🔴 파생할 수 없는 변수와 **그 이유**. 비워 두면 "덜 만들었다"와 "만들 수 없다"가
#: 구별되지 않는다. 이 표가 그 둘을 가른다.
UNDERIVABLE: dict[str, str] = {
    "NEXT_PUBLIC_SUPABASE_URL": (
        "Supabase 프로젝트 식별자다. 우리 Terraform 이 만들지 않으므로 사람이 넣는다."
    ),
    "NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY": ("위와 같다. 공개 키라 비밀은 아니지만 출처가 외부다."),
    "NEXT_PUBLIC_TOSS_CLIENT_KEY": (
        "토스페이먼츠 API 개별 연동 **클라이언트 키**(`live_ck_…`). 토스 상점 계약 뒤 "
        "개발자센터에서 발급된다(B1 결정 2026-09-04). 시크릿 키(`live_sk_…`)는 여기가 아니라 "
        "Secret Manager `payment-gateway-api-key` 에 넣는다."
    ),
    "NEXT_PUBLIC_OAUTH_PROVIDERS": (
        "로그인 화면에 그릴 OAuth provider 목록(예: `kakao`)이다. 콘솔에서 켠 provider 를 사람이 "
        "정하므로 Terraform 이 만들 수 없다. 🔴 Supabase 콘솔에서 provider 를 켜고 카카오 콜백 "
        "주소를 등록한 **뒤에** 등록한다. 먼저 등록하면 버튼은 보이는데 눌렀을 때 실패한다."
    ),
    "LANGFUSE_OTLP_ENDPOINT": (
        "self-host Langfuse 가 아직 배포되지 않았다. 배포 뒤 그 URL 을 넣는다."
    ),
    "LANGFUSE_OTLP_HOSTS": "위와 같다. 송신 허용 호스트 목록이다.",
    "LANGFUSE_PUBLIC_KEY": "위와 같다. Langfuse 프로젝트에서 발급된다.",
    "SANDBOX_CONTROL_CREDENTIAL_REF": (
        "🔴 2026-09-06 정정 — 이 자리는 오래 *'샌드박스 실행 백엔드가 아직 없다'* 고 "
        "적혀 있었다. PLAN_65 가 그 백엔드를 세웠으므로 그 사유는 더 이상 사실이 아니다. "
        "그래도 파생되지 않는데, 이유가 달라졌다: 이 값은 리소스 이름이 아니라 "
        "`STOREOS_SCOPED_CREDENTIALS_JSON` 안에서 공유 비밀을 가리키는 **참조 키**이고, "
        "그 키 이름과 비밀 값은 둘 다 사람이 정한다.\n"
        "      ⚠️ 그 비밀은 **두 곳에 같아야 한다** — 서버는 Secret Manager "
        "`sandbox-control-shared-secret` 을 읽고, 클라이언트는 이 참조가 가리키는 자리를 "
        "읽는다. 한쪽만 회전하면 모든 도구 실행이 401 로 죽는데, 증상은 "
        "*'에이전트가 도구를 안 쓴다'* 로 보인다."
    ),
    "SANDBOX_ALLOWED_NETWORK_HOSTS_JSON": (
        "검토를 거친 허용 목록이어야 한다. 목록을 넓히는 것은 격리를 넓히는 것이므로 "
        "Terraform 출력에서 파생시키지 않는다."
    ),
    "SANDBOX_ALLOWED_SECRET_REFS_JSON": (
        "위와 같다. 샌드박스가 읽어도 되는 시크릿 **참조** 목록이라 사람의 검토를 "
        "거쳐야 한다 — 목록을 넓히는 것은 격리를 넓히는 것이다."
    ),
    "SANDBOX_EXECUTION_PROFILES_JSON": (
        "서버가 인정하는 프로파일 지도이며 한도·이미지·자격증명 참조를 사람이 정한다. "
        "워크플로가 `jq` 로 **정확한 계약**인지 검사하므로 임의값을 넣으면 배포가 거부된다."
    ),
    "RUNTIME_LIVE_DEPENDENCY_PROBES_JSON": (
        "샌드박스 프로파일과 교차 검증되는 계약이다(`backend-deploy.yml:179-212`). "
        "프로파일이 정해지기 전에는 만들 수 없다."
    ),
    "RUNTIME_ARTIFACTS_JSON": "출시 아티팩트 원장. 사람이 검토해 확정하는 값이다.",
    "RUNTIME_BASELINE_ROUTES_JSON": "런타임 기준선 라우트 목록. 위와 같다.",
    "PLAN40_ENABLED_FEATURE_FLAGS": (
        "어떤 기능을 켤지는 제품 결정이다. 어휘 정본은 `feature_flags.py` 이고 여기서는 "
        "켤 것만 고른다. 미설정은 false 로 접혀 BFF 라우트가 503 이 된다."
    ),
    "OUTBOX_DISPATCH_ENDPOINT": (
        "worker 서비스 URL 에서 파생되는데, 그 서비스가 아직 Ready 가 아니라 URL 이 "
        "비어 있다. worker 가 뜬 뒤 다시 돌리면 이 표에서 내려간다."
    ),
    "STOREOS_API_URL": ("api 서비스 URL 이다. 위와 같은 이유로 아직 비어 있다."),
    "GCP_OKF_INGEST_TENANT_ID": (
        "전역 법령 코퍼스 인입의 **신원·감사를 귀속시킬 테넌트**다. 데이터 소유자가 아니라 "
        "*누구의 신원으로 provider 를 호출하는가* 이며, ModelGateway 는 신원 없는 호출을 "
        "받지 않는다. Terraform 이 만드는 값이 아니라 운영자가 고르는 값이라 파생되지 않는다. "
        "🔒 실 고객 테넌트를 넣으면 그 매장의 감사 기록에 플랫폼 적재 행이 섞이므로 이 "
        "용도로만 쓰는 테넌트를 지정한다(PLAN_32 A10)."
    ),
}


def terraform_outputs() -> dict[str, Any]:
    """`terraform output -json` 을 읽는다.

    🔒 실패를 조용히 넘기지 않는다. 출력이 비면 아래 파생이 전부 빈 값을 내고, 그것을
    그대로 넣으면 배포가 **더 나쁜 방식으로** 실패한다 — 변수가 있는데 값이 틀린 것은
    변수가 없는 것보다 진단이 어렵다.
    """
    # ⚠️ `encoding` 을 반드시 준다. `text=True` 만 쓰면 Python 이 **로케일 인코딩**으로
    #    읽는데, Windows 한국어 환경에서 그것은 cp949 다. 이 레포의 Terraform 은
    #    `description` 이 전부 한국어라 UTF-8 바이트가 섞여 있고, 그러면 읽기 스레드가
    #    `UnicodeDecodeError` 로 죽으면서 `stdout` 이 `None` 이 된다.
    #
    # 🔴 증상이 원인을 닮지 않는다. 화면에는 *"the JSON object must be str … not NoneType"*
    #    만 보여서 terraform 이 아무것도 내지 않은 것처럼 읽힌다.
    result = subprocess.run(
        ["terraform", f"-chdir={TF_DIR}", "output", "-json"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
    )
    if result.returncode != 0:
        raise SystemExit(
            f"terraform output 이 실패했다(exit {result.returncode}).\n{result.stderr}"
        )
    raw = json.loads(result.stdout)
    values = {key: entry["value"] for key, entry in raw.items()}
    if not values:
        raise SystemExit("terraform output 이 비었다. `terraform apply` 를 먼저 돌려라.")
    return values


def _required(out: dict[str, Any], name: str) -> str:
    """출력 하나를 꺼내되, 없으면 **무엇을 해야 하는지** 말하고 멈춘다.

    🔒 새 output 을 더한 직후에는 상태 파일에 그 이름이 없다. 그대로 `out[name]` 을 쓰면
    화면에 `KeyError: 'storage_bucket_name'` 만 남고, 그것은 Terraform 을 다시 돌리라는
    뜻으로 읽히지 않는다.
    """
    value = out.get(name)
    if not value:
        raise SystemExit(
            f"terraform output 에 `{name}` 이 없다.\n"
            f"`terraform -chdir=infra/terraform/envs/prod apply` 를 먼저 돌려 출력을 "
            f"갱신하라. 값을 손으로 적지 마라 — 이름 규칙이 두 곳에 생긴다."
        )
    return str(value)


def _secret_ref(project: str, secret_id: str) -> str:
    return f"projects/{project}/secrets/{secret_id}"


def derive(out: dict[str, Any]) -> dict[str, str]:
    """Terraform 출력에서 GitHub 변수 값을 만든다."""
    project = out["project_id"]
    accounts = out["service_account_emails"]
    services = out["runtime_service_names"]
    jobs = out["runtime_job_names"]
    schedules = out["runtime_job_schedules"]

    variables: dict[str, str] = {
        # ── 프로젝트·리전·저장소 ──────────────────────────────────────────
        "GCP_PROJECT_ID": project,
        "GCP_REGION": out["region"],
        "GCP_ARTIFACT_REPOSITORY": out["artifact_repository_id"],
        "GCP_WORKLOAD_IDENTITY_PROVIDER": out["workload_identity_provider"],
        # ── 서비스 계정 ───────────────────────────────────────────────────
        "GCP_DEPLOY_SERVICE_ACCOUNT": accounts["deploy"],
        "GCP_API_RUNTIME_SERVICE_ACCOUNT": accounts["api"],
        "GCP_WEB_RUNTIME_SERVICE_ACCOUNT": accounts["web"],
        "GCP_MIGRATION_SERVICE_ACCOUNT": accounts["migrate"],
        "GCP_SCHEDULER_SERVICE_ACCOUNT": accounts["tick"],
        # ── 서비스·Job 이름 ───────────────────────────────────────────────
        "GCP_API_SERVICE": services["api"],
        "GCP_WORKER_SERVICE": services["worker"],
        "GCP_WEB_SERVICE": services["web"],
        "GCP_MIGRATION_JOB": jobs["migrate"],
        "GCP_CHECKPOINTER_SETUP_JOB": jobs["checkpointer-setup"],
        "GCP_RUNTIME_BOOTSTRAP_JOB": jobs["runtime-bootstrap"],
        "GCP_GRANTS_INGEST_JOB": jobs["grants-ingest"],
        "GCP_DOSSIER_WORKER_JOB": jobs["dossier-worker"],
        "GCP_OBSERVATION_JOB": jobs["observation-projection"],
        "GCP_AUTOMATION_JOB": jobs["automation-scheduler"],
        "GCP_OKF_INGEST_JOB": jobs["okf-ingest"],
        "GCP_OKF_PURGE_JOB": jobs["okf-purge"],
        # ⚠️ tick 은 Job 이 아니라 **서비스를 치는 Scheduler** 다. 이름만 Job 계열이라
        #    Job 목록에서 찾으면 안 된다.
        "GCP_TICK_JOB": f"{services['api'].rsplit('-', 1)[0]}-tick",
        # ── 일정 ──────────────────────────────────────────────────────────
        "GCP_GRANTS_INGEST_SCHEDULE": schedules["grants-ingest"],
        "GCP_DOSSIER_WORKER_SCHEDULE": schedules["dossier-worker"],
        "GCP_OBSERVATION_SCHEDULE": schedules["observation-projection"],
        "GCP_AUTOMATION_SCHEDULE": schedules["automation-scheduler"],
        "GCP_OKF_INGEST_SCHEDULE": schedules["okf-ingest"],
        "GCP_OKF_PURGE_SCHEDULE": schedules["okf-purge"],
        # ── 네트워크·청중 ─────────────────────────────────────────────────
        "GCP_VPC_NETWORK": out["network_name"],
        "GCP_VPC_SUBNET": out["subnet_name"],
        "GCP_TICK_AUDIENCE": out["tick_audience"],
        # ── 런타임이 컨테이너 env 로 받는 값 ─────────────────────────────
        # 🔴 Terraform 이 만든 리소스의 이름인데 **env 로 직접 넘길 수 없다.** 컨테이너
        #    안쪽은 워크플로가 소유하고(`modules/runtime/main.tf` 의 `ignore_changes`),
        #    Terraform 쪽 `runtime_env` 는 적용되지 않는다. 실측 2026-09-04: 버킷은
        #    만들어졌는데 이름이 런타임에 닿지 않아 조립이 GCS 어댑터를 고르지 못했다.
        #    이 줄이 그 유일한 통로다.
        "GCS_STORAGE_BUCKET": _required(out, "storage_bucket_name"),
        # 🔴 **샌드박스 출력 버킷은 제품 버킷과 달라야 한다** (PLAN_65 Phase 4). 러너 Job
        #    안에서 도는 코드는 그 Job 의 서비스 계정 토큰을 얻을 수 있고, 그 계정에 제품
        #    버킷 쓰기가 있으면 샌드박스 하나가 남의 테넌트 산출물을 덮어쓸 수 있다.
        #    배포 워크플로가 두 값이 같으면 멈춘다.
        "SANDBOX_OUTPUT_BUCKET": _required(out, "sandbox_output_bucket_name"),
        # ── 샌드박스 제어 평면 ────────────────────────────────────────────
        "GCP_SANDBOX_CONTROL_SERVICE": services["sandbox-control"],
        "GCP_SANDBOX_RUNNER_JOB": jobs["sandbox-runner"],
        "GCP_SANDBOX_CONTROL_SERVICE_ACCOUNT": accounts["sandbox_control"],
        "GCP_SANDBOX_RUNNER_SERVICE_ACCOUNT": accounts["sandbox_runner"],
        # 🔒 제어 서비스가 마운트할 시크릿은 이 둘뿐이다. `GCP_RUNTIME_SECRET_MAP` 을
        #    여기에 쓰면 제어 서비스가 제품 시크릿 전부를 들고 뜨고, 프로세스를 나눈
        #    의미가 사라진다.
        "GCP_SANDBOX_CONTROL_SECRET_MAP": (
            "SANDBOX_CONTROL_SHARED_SECRET=sandbox-control-shared-secret:latest,"
            "SANDBOX_CONTROL_DATABASE_URL=sandbox-control-dsn:latest"
        ),
        # ── 시크릿 **참조** (값이 아니다) ─────────────────────────────────
        "GCP_MIGRATION_SECRET_REF": _secret_ref(project, "storeos-migration-dsn"),
        "GCP_APP_DSN_SECRET_REF": _secret_ref(project, "storeos-app-dsn"),
        "GCP_KP_INGEST_SECRET_REF": _secret_ref(project, "kp-database-url"),
        "GCP_LAB_REVIEW_KEYS_SECRET_REF": _secret_ref(project, "lab01-trusted-reviewer-keys"),
        "GCP_RUNTIME_SECRET_MAP": out["runtime_secret_map"],
    }

    # 🔒 URL 은 서비스가 Ready 가 된 뒤에만 값이 있다. 빈 값을 넣으면 배포가 성공한 채로
    #    outbox 가 아무 데도 보내지 못한다 — 조용한 실패다. 그래서 비면 넣지 않는다.
    uris = out.get("runtime_service_uris", {})
    if uris.get("worker"):
        variables["OUTBOX_DISPATCH_ENDPOINT"] = f"{uris['worker']}/internal/outbox/dispatch"
    if uris.get("api"):
        variables["STOREOS_API_URL"] = uris["api"]
    return variables


def render(variables: dict[str, str]) -> str:
    lines = [
        "#!/usr/bin/env bash",
        "# scripts/ops/emit_github_variables.py 가 만든 것이다. 손으로 고치지 마라.",
        "#",
        "# 🔒 이 명령은 GitHub 저장소 설정을 바꾼다. 실행 전에 값을 눈으로 확인하라.",
        "set -euo pipefail",
        "",
    ]
    for name in sorted(variables):
        value = variables[name]
        lines.append(
            f"gh variable set {name} --repo {REPOSITORY} --env {ENVIRONMENT} "
            f"--body {shlex.quote(value)}"
        )
    lines.append("")
    return "\n".join(lines)


def _use_utf8_output() -> None:
    """출력 스트림을 UTF-8 로 고정한다.

    🔴 **Windows 콘솔의 기본 인코딩은 cp949 다.** 이 스크립트의 안내문에는 한글과 이모지가
    섞여 있어 그대로 찍으면 `UnicodeEncodeError` 로 죽는다. 그것도 **변수를 전부 만든 뒤
    마지막 보고에서** 죽으므로, 화면만 보면 스크립트가 실패한 것처럼 읽힌다 — 실제로는
    할 일을 다 하고 출력에서 넘어진 것이다(2026-09-04 실측: `--help` 조차 죽었다).

    🔒 `errors="replace"` 를 준다. 인코딩을 못 바꾸는 환경에서도 보고가 사라지는 것보다
    글자 몇 개가 물음표로 바뀌는 편이 낫다.
    """
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:  # pragma: no branch - 파이프로 바뀐 스트림에는 없다
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except (ValueError, OSError):
                pass


def main() -> int:
    # ⚠️ `parse_args` 보다 먼저다. `--help` 는 그 안에서 찍힌다.
    _use_utf8_output()
    parser = argparse.ArgumentParser(
        description=(
            "Terraform 출력에서 GitHub 변수 설정 명령을 만든다. "
            "아무것도 바꾸지 않고 `gh variable set` 명령을 찍기만 한다. "
            "자세한 배경은 이 파일 머리말에 있다."
        )
    )
    parser.add_argument("--out", type=Path, help="명령을 적을 파일. 생략하면 화면에 찍는다.")
    args = parser.parse_args()

    variables = derive(terraform_outputs())
    script = render(variables)

    if args.out:
        args.out.write_text(script, encoding="utf-8")
        print(f"{len(variables)}개 변수를 {args.out} 에 적었다.", file=sys.stderr)
    else:
        print(script)

    print("", file=sys.stderr)
    print(f"🔴 파생할 수 없는 것 {len(UNDERIVABLE)}개:", file=sys.stderr)
    for name, reason in sorted(UNDERIVABLE.items()):
        if name in variables:
            continue
        print(f"  {name}\n      {reason}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
