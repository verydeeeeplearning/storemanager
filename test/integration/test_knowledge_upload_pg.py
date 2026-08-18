"""OKF 문서 업로드 표면 — 실 PostgreSQL (`PLAN_32` §3 step1 · Phase 2 · 감사 §11 item 11).

## 🔴 이 파일의 정본 단언

**업로드한 문서가 실제로 인입 큐에 서고, 그 큐가 테넌트 밖으로 새지 않는다.**

계획서(§10①)는 *"업로드 API + 워커 배포"* 를 한 항목으로 적지만 성질이 다른 셋이었고
(`test/unit/okf/test_ingest_run_context.py` 참조), 이 파일이 그중 **첫째와 둘째의 절반**
— 라우트 노출과 enqueue — 을 소비자 쪽에서 고정한다.

🔒 **RLS 가 있으니 안전하다고 적지 않는다.** `okf_ingest_jobs` 의 정책은 `app.tenant_id`
GUC 를 보는데, 그 GUC 를 심는 것은 애플리케이션이다. 그래서 *"남의 테넌트 잡을 못 읽는다"*
를 실제로 왕복시켜 확인한다.
"""

from __future__ import annotations

import base64
import hashlib
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.api.knowledge import PostgresKnowledgeUploadService
from src.infrastructure.api.main import create_app
from src.infrastructure.okf.ingest_queue import PostgresKnowledgeIngestion

pytestmark = pytest.mark.integration

_PDF = b"%PDF-1.7\n1 0 obj\n<< /Type /Catalog >>\nendobj\n"


class _MemoryStorage:
    """StoragePort 대역 — 실 오브젝트 스토리지는 composition root 가 주입한다."""

    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}

    def put(self, key: str, data: bytes, *, content_type: str) -> str:
        self.objects[key] = data
        return key

    def signed_url(self, key: str, *, ttl_s: int = 3600) -> str:
        return f"https://storage.invalid/{key}"

    def exists(self, key: str) -> bool:
        return key in self.objects


@pytest.fixture
def tenant(pg_admin) -> str:
    tenant_id = str(uuid4())
    pg_admin.execute("INSERT INTO tenants(id,name) VALUES (%s,'업로드 테스트')", (tenant_id,))
    return tenant_id


@pytest.fixture
def other_tenant(pg_admin) -> str:
    tenant_id = str(uuid4())
    pg_admin.execute("INSERT INTO tenants(id,name) VALUES (%s,'남의 테넌트')", (tenant_id,))
    return tenant_id


@pytest.fixture
def store(pg_admin, tenant: str) -> str:
    store_id = str(uuid4())
    pg_admin.execute(
        "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'1호점')", (store_id, tenant)
    )
    return store_id


@pytest.fixture
def storage() -> _MemoryStorage:
    return _MemoryStorage()


def _member(pg_admin, tenant: str, actor: str, role: str, store_id: str | None) -> None:
    pg_admin.execute(
        "INSERT INTO tenant_memberships(id,tenant_id,user_id,store_id,role,status) "
        "VALUES (%s,%s,%s,%s,%s,'active')",
        (str(uuid4()), tenant, actor, store_id, role),
    )


def _client(app_conn_factory, storage: _MemoryStorage, identity: ProductIdentity) -> TestClient:
    return TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            product_identity_resolver=lambda token: identity,
            knowledge_upload_service=PostgresKnowledgeUploadService(
                app_conn_factory,
                storage=storage,
                ingestion=PostgresKnowledgeIngestion(app_conn_factory),
            ),
        )
    )


def _auth() -> dict[str, str]:
    return {"Authorization": "Bearer any"}


def _body(store_id: str | None = None, data: bytes = _PDF, **kw) -> dict[str, object]:
    payload: dict[str, object] = {
        "filename": "운영매뉴얼.pdf",
        "contentType": "application/pdf",
        "contentBase64": base64.b64encode(data).decode("ascii"),
    }
    if store_id is not None:
        payload["storeId"] = store_id
    payload.update(kw)
    return payload


class TestTheUploadReachesTheQueue:
    def test_an_owner_upload_lands_in_storage_and_the_queue(
        self, app_conn_factory, pg_admin, storage, tenant, store
    ) -> None:
        actor = str(uuid4())
        _member(pg_admin, tenant, actor, "owner", None)  # 점주 = 테넌트 전역 행
        client = _client(app_conn_factory, storage, ProductIdentity(tenant, actor, "owner"))

        response = client.post("/v1/knowledge/documents", headers=_auth(), json=_body(store))
        assert response.status_code == 201, response.text
        item = response.json()

        # 🔒 저장 키는 **테넌트로 시작**한다 — 크로스테넌트 write 를 구조적으로 막는 자리.
        assert item["storageKey"].startswith(f"{tenant}/")
        assert item["contentHash"] == hashlib.sha256(_PDF).hexdigest()
        assert storage.objects[item["storageKey"]] == _PDF
        assert item["ingestStatus"] == "pending"

        status = client.get(f"/v1/knowledge/documents/{item['trackId']}", headers=_auth())
        assert status.status_code == 200, status.text
        assert status.json()["ingestStatus"] == "pending"

    def test_the_same_document_twice_is_one_job(
        self, app_conn_factory, pg_admin, storage, tenant, store
    ) -> None:
        """`content_hash` 중복차단(§3 step1) — 같은 내용을 다시 올려도 잡이 늘지 않는다."""
        actor = str(uuid4())
        _member(pg_admin, tenant, actor, "owner", None)
        client = _client(app_conn_factory, storage, ProductIdentity(tenant, actor, "owner"))

        first = client.post("/v1/knowledge/documents", headers=_auth(), json=_body(store))
        second = client.post("/v1/knowledge/documents", headers=_auth(), json=_body(store))
        assert first.status_code == second.status_code == 201
        assert first.json()["trackId"] == second.json()["trackId"]

    def test_a_tenant_wide_document_needs_no_store(
        self, app_conn_factory, pg_admin, storage, tenant
    ) -> None:
        actor = str(uuid4())
        _member(pg_admin, tenant, actor, "owner", None)
        client = _client(app_conn_factory, storage, ProductIdentity(tenant, actor, "owner"))

        response = client.post("/v1/knowledge/documents", headers=_auth(), json=_body(None))
        assert response.status_code == 201, response.text
        assert response.json()["storageKey"].startswith(f"{tenant}/")


class TestWhoMayUpload:
    def test_staff_cannot_upload(self, app_conn_factory, pg_admin, storage, tenant, store) -> None:
        """🔒 계획서가 못박은 경계 — *업로드 = store_mgr+, staff 거부*(§4 · v2.1).

        직원이 매뉴얼을 올릴 수 있으면 그 내용이 곧 에이전트의 근거가 된다. 권한 계층에서
        가장 넓은 역할에게 지식 주입 경로를 열어 주는 것과 같다.
        """
        actor = str(uuid4())
        _member(pg_admin, tenant, actor, "staff", store)
        client = _client(app_conn_factory, storage, ProductIdentity(tenant, actor, "staff", store))

        response = client.post("/v1/knowledge/documents", headers=_auth(), json=_body(store))
        assert response.status_code == 403, response.text
        assert storage.objects == {}, "거부됐는데 객체가 저장됐다 — 검사가 저장 뒤에 있다"

    def test_a_store_manager_may_upload_into_their_own_store(
        self, app_conn_factory, pg_admin, storage, tenant, store
    ) -> None:
        actor = str(uuid4())
        _member(pg_admin, tenant, actor, "store_manager", store)
        client = _client(
            app_conn_factory, storage, ProductIdentity(tenant, actor, "store_manager", store)
        )

        response = client.post("/v1/knowledge/documents", headers=_auth(), json=_body(store))
        assert response.status_code == 201, response.text

    def test_a_store_manager_cannot_upload_into_another_store(
        self, app_conn_factory, pg_admin, storage, tenant, store
    ) -> None:
        """다매장 테넌트에서 store_mgr 는 **자기 매장 한정**(§3 step1 · Q3)."""
        other_store = str(uuid4())
        pg_admin.execute(
            "INSERT INTO stores(id,tenant_id,name) VALUES (%s,%s,'2호점')", (other_store, tenant)
        )
        actor = str(uuid4())
        _member(pg_admin, tenant, actor, "store_manager", store)
        client = _client(
            app_conn_factory, storage, ProductIdentity(tenant, actor, "store_manager", store)
        )

        response = client.post("/v1/knowledge/documents", headers=_auth(), json=_body(other_store))
        assert response.status_code == 403, response.text
        assert storage.objects == {}


class TestTheQueueDoesNotLeak:
    def test_another_tenant_cannot_read_the_job(
        self, app_conn_factory, pg_admin, storage, tenant, other_tenant, store
    ) -> None:
        """🔒 RLS 가 **실제로** 막는지 왕복으로 본다 — GUC 를 심는 것은 앱이다."""
        owner = str(uuid4())
        _member(pg_admin, tenant, owner, "owner", None)
        track_id = (
            _client(app_conn_factory, storage, ProductIdentity(tenant, owner, "owner"))
            .post("/v1/knowledge/documents", headers=_auth(), json=_body(store))
            .json()["trackId"]
        )

        intruder = str(uuid4())
        _member(pg_admin, other_tenant, intruder, "owner", None)
        response = _client(
            app_conn_factory, storage, ProductIdentity(other_tenant, intruder, "owner")
        ).get(f"/v1/knowledge/documents/{track_id}", headers=_auth())

        # 존재 여부를 구분해 주지 않는다 — 남의 잡도 "없다" 로 떨어진다.
        assert response.status_code == 404, response.text


class TestWhatIsAccepted:
    def test_a_disguised_executable_is_rejected(
        self, app_conn_factory, pg_admin, storage, tenant, store
    ) -> None:
        actor = str(uuid4())
        _member(pg_admin, tenant, actor, "owner", None)
        client = _client(app_conn_factory, storage, ProductIdentity(tenant, actor, "owner"))

        response = client.post(
            "/v1/knowledge/documents",
            headers=_auth(),
            json=_body(store, data=b"\x7fELF\x02\x01\x01" + b"\x00" * 32),
        )
        assert response.status_code == 422, response.text
        assert storage.objects == {}

    def test_a_malformed_base64_body_is_a_client_error_not_a_crash(
        self, app_conn_factory, pg_admin, storage, tenant, store
    ) -> None:
        actor = str(uuid4())
        _member(pg_admin, tenant, actor, "owner", None)
        client = _client(app_conn_factory, storage, ProductIdentity(tenant, actor, "owner"))

        response = client.post(
            "/v1/knowledge/documents",
            headers=_auth(),
            json=_body(store) | {"contentBase64": "이건 base64 가 아니다"},
        )
        assert response.status_code == 422, response.text
