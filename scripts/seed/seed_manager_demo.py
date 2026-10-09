"""PLAN68 M1 로컬 텍스트 시연 시드: mgr01 라우트, 합성 서명 키, 마진 원천, 매니저 도구 정책.

## 전제

`seed_local_dev.py`가 만든 테넌트, 매장(`DEV_STORE_ID`), 점주 멤버십, 테넌트 정책이 있어야 한다.
또한 마진 원천은 F05 이용 조건(매장 `STORE_ACTIVE`, 결제 `PAYMENT_ACTIVE`)을 통과해야 읽힌다.
표준 `storeos_dev` 구성에서는 `seed_franchise_demo.py`가 같은 매장을 활성화하고 결제 행을
만든다. 이 시드는 매장 상태와 결제 상태를 바꾸지 않는다. 상태 열 하나만 바꾸면 제품 경로로는
만들 수 없는 상태(지도 미확정 활성 매장)가 생기기 때문이다. 조건이 맞지 않으면 사유와 함께
중단한다.

## 넣는 행 (모두 멱등)

| 표 | 내용 |
|---|---|
| `users` | 점주(`DEV_ACTOR_ID`) 행. 대화 표가 `(tenant_id, owner_actor_id)`로 참조한다 |
| `tenant_policies.allowed_tools` | F05 매니저 도구 2개를 추가한다(기존 목록 유지) |
| `model_versions` | `mgr01` 라우트 1행. `refresh_runtime_routes`로 실행 digest를 맞춘다 |
| `manager_decision_signing_keys` | dev 전용 합성 키 `SYNTHETIC_DECISION_KEY` |
| `menu_costs`, `sales` | 시연 영업일의 원가 1행, 매출 1행(영업일별 멱등 id) |

기본 영업일과 기존 id는 2026-07-14를 유지한다. 실제 오늘 입력 화면을 검증할 때만
`STOREOS_MANAGER_DEMO_BUSINESS_DATE=YYYY-MM-DD`로 지정한다. 날짜별 id를 쓰므로 이전 영업일의
원천을 덮지 않는다. E2E 하네스는 API·tick·시드 모두에 같은 한국 영업일을 전달한다.

다시 실행하면 행 수는 그대로이고, 매출 `ingested_at`과 원가 `created_at`만 현재 시각으로
갱신된다. 원천은 24시간이 지나면 오래된 원천으로 표시되므로 시연 하루 이내에 다시 실행한다.

## 주의

⚠️ 매니저 도구가 테넌트 정책에 들어가면, 매니저 환경 없이 실행한 dev API(`run_local_dev_api.py`)는
   다른 capability의 run을 만들 때 `tenant policy tool 'manager_margin_evidence' is unknown`으로
   실패한다. 도구 목록은 `MANAGER_INTENTS_ENABLED`가 켜진 프로세스에서만 매니저 도구를 포함한다.
   따라서 이 시드를 실행한 DB에서는 `run_manager_demo.py api`로 dev API를 실행한다.
🔒 pytest 공유 DB(`storeos`)를 포함해, `LOCAL_DEV_DATABASES`에 없는 DB 이름은 연결 전에 거부한다.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from uuid import NAMESPACE_URL, uuid5

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

# E402: 위 `sys.path` 삽입 뒤에 와야 한다. 이 스크립트는 레포 루트 밖에서도 실행된다.
import psycopg  # noqa: E402
from psycopg.types.json import Jsonb  # noqa: E402
from scripts.dev.manager_demo_gateway import (  # noqa: E402
    DEMO_BUSINESS_DATE,
    demo_business_date,
    refuse_in_production,
)
from scripts.dev.run_local_dev_api import (  # noqa: E402
    DEV_ACTOR_ID,
    DEV_STORE_ID,
    DEV_TENANT_ID,
    LOCAL_DEV_DATABASES,
    LOCAL_MODEL_NAME,
    local_runtime_artifacts,
    refresh_runtime_routes,
)
from scripts.dev.run_manager_demo import SYNTHETIC_DECISION_KEY  # noqa: E402
from src.domain.services.feature_gate import evaluate_store_feature_access  # noqa: E402
from src.domain.services.manager_workload_catalog import MANAGER_WORKLOAD_ROUTES  # noqa: E402
from src.infrastructure.runtime.executable_digest import (  # noqa: E402
    current_executable_digest,
)

ADMIN_DSN = "postgresql://postgres:postgres@127.0.0.1:5433/storeos_dev"

_MARGIN = MANAGER_WORKLOAD_ROUTES["F05"]
MANAGER_DEMO_TOOLS = tuple(
    tool for tool in (_MARGIN.context_tool, _MARGIN.compute_tool) if tool is not None
)
DEMO_SOURCE_DATE = demo_business_date()
_DATE_SUFFIX = "" if DEMO_SOURCE_DATE == DEMO_BUSINESS_DATE else f":{DEMO_SOURCE_DATE}"
MENU_COST_ID = str(uuid5(NAMESPACE_URL, f"store-os:manager-demo:menu-cost{_DATE_SUFFIX}"))
SALE_ID = str(uuid5(NAMESPACE_URL, f"store-os:manager-demo:sale{_DATE_SUFFIX}"))
DEMO_MENU_ID = "manager-demo-americano"


class ManagerDemoSeedRefused(RuntimeError):
    """시연 시드의 전제가 충족되지 않았다. 아무 행도 쓰지 않고 중단한다."""


def _require_local_dev_database(dsn: str) -> None:
    if dsn.rsplit("/", 1)[-1] not in LOCAL_DEV_DATABASES:
        raise SystemExit(
            f"거부: {dsn!r} 은 로컬 dev DB 가 아니다(허용: {sorted(LOCAL_DEV_DATABASES)})."
        )


def _one(cur: Any, sql: str, params: tuple[Any, ...]) -> Any:
    row = cur.execute(sql, params).fetchone()
    return None if row is None else row[0]


def _require_base_rows(cur: Any) -> None:
    store_state = _one(
        cur,
        "SELECT onboarding_state FROM stores WHERE tenant_id=%s AND id=%s",
        (DEV_TENANT_ID, DEV_STORE_ID),
    )
    owner = _one(
        cur,
        "SELECT count(*) FROM tenant_memberships WHERE tenant_id=%s AND user_id=%s "
        "AND role='owner' AND status='active'",
        (DEV_TENANT_ID, DEV_ACTOR_ID),
    )
    models = _one(
        cur, "SELECT allowed_models FROM tenant_policies WHERE tenant_id=%s", (DEV_TENANT_ID,)
    )
    if store_state is None or not owner or models is None:
        raise ManagerDemoSeedRefused(
            "기본 시드 행(매장, 점주 멤버십, 테넌트 정책)이 없다. "
            "seed_local_dev.py 를 먼저 실행한다."
        )
    if LOCAL_MODEL_NAME not in models:
        raise ManagerDemoSeedRefused(
            f"테넌트 정책의 허용 모델에 {LOCAL_MODEL_NAME!r} 가 없다. "
            "mgr01 라우트가 해석되지 않는다."
        )
    billing = _one(
        cur, "SELECT state FROM billing_subscriptions WHERE tenant_id=%s", (DEV_TENANT_ID,)
    )
    decision = evaluate_store_feature_access(
        feature="F05", store_onboarding_state=store_state, billing_state=billing or ""
    )
    if not decision.allowed:
        raise ManagerDemoSeedRefused(
            f"매장 {DEV_STORE_ID} 가 F05 이용 조건을 충족하지 않는다({decision.reason}). "
            "표준 storeos_dev 구성(seed_franchise_demo.py)이 이 매장을 활성화하고 결제 행을 만든다."
        )


def _seed_owner_user(cur: Any) -> None:
    cur.execute(
        "INSERT INTO users(id,tenant_id,role) VALUES (%s,%s,'owner') ON CONFLICT DO NOTHING",
        (DEV_ACTOR_ID, DEV_TENANT_ID),
    )
    tenant = _one(cur, "SELECT tenant_id::text FROM users WHERE id=%s", (DEV_ACTOR_ID,))
    if tenant != DEV_TENANT_ID:
        raise ManagerDemoSeedRefused(f"점주 {DEV_ACTOR_ID} 가 다른 테넌트({tenant})에 속해 있다.")


def _seed_tool_policy(cur: Any) -> None:
    tools = (
        _one(cur, "SELECT allowed_tools FROM tenant_policies WHERE tenant_id=%s", (DEV_TENANT_ID,))
        or []
    )
    merged = sorted(set(tools) | set(MANAGER_DEMO_TOOLS))
    if merged != sorted(tools):
        cur.execute(
            "UPDATE tenant_policies SET allowed_tools=%s WHERE tenant_id=%s",
            (Jsonb(merged), DEV_TENANT_ID),
        )


def _seed_manager_route(cur: Any) -> None:
    [artifact] = [
        item
        for item in local_runtime_artifacts(include_manager=True)
        if item["capability"] == "mgr01"
    ]
    bundle = {
        key: value
        for key, value in artifact.items()
        if key not in ("artifact_ref", "capability", "model_name")
    }
    bundle["executable_digest"] = current_executable_digest()
    route_key = (DEV_TENANT_ID, artifact["capability"], artifact["artifact_ref"])
    cur.execute(
        "INSERT INTO model_versions(id,tenant_id,capability,version,status,"
        "traffic_percent,version_bundle,model_name) "
        "SELECT gen_random_uuid(),%s,%s,%s,'known_good',100,%s,%s "
        "WHERE NOT EXISTS (SELECT 1 FROM model_versions "
        "  WHERE tenant_id=%s AND capability=%s AND version=%s)",
        (*route_key, Jsonb(bundle), artifact["model_name"], *route_key),
    )
    # 코드가 바뀌면 digest 가 달라진다. 다시 실행할 때 이 테넌트의 라우트를 현재 트리에 맞춘다.
    refresh_runtime_routes(cur)


def _seed_signing_key(cur: Any) -> None:
    cur.execute(
        "INSERT INTO manager_decision_signing_keys(tenant_id,key_material) VALUES (%s,%s) "
        "ON CONFLICT (tenant_id) DO NOTHING",
        (DEV_TENANT_ID, SYNTHETIC_DECISION_KEY),
    )
    stored = _one(
        cur,
        "SELECT key_material FROM manager_decision_signing_keys WHERE tenant_id=%s",
        (DEV_TENANT_ID,),
    )
    if bytes(stored) != SYNTHETIC_DECISION_KEY:
        raise ManagerDemoSeedRefused(
            "이 테넌트에 다른 결정 서명 키가 이미 있다. 시연 환경의 검증 키와 맞지 않는다."
        )


def _seed_margin_source(cur: Any) -> None:
    cur.execute(
        "INSERT INTO menu_costs(id,tenant_id,store_id,menu_id,name,unit_cost_krw,"
        "sell_price_krw,priced,basis_kind,source,source_ref,effective_from,created_at) "
        "VALUES (%s,%s,%s,%s,'시연 아메리카노',3000,10000,true,'recipe','user_input',"
        "'manager-demo:recipe',%s,now()) "
        "ON CONFLICT (id) DO UPDATE SET created_at=now()",
        (MENU_COST_ID, DEV_TENANT_ID, DEV_STORE_ID, DEMO_MENU_ID, DEMO_SOURCE_DATE),
    )
    cur.execute(
        "INSERT INTO sales(id,tenant_id,store_id,sold_at,menu_id,qty,amount,units_sold,"
        "source,business_date,ingested_at) "
        "VALUES (%s,%s,%s,%s,%s,10,100000,10,'pos',%s,now()) "
        "ON CONFLICT (id) DO UPDATE SET ingested_at=now()",
        (
            SALE_ID,
            DEV_TENANT_ID,
            DEV_STORE_ID,
            f"{DEMO_SOURCE_DATE}T09:00:00Z",
            DEMO_MENU_ID,
            DEMO_SOURCE_DATE,
        ),
    )


def seed_manager_demo(dsn: str) -> dict[str, int]:
    """시연 행을 한 트랜잭션으로 넣는다. 전제가 맞지 않으면 아무 행도 남기지 않는다.

    DB 이름 가드는 `main`이 맡는다. 이 함수는 시험이 격리 DB에서 부를 수 있게 가드를 두지 않는다.
    """
    with psycopg.connect(dsn) as conn, conn.transaction(), conn.cursor() as cur:
        _require_base_rows(cur)
        _seed_owner_user(cur)
        _seed_tool_policy(cur)
        _seed_manager_route(cur)
        _seed_signing_key(cur)
        _seed_margin_source(cur)
        return {
            "model_versions(mgr01)": _one(
                cur,
                "SELECT count(*) FROM model_versions WHERE tenant_id=%s AND capability='mgr01'",
                (DEV_TENANT_ID,),
            ),
            "manager_decision_signing_keys": _one(
                cur,
                "SELECT count(*) FROM manager_decision_signing_keys WHERE tenant_id=%s",
                (DEV_TENANT_ID,),
            ),
            "users(owner)": _one(cur, "SELECT count(*) FROM users WHERE id=%s", (DEV_ACTOR_ID,)),
            "menu_costs(demo)": _one(
                cur, "SELECT count(*) FROM menu_costs WHERE id=%s", (MENU_COST_ID,)
            ),
            "sales(demo)": _one(cur, "SELECT count(*) FROM sales WHERE id=%s", (SALE_ID,)),
            "allowed_tools": _one(
                cur,
                "SELECT jsonb_array_length(allowed_tools) FROM tenant_policies WHERE tenant_id=%s",
                (DEV_TENANT_ID,),
            ),
        }


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    dsn = args[0] if args else ADMIN_DSN
    refuse_in_production()
    if urlsplit(dsn).path == "/storeos_dev_plan70_e2e":
        from scripts.dev.manager_plan70_demo import seed_plan70_demo

        result = seed_plan70_demo(dsn)
        print(f"PLAN70 독립 합성 시드 완료: {result['store_ids']}")
        return 0
    _require_local_dev_database(dsn)
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    try:
        counts = seed_manager_demo(dsn)
    except ManagerDemoSeedRefused as exc:
        print(f"거부: {exc}", file=sys.stderr)
        return 1
    for name, count in counts.items():
        print(f"  {name:32} {count}")
    print(
        f"\n매니저 시연 시드 완료. 영업일 {DEMO_SOURCE_DATE}, 매장 {DEV_STORE_ID}.\n"
        "⚠️ 이 DB 의 dev API 는 run_manager_demo.py api 로 실행한다. 매니저 도구가 정책에 들어가 "
        "매니저 환경 없이 실행하면 다른 run 생성이 실패한다."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
