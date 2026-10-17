"""매니저 매장 조회 도구와 기준 경로의 결과 동일성, 매장 범위 음성 시험 (P71-Q87, 실 Postgres).

같은 시드에서 기준 경로(`PostgresStoreQueryReader` + `AnswerStoreQueryUseCase`, 범위는 접수자 신원의
`resolve_scope`)와 매니저 조회 경로(`build_manager_store_query`)가 같은 `QueryAnswer`를 내야 한다.
범위는 서버가 멤버십으로 정하며, 모델 인자(`store_ids`)는 범위를 넓히지 못한다.

PLAN70 Phase 8 8.7 2단계에서 질문 패널의 규칙 분류기(`KeywordIntentClassifier`)를 지웠으므로 기준
경로의 분류기는 조회 종류를 그대로 돌려주는 고정 분류기다. 문장을 조회 종류로 분류하는 부분은
더 이상 비교 대상이 아니고, 계산·근거 표·거절 규칙과 리더·범위 결정이 같은지를 비교한다.
"""

from datetime import date
from types import SimpleNamespace
from uuid import uuid4

import pytest
from src.application.use_cases.answer_store_query import AnswerStoreQueryUseCase
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.entities.assistant import AnswerKind, RefusalReason
from src.domain.entities.manager_conversation import ConversationAccess
from src.domain.errors import PermissionDenied
from src.domain.interfaces.ports import ClassifiedIntent, QueryIntent
from src.infrastructure.assistant.manager_store_query import build_manager_store_query
from src.infrastructure.assistant.postgres_reader import PostgresStoreQueryReader
from src.infrastructure.persistence.conversation_access import PostgresManagerConversationAccess

from test.conftest import DB_TENANT_A, DB_TENANT_B
from test.integration.test_margin_peer_baseline_pg import _seed_store

pytestmark = [pytest.mark.integration, pytest.mark.security]

DAY = date(2026, 7, 14)
HIGH_1 = "60000000-0000-0000-0000-000000000001"
HIGH_2 = "60000000-0000-0000-0000-000000000002"
LOW = "60000000-0000-0000-0000-000000000003"
OTHER_TENANT_STORE = "61000000-0000-0000-0000-000000000001"
NAMES = {HIGH_1: "광안점", HIGH_2: "수성점", LOW: "칠곡점", OTHER_TENANT_STORE: "타사점"}
FRESHNESS = (
    '{"observed_at":"2026-07-14T03:00:00+00:00",'
    '"source_watermark":"w:1","stale_after":"2026-07-14T04:00:00+00:00"}'
)


def _case(admin, tenant, store, title, *, severity="attention", lifecycle="executing"):
    case_id = str(uuid4())
    admin.execute(
        "INSERT INTO manager_cases("
        " case_id,tenant_id,store_id,kind,feature_id,primary_capability_id,"
        " source_type,source_ref,source_fingerprint,goal_ref,title,severity,"
        " user_attention,next_user_action,owner_kind,owner_ref,confidence,"
        " confidence_basis,freshness,delivery_evidence_level,data_source_mode,"
        " effect_capability,approval_refs,lifecycle,version,opened_at,updated_at,resolved_at"
        ") VALUES (%s,%s,%s,'task','F06','mon03','grant_event',%s,%s,'goal:g',%s,%s,"
        " 'none',NULL,'agent','agent:manager',0.9,'basis',%s::jsonb,'LOCAL_INTEGRATED','LIVE',"
        " 'INTERNAL_WRITE','{}',%s,1,now() - interval '2 hours',now(),"
        " CASE WHEN %s='resolved' THEN now() ELSE NULL END)",
        (
            case_id,
            tenant,
            store,
            f"src:{case_id}",
            uuid4().hex + uuid4().hex,
            title,
            severity,
            FRESHNESS,
            lifecycle,
            lifecycle,
        ),
    )


def _member(admin, tenant, role, stores):
    actor = str(uuid4())
    admin.execute("INSERT INTO users(id,tenant_id,role) VALUES (%s,%s,%s)", (actor, tenant, role))
    for store in stores or (None,):
        admin.execute(
            "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
            "VALUES (%s,%s,%s,%s,%s,'active')",
            (str(uuid4()), tenant, actor, store, role),
        )
    return actor


@pytest.fixture
def world(pg_admin, app_conn_factory):
    pg_admin.execute(
        "INSERT INTO tenants(id,name) VALUES (%s,'A'),(%s,'B')", (DB_TENANT_A, DB_TENANT_B)
    )
    for tenant in (DB_TENANT_A, DB_TENANT_B):
        pg_admin.execute(
            "INSERT INTO billing_subscriptions(id,tenant_id,state) VALUES (%s,%s,'PAYMENT_ACTIVE')",
            (str(uuid4()), tenant),
        )
    _seed_store(pg_admin, store_id=HIGH_1, tenant_id=DB_TENANT_A, unit_cost=3000)
    _seed_store(pg_admin, store_id=HIGH_2, tenant_id=DB_TENANT_A, unit_cost=3000)
    _seed_store(pg_admin, store_id=LOW, tenant_id=DB_TENANT_A, unit_cost=3420)
    _seed_store(pg_admin, store_id=OTHER_TENANT_STORE, tenant_id=DB_TENANT_B, unit_cost=9000)
    for store, name in NAMES.items():
        pg_admin.execute(
            "UPDATE stores SET name=%s,region='대구' WHERE id=%s",
            (name, store),
        )
    # 칠곡점에 메뉴 하나를 더해 '메뉴별 원인'에 비교할 행이 둘이 되게 한다.
    pg_admin.execute(
        "INSERT INTO menu_costs(id,tenant_id,store_id,menu_id,name,unit_cost_krw,"
        "sell_price_krw,priced,basis_kind,source,source_ref,effective_from,created_at) "
        "VALUES (%s,%s,%s,'m2','latte',6000,8000,true,'recipe','user_input','ref',%s,now())",
        (str(uuid4()), DB_TENANT_A, LOW, DAY),
    )
    pg_admin.execute(
        "INSERT INTO sales(id,tenant_id,store_id,sold_at,menu_id,qty,amount,units_sold,source,"
        "business_date,ingested_at) VALUES (%s,%s,%s,'2026-07-14T09:30:00Z','m2',5,40000,5,"
        "'pos',%s,now())",
        (str(uuid4()), DB_TENANT_A, LOW, DAY),
    )
    _case(pg_admin, DB_TENANT_A, LOW, "칠곡 마진 점검", severity="urgent")
    _case(pg_admin, DB_TENANT_A, HIGH_1, "광안 비밀 사건", severity="critical")
    _case(pg_admin, DB_TENANT_A, None, "테넌트 공통 사건", severity="info")
    _case(pg_admin, DB_TENANT_A, LOW, "끝난 사건", lifecycle="resolved")
    _case(pg_admin, DB_TENANT_B, OTHER_TENANT_STORE, "타사 비밀 사건", severity="critical")
    people = {
        "owner": ("owner", (HIGH_1, HIGH_2, LOW), DB_TENANT_A),
        "hq_admin": ("hq_admin", (), DB_TENANT_A),
        "mgr_low": ("store_manager", (LOW,), DB_TENANT_A),
        "mgr_high": ("store_manager", (HIGH_1, HIGH_2), DB_TENANT_A),
        "staff": ("staff", (LOW,), DB_TENANT_A),
        "other_owner": ("owner", (OTHER_TENANT_STORE,), DB_TENANT_B),
    }
    actors = {
        key: (_member(pg_admin, tenant, role, stores), role, tenant)
        for key, (role, stores, tenant) in people.items()
    }
    return SimpleNamespace(app=app_conn_factory, admin=pg_admin, actors=actors)


def _resolver(world):
    return PostgresManagerConversationAccess(world.app)


def _access(world, who):
    actor, role, tenant = world.actors[who]
    return _resolver(world).resolve(
        SimpleNamespace(tenant_id=tenant, actor_id=actor, role=role, store_id=None)
    )


def _tool_path(world, who):
    return build_manager_store_query(world.app, _resolver(world), _access(world, who))


class _ReferenceClassifier:
    """기준 경로의 분류기. 질문 문장을 보지 않고 조회 종류와 대상 매장을 그대로 돌려준다."""

    def __init__(self, intent, store_ids):
        self._result = ClassifiedIntent(intent, tuple(store_ids))

    def classify(self, question, scope, stores):
        return self._result


def _reference_answer(world, who, intent, store_ids):
    actor, role, tenant = world.actors[who]
    reader = PostgresStoreQueryReader(world.app, ProductIdentity(tenant, actor, role))
    return AnswerStoreQueryUseCase(
        reader=reader, classifier=_ReferenceClassifier(intent, store_ids)
    ).execute(question="reference", scope=reader.resolve_scope(), business_date=DAY)


#: 사람별 질문 대상 매장 (그 사람이 읽을 수 있는 매장 하나).
TARGET = {"owner": LOW, "hq_admin": LOW, "mgr_low": LOW, "mgr_high": HIGH_1}


@pytest.mark.parametrize("who", ["owner", "hq_admin", "mgr_low", "mgr_high"])
def test_each_of_the_five_reads_equals_the_reference_use_case_answer(world, who):
    target = TARGET[who]
    use_case = _tool_path(world, who)
    cases = [
        ("store_list", (), QueryIntent.STORE_LIST),
        ("store_margin", (target,), QueryIntent.STORE_MARGIN),
        ("margin_ranking", (), QueryIntent.MARGIN_RANKING),
        ("margin_cause", (target,), QueryIntent.MARGIN_CAUSE),
        ("open_cases", (), QueryIntent.OPEN_CASES),
    ]
    for kind, store_ids, intent in cases:
        outcome = use_case.run(kind=kind, store_ids=store_ids, business_date=DAY)
        assert outcome.answer == _reference_answer(world, who, intent, store_ids), kind


def test_owner_answers_are_not_vacuous_computed_values_from_the_seed(world):
    use_case = _tool_path(world, "owner")
    margin = use_case.run(kind="store_margin", store_ids=(LOW,), business_date=DAY).answer
    assert margin.kind is AnswerKind.ANSWER and "칠곡점" in margin.text
    rows = margin.evidence.table.rows
    assert {row[0] for row in rows} == {"광안점", "수성점", "칠곡점"}
    cause = use_case.run(kind="margin_cause", store_ids=(LOW,), business_date=DAY).answer
    assert {row[0] for row in cause.evidence.table.rows} == {"coffee", "latte"}
    cases = use_case.run(kind="open_cases", store_ids=(), business_date=None).answer
    assert cases.kind is AnswerKind.ANSWER and "3건" in cases.text


def test_hq_admin_and_owner_read_every_store_of_their_tenant_only(world):
    for who in ("owner", "hq_admin"):
        stores = _tool_path(world, who).run(kind="store_list", store_ids=(), business_date=None)
        assert {s.store_id for s in stores.stores} == {HIGH_1, HIGH_2, LOW}


def test_a_store_manager_reads_only_the_store_of_the_membership(world):
    use_case = _tool_path(world, "mgr_low")
    stores = use_case.run(kind="store_list", store_ids=(), business_date=None)
    assert [s.store_id for s in stores.stores] == [LOW]
    ranking = use_case.run(kind="margin_ranking", store_ids=(), business_date=DAY).answer
    assert ranking.kind is AnswerKind.UNKNOWN
    cases = use_case.run(kind="open_cases", store_ids=(), business_date=None).answer
    assert "광안 비밀 사건" not in cases.text and "타사 비밀 사건" not in cases.text


@pytest.mark.parametrize("kind", ["store_margin", "margin_cause", "open_cases"])
def test_a_store_manager_cannot_read_another_store_even_when_the_model_names_it(world, kind):
    use_case = _tool_path(world, "mgr_low")
    answer = use_case.run(kind=kind, store_ids=(HIGH_1,), business_date=DAY).answer
    assert answer.kind is AnswerKind.REFUSAL
    assert answer.refusal_reason is RefusalReason.FOREIGN_STORE
    assert answer.evidence is None and "광안" not in answer.text


def test_naming_an_allowed_and_a_forbidden_store_together_does_not_widen_the_scope(world):
    answer = (
        _tool_path(world, "mgr_low")
        .run(kind="open_cases", store_ids=(LOW, HIGH_1), business_date=None)
        .answer
    )
    assert answer.kind is AnswerKind.REFUSAL


def test_another_tenant_store_is_refused_both_ways_with_the_same_words_as_a_missing_store(world):
    owner_a = _tool_path(world, "owner")
    missing = str(uuid4())
    refusals = [
        owner_a.run(kind="store_margin", store_ids=(store,), business_date=DAY).answer
        for store in (OTHER_TENANT_STORE, missing)
    ]
    assert all(r.refusal_reason is RefusalReason.FOREIGN_STORE for r in refusals)
    assert refusals[0].text == refusals[1].text
    owner_b = _tool_path(world, "other_owner")
    answer = owner_b.run(kind="store_margin", store_ids=(LOW,), business_date=DAY).answer
    assert answer.kind is AnswerKind.REFUSAL
    stores = owner_b.run(kind="store_list", store_ids=(), business_date=None)
    assert [s.store_id for s in stores.stores] == [OTHER_TENANT_STORE]
    cases = owner_b.run(kind="open_cases", store_ids=(), business_date=None).answer
    assert "칠곡" not in cases.text and "광안" not in cases.text and "공통" not in cases.text


def test_open_cases_never_include_another_tenant_or_resolved_cases(world):
    answer = _tool_path(world, "owner").run(kind="open_cases", store_ids=(), business_date=None)
    assert "타사 비밀 사건" not in answer.answer.text and "끝난 사건" not in answer.answer.text


def test_staff_cannot_obtain_the_tool_scope(world):
    actor, role, tenant = world.actors["staff"]
    with pytest.raises(PermissionDenied):
        _resolver(world).resolve(
            SimpleNamespace(tenant_id=tenant, actor_id=actor, role=role, store_id=None)
        )
    forged = ConversationAccess.__new__(ConversationAccess)
    object.__setattr__(forged, "tenant_id", tenant)
    object.__setattr__(forged, "actor_id", actor)
    object.__setattr__(forged, "authorized_store_ids", frozenset({LOW}))
    object.__setattr__(forged, "role", "staff")
    with pytest.raises(PermissionDenied):
        build_manager_store_query(world.app, _resolver(world), forged)


def test_a_revoked_membership_stops_reads_of_an_already_built_tool(world):
    use_case = _tool_path(world, "mgr_low")
    assert use_case.run(kind="store_list", store_ids=(), business_date=None).stores
    actor, _, _ = world.actors["mgr_low"]
    world.admin.execute("UPDATE tenant_memberships SET status='revoked' WHERE user_id=%s", (actor,))
    with pytest.raises(PermissionDenied):
        use_case.run(kind="store_list", store_ids=(), business_date=None)
    with pytest.raises(PermissionDenied):
        use_case.run(kind="store_margin", store_ids=(LOW,), business_date=DAY)


def test_a_store_added_after_the_run_started_does_not_widen_the_scope(world):
    use_case = _tool_path(world, "owner")
    late = str(uuid4())
    world.admin.execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'신규점')", (late, DB_TENANT_A)
    )
    stores = use_case.run(kind="store_list", store_ids=(), business_date=None)
    assert late not in {s.store_id for s in stores.stores}
    refused = use_case.run(kind="store_margin", store_ids=(late,), business_date=DAY).answer
    assert refused.kind is AnswerKind.REFUSAL


def test_a_store_membership_shrunk_mid_run_shrinks_the_scope(world):
    use_case = _tool_path(world, "mgr_high")
    actor, _, _ = world.actors["mgr_high"]
    world.admin.execute(
        "UPDATE tenant_memberships SET status='revoked' WHERE user_id=%s AND store_id=%s",
        (actor, HIGH_2),
    )
    stores = use_case.run(kind="store_list", store_ids=(), business_date=None)
    assert [s.store_id for s in stores.stores] == [HIGH_1]


def _counts(world, tables):
    return {
        table: world.admin.execute(f"SELECT count(*) AS n FROM {table}").fetchone()["n"]
        for table in tables
    }


def test_the_tool_path_writes_nothing(world):
    tables = ("manager_cases", "menu_costs", "sales", "stores", "margin_snapshots", "audit_log")
    before = _counts(world, tables)
    use_case = _tool_path(world, "owner")
    for kind, ids in (
        ("store_list", ()),
        ("store_margin", (LOW,)),
        ("margin_ranking", ()),
        ("margin_cause", (LOW,)),
        ("open_cases", ()),
    ):
        use_case.run(kind=kind, store_ids=ids, business_date=DAY)
    after = _counts(world, tables)
    assert before == after
