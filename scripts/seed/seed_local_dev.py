"""로컬 개발 DB 시드 — 마이파이소 화면에 실제로 뭔가 보이게 하는 최소 행 집합.

🔒 **admin(superuser) DSN 으로 넣는다.** 테넌트 소유 테이블은 `FORCE ROW LEVEL SECURITY`
   이고 정책이 `tenant_id = current_setting('app.tenant_id')` 라, app 롤로는 "아직 세션
   스코프가 없는" 최초 행을 만들 수 없다.

🔒 **`tenant_memberships` 가 빠지면 브리핑이 403 이다.** `authz.active_membership_store_ids`
   가 멤버십 0건이면 role 과 무관하게 거부한다 — `tenants`+`stores` 만 심고 "왜 빈 화면이
   아니라 오류지?" 로 헤매기 쉬운 지점이다.

⚠️ **pytest 용 공유 DB(`storeos`)에 쓰지 마라.** 그쪽은 다른 세션의 `pg_migrated` 가
   `DROP SCHEMA public CASCADE` 를 실행할 수 있는 DB 다. 이 스크립트는 dbname 이
   `LOCAL_DEV_DATABASES`(`storeos_dev` · `storeos_live` · `storeos_qa`)에 없으면 거부한다.

🔴 **이 줄은 한때 *"`storeos_dev` 로 끝나지 않으면 거부한다"* 였다** (실측 2026-08-30).
   코드는 이미 셋을 허용하는데 문서만 하나를 말해서, `storeos_qa` 의 기본 행을 만들
   방법이 **없어 보였다** — QA 스위트가 한 번도 돌지 않은 이유 중 하나다. 산문이 가드보다
   **좁아도** 결과는 같다: 사람이 못 하는 일이라고 믿는다.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import psycopg
from psycopg.types.json import Jsonb

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]

from scripts.dev.run_local_dev_api import (  # noqa: E402
    DEV_ACTOR_ID,
    DEV_STORE_ID,
    DEV_TENANT_ID,
    LOCAL_DEV_DATABASES,
    LOCAL_MODEL_NAME,
    local_runtime_artifacts,
)
from src.domain.services.capability_catalog import CAPABILITY_CATALOG  # noqa: E402
from src.infrastructure.composition import build_runtime_tool_registry  # noqa: E402
from src.infrastructure.runtime.executable_digest import (  # noqa: E402
    current_executable_digest,
)

ADMIN_DSN = "postgresql://postgres:postgres@127.0.0.1:5433/storeos_dev"


def _guard(dsn: str) -> None:
    if dsn.rsplit("/", 1)[-1] not in LOCAL_DEV_DATABASES:
        raise SystemExit(
            f"거부: {dsn!r} 은 로컬 dev DB 가 아니다(허용: {sorted(LOCAL_DEV_DATABASES)}) — "
            "pytest 공유 DB 를 덮어쓸 수 있다"
        )


def main() -> int:
    dsn = sys.argv[1] if len(sys.argv) > 1 else ADMIN_DSN
    _guard(dsn)

    with psycopg.connect(dsn, autocommit=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO tenants(id,name) VALUES (%s,%s) ON CONFLICT (id) DO NOTHING",
                (DEV_TENANT_ID, "로컬 개발"),
            )
            # 🔒 `map_search_attempted_at` 을 **반드시 찍는다.** 안 찍으면 이 매장은
            #    `mapSearchInProgress` 가 영원히 참이라 등록 보드가 5초마다
            #    `router.refresh()` 를 돌린다 — 그 새로고침이 **사용자가 타이핑하던
            #    상호·주소를 지운다.** 실측 2026-08-20: 라이브 E2E 가 60초 동안 등록
            #    버튼을 못 눌렀고, 원인이 정확히 이것이었다.
            #
            #    이 컬럼이 NULL 인 상태는 실제 흐름으로는 **영구히 도달하지 않는다** —
            #    `create_store` 뒤의 배경 작업이 "무슨 일이 있어도" 스탬프를 찍기
            #    때문이다(`run_map_suggestion` docstring). 즉 raw INSERT 로 심는
            #    이 시드만 만들 수 있는 가짜 상태였다.
            cur.execute(
                "INSERT INTO stores(id,tenant_id,name,address,onboarding_state,"
                "map_search_attempted_at) "
                "VALUES (%s,%s,%s,%s,'STORE_DRAFT',now()) ON CONFLICT (id) DO NOTHING",
                (DEV_STORE_ID, DEV_TENANT_ID, "성수점", "서울 성동구 성수동 1"),
            )
            # 🔒 `ON CONFLICT DO NOTHING` 으로는 멱등이 안 된다 — id 가 `gen_random_uuid()`
            #    라 매번 다른 키가 되고 (tenant,user,store) 유니크 제약도 없다. 실제로
            #    문서에 적은 명령을 두 번 쳐 보고서야 1행 → 2행이 되는 것을 봤다.
            cur.execute(
                "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
                "SELECT gen_random_uuid(),%s,%s,%s,'owner','active' "
                "WHERE NOT EXISTS ("
                "  SELECT 1 FROM tenant_memberships "
                "  WHERE tenant_id=%s AND user_id=%s AND store_id=%s"
                ")",
                (DEV_TENANT_ID, DEV_ACTOR_ID, DEV_STORE_ID) * 2,
            )

            # 동의 관리 화면(W-CONSENT)이 **두 분기를 다 보여주려면** 본인 기록과 남의
            # 기록이 함께 필요하다. 철회 버튼은 주체 본인에게만 붙으므로(백엔드 계약),
            # 한 종류만 있으면 나머지 분기를 로컬에서 볼 수 없다.
            # 🔒 여기서도 `ON CONFLICT DO NOTHING` 은 멱등이 아니다 — id 가 매번 다르다.
            for subject, purpose in (
                (DEV_ACTOR_ID, "work_notifications"),
                ("local-dev-staff", "attendance_tracking"),
                ("local-dev-staff", "location_verification"),
            ):
                cur.execute(
                    "INSERT INTO consent_records"
                    "(id,tenant_id,subject_id,purpose,channel,status,version,recorded_at) "
                    "SELECT gen_random_uuid(),%s,%s,%s,'web','granted','2026-08-17',now() "
                    "WHERE NOT EXISTS ("
                    "  SELECT 1 FROM consent_records "
                    "  WHERE tenant_id=%s AND subject_id=%s AND purpose=%s"
                    ")",
                    (DEV_TENANT_ID, subject, purpose) * 2,
                )

            # 🔴 **생산자는 manifest 만으로 돌지 않는다** (PLAN_54 C3 Phase 5).
            #    `run_local_dev_api.enable_local_run_producer()` 가 manifest 를 심어
            #    `build_product_workflow_gateway()` 는 서지만, 라우트(`model_versions`)와
            #    예산(`tenant_policies`) 이 DB 에 없으면 **첫 사용에서 죽는다.** 실측
            #    2026-08-22: `storeos_dev` 의 두 표는 각각 0행이었다 — 조립이 성공하고
            #    나서 실패하는 상태라, "왜 `graph_runs` 가 안 생기나" 를 manifest 쪽에서만
            #    찾으면 영영 못 찾는다.
            #
            # 🔒 아티팩트 목록은 **한 곳에서** 온다. 여기서 버전 문자열을 다시 적으면
            #    manifest 와 라우트가 갈라지고, 그때 resolver 는 `VersionUnavailable` 로
            #    떨어진다 — 원인이 "오타" 인데 증상은 "런타임 미가용" 이다.
            digest = current_executable_digest()
            # 🔴 **카탈로그의 도구 이름을 그대로 쓰면 안 된다** (실측 2026-08-22).
            #    `PostgresPolicyProvider._snapshot` 은 `allowed_tools` 의 이름을 **런타임
            #    레지스트리**로 해석하고, 모르는 이름 하나에 run 생성 전체를 거부한다
            #    (`tenant policy tool 'mcp_notify' is unknown`). MCP·샌드박스가 꺼진
            #    로컬에서는 그 셋이 레지스트리에 없다 — 즉 카탈로그와 레지스트리는
            #    **서로 다른 질문에 답하는 두 목록**이다(무엇을 쓸 수 있나 / 이 이미지에
            #    무엇이 실려 있나).
            registry = build_runtime_tool_registry()
            catalog_tools = {
                tool for item in CAPABILITY_CATALOG.values() for tool in item.tool_names
            }
            tools = sorted(tool for tool in catalog_tools if registry.resolve(tool, "") is not None)
            skipped = sorted(catalog_tools - set(tools))
            if skipped:
                # 조용히 줄이지 않는다 — 무엇이 빠졌는지 말해야 "왜 그 도구가 안 되나" 를
                # 나중에 물을 수 있다.
                print(f"  (로컬 미탑재 도구 제외: {', '.join(skipped)})")
            cur.execute(
                "INSERT INTO tenant_policies(tenant_id,monthly_model_budget_krw,"
                "max_runs_per_day,allowed_models,allowed_tools) VALUES (%s,100000,100,%s,%s) "
                "ON CONFLICT (tenant_id) DO NOTHING",
                (DEV_TENANT_ID, json.dumps([LOCAL_MODEL_NAME]), json.dumps(tools)),
            )
            for artifact in local_runtime_artifacts():
                bundle = {
                    key: value
                    for key, value in artifact.items()
                    if key not in ("artifact_ref", "capability", "model_name")
                }
                bundle["executable_digest"] = digest
                cur.execute(
                    "INSERT INTO model_versions(id,tenant_id,capability,version,status,"
                    "traffic_percent,version_bundle,model_name) "
                    "SELECT gen_random_uuid(),%s,%s,%s,'known_good',100,%s,%s "
                    "WHERE NOT EXISTS ("
                    "  SELECT 1 FROM model_versions "
                    "  WHERE tenant_id=%s AND capability=%s AND version=%s"
                    ")",
                    (
                        DEV_TENANT_ID,
                        artifact["capability"],
                        artifact["artifact_ref"],
                        Jsonb(bundle),
                        artifact["model_name"],
                        DEV_TENANT_ID,
                        artifact["capability"],
                        artifact["artifact_ref"],
                    ),
                )

            for table in (
                "tenants",
                "stores",
                "tenant_memberships",
                "consent_records",
                "tenant_policies",
                "model_versions",
            ):
                count = cur.execute(f"SELECT count(*) FROM {table}").fetchone()
                print(f"  {table:22} {count[0] if count else '?'}행")

    print(f"\n시드 완료 — tenant={DEV_TENANT_ID} actor={DEV_ACTOR_ID}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
