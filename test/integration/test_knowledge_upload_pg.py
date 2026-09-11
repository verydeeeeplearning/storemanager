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


def _client(
    app_conn_factory,
    storage: _MemoryStorage,
    identity: ProductIdentity,
    *,
    max_uploads_per_hour: int | None = None,
) -> TestClient:
    limits = {} if max_uploads_per_hour is None else {"max_uploads_per_hour": max_uploads_per_hour}
    return TestClient(
        create_app(
            readiness_probe=lambda: [],
            tick_runner=lambda: {},
            product_identity_resolver=lambda token: identity,
            knowledge_upload_service=PostgresKnowledgeUploadService(
                app_conn_factory,
                storage=storage,
                ingestion=PostgresKnowledgeIngestion(app_conn_factory),
                **limits,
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

        status = client.get(f"/v1/knowledge/ingest-jobs/{item['trackId']}", headers=_auth())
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

    def test_a_store_manager_cannot_upload_tenant_wide(
        self, app_conn_factory, pg_admin, storage, tenant, store
    ) -> None:
        """🔴 **매장 지정을 *생략*하면 검사가 아예 안 돌았다** (2026-08-18).

        위 테스트는 store_mgr 가 **다른 매장**을 지정한 경우를 막았다. 그런데 `storeId` 를
        **빼면** `_require_store` 에 도달조차 하지 않아 테넌트 전역 문서가 만들어졌다 —
        그 문서는 그 테넌트 **모든 매장**의 에이전트 근거가 된다. 계획서(§3 step1)가
        *"store_mgr 는 자기 매장 한정"* 이라고 못박은 바로 그 경계를 넘는다.

        🔒 검사를 **통과한** 것이 아니라 **도달하지 않은** 것이라, 인가 테스트가 전부
        초록인 채로 권한이 샜다. 없는 값은 검사를 부르지 않는다.
        """
        actor = str(uuid4())
        _member(pg_admin, tenant, actor, "store_manager", store)
        client = _client(
            app_conn_factory, storage, ProductIdentity(tenant, actor, "store_manager", store)
        )

        response = client.post("/v1/knowledge/documents", headers=_auth(), json=_body(None))

        assert response.status_code == 403, response.text
        assert storage.objects == {}, "거부됐는데 객체가 저장됐다"

    def test_an_hq_admin_may_still_upload_tenant_wide(
        self, app_conn_factory, pg_admin, storage, tenant
    ) -> None:
        """🔒 양성 대조 — 위 금지가 전역 업로드 자체를 막아 버리면 안 된다.

        본사 매뉴얼·취업규칙처럼 전 매장 공통 문서가 정상 경로다.
        """
        actor = str(uuid4())
        _member(pg_admin, tenant, actor, "hq_admin", None)
        client = _client(app_conn_factory, storage, ProductIdentity(tenant, actor, "hq_admin"))

        response = client.post("/v1/knowledge/documents", headers=_auth(), json=_body(None))

        assert response.status_code == 201, response.text


class TestTheUploadRateLimit:
    """흐름 상한 — 계획서 §3 step1 의 *per-tenant rate limit* (2026-08-18)."""

    def _owner(self, pg_admin, tenant) -> str:
        actor = str(uuid4())
        _member(pg_admin, tenant, actor, "owner", None)
        return actor

    def test_the_next_upload_past_the_limit_is_refused(
        self, app_conn_factory, pg_admin, storage, tenant, store
    ) -> None:
        actor = self._owner(pg_admin, tenant)
        client = _client(
            app_conn_factory,
            storage,
            ProductIdentity(tenant, actor, "owner"),
            max_uploads_per_hour=1,
        )

        first = client.post("/v1/knowledge/documents", headers=_auth(), json=_body(store))
        assert first.status_code == 201, first.text

        second = client.post(
            "/v1/knowledge/documents", headers=_auth(), json=_body(store, data=_PDF + b" 2")
        )
        # 🔒 **429 이지 422 가 아니다** — 시간이 지나면 풀리는 유일한 거부다.
        #    422 로 접으면 화면이 "잠시 후 다시" 를 언제 말할지 알 수 없다.
        assert second.status_code == 429, second.text
        assert second.json()["detail"] == "knowledge_upload_rate_limited"

    def test_the_counter_survives_purge_so_churn_is_still_counted(
        self, app_conn_factory, pg_admin, storage, tenant, store
    ) -> None:
        """🔴 **이것이 잡 테이블로 세지 않는 이유다.**

        파기는 `okf_ingest_jobs` 행을 **지운다**(`finish_purge`). 거기서 세면 *올렸다
        지웠다* 를 반복하는 남용이 카운터에서 사라진다 — 막으려던 것이 안 세진다.
        보유량 상한도 통과한다(재고가 0이니까). 흐름만 그것을 본다.
        """
        from src.infrastructure.okf.ingest_processor import (
            admit_purge_job,
            claim_pending_purge_job,
            finish_purge,
        )

        actor = self._owner(pg_admin, tenant)
        client = _client(
            app_conn_factory,
            storage,
            ProductIdentity(tenant, actor, "owner"),
            max_uploads_per_hour=1,
        )
        item = client.post("/v1/knowledge/documents", headers=_auth(), json=_body(store)).json()

        client.delete(f"/v1/knowledge/documents/{item['docId']}", headers=_auth())
        claimed = claim_pending_purge_job(pg_admin, "upload-rate-test-worker")
        assert claimed is not None and str(claimed["track_id"]) == item["trackId"]
        admission = admit_purge_job(pg_admin, claimed, worker_id="upload-rate-test-worker")
        finish_purge(pg_admin, item["trackId"], admission_id=admission)

        remaining = pg_admin.execute(
            "SELECT count(*) AS n FROM okf_ingest_jobs WHERE tenant_id = %s", (tenant,)
        ).fetchone()
        assert remaining["n"] == 0, "파기가 행을 안 지웠다 — 이 테스트의 전제가 깨졌다"

        events = pg_admin.execute(
            "SELECT count(*) AS n FROM okf_upload_events WHERE tenant_id = %s", (tenant,)
        ).fetchone()
        assert events["n"] == 1, "흐름 카운터가 파기와 함께 사라졌다 — churn 을 못 센다"

        again = client.post(
            "/v1/knowledge/documents", headers=_auth(), json=_body(store, data=_PDF + b" 3")
        )
        assert again.status_code == 429, "재고가 0이라 통과했다 — 흐름 상한이 안 걸렸다"

    def test_the_counter_keeps_no_document_identity(
        self, app_conn_factory, pg_admin, storage, tenant, store
    ) -> None:
        """🔒 파기된 문서의 흔적이 카운터에 남으면 파기의 의미가 깎인다."""
        columns = {
            r["column_name"]
            for r in pg_admin.execute(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_name = 'okf_upload_events'"
            ).fetchall()
        }
        assert columns, "테이블이 없다 — 아래 단언이 공허하다"
        assert not (columns & {"doc_id", "content_hash", "storage_key", "filename"}), (
            f"흐름 카운터가 문서 신원을 담는다: {sorted(columns)}"
        )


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
        ).get(f"/v1/knowledge/ingest-jobs/{track_id}", headers=_auth())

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


class TestWhoMayPurge:
    """🔴 **파기 워커에 생산자가 없었다** (2026-08-18).

    `ingest_worker.drain_purge_jobs` 를 만들고 나서 보니 `delete()` 를 부르는 production
    코드가 **0건**이었다 — 즉 사용자가 파기를 *요청할 방법*이 없었다. 소비자를 먼저 만든
    탓에 반쪽만 산 상태였다([[readers-without-a-writer]] 의 반대 방향).
    """

    def _upload(self, app_conn_factory, pg_admin, storage, tenant, store) -> tuple[str, str]:
        actor = str(uuid4())
        _member(pg_admin, tenant, actor, "owner", None)
        client = _client(app_conn_factory, storage, ProductIdentity(tenant, actor, "owner"))
        item = client.post("/v1/knowledge/documents", headers=_auth(), json=_body(store)).json()
        return item["docId"], item["trackId"]

    def test_an_owner_can_request_purge_and_the_worker_sees_it(
        self, app_conn_factory, pg_admin, storage, tenant, store
    ) -> None:
        doc_id, track_id = self._upload(app_conn_factory, pg_admin, storage, tenant, store)
        actor = str(uuid4())
        _member(pg_admin, tenant, actor, "owner", None)
        client = _client(app_conn_factory, storage, ProductIdentity(tenant, actor, "owner"))

        response = client.delete(f"/v1/knowledge/documents/{doc_id}", headers=_auth())
        assert response.status_code == 202, response.text

        # 🔒 워커가 집을 수 있는 **상태**가 됐는지 본다. 202 만 보면 아무것도 증명 못 한다.
        row = pg_admin.execute(
            "SELECT status FROM okf_ingest_jobs WHERE track_id = %s", (track_id,)
        ).fetchone()
        assert row["status"] == "purge_pending"

    def test_purging_is_idempotent_and_does_not_disclose_existence(
        self, app_conn_factory, pg_admin, storage, tenant, store
    ) -> None:
        """없는 문서도 202 다 — 404 를 주면 이 API 가 문서 존재 조회 도구가 된다."""
        self._upload(app_conn_factory, pg_admin, storage, tenant, store)
        actor = str(uuid4())
        _member(pg_admin, tenant, actor, "owner", None)
        client = _client(app_conn_factory, storage, ProductIdentity(tenant, actor, "owner"))

        assert client.delete("/v1/knowledge/documents/없는문서", headers=_auth()).status_code == 202

    def test_a_store_manager_cannot_purge(
        self, app_conn_factory, pg_admin, storage, tenant, store
    ) -> None:
        """🔒 **업로드보다 좁다.** 포트가 테넌트로만 범위를 좁혀 A매장 매니저가 B매장 문서를
        지울 수 있게 되기 때문이다. 넓히려면 포트에 매장 범위를 먼저 만들어야 한다.
        """
        doc_id, track_id = self._upload(app_conn_factory, pg_admin, storage, tenant, store)
        actor = str(uuid4())
        _member(pg_admin, tenant, actor, "store_manager", store)
        client = _client(
            app_conn_factory, storage, ProductIdentity(tenant, actor, "store_manager", store)
        )

        response = client.delete(f"/v1/knowledge/documents/{doc_id}", headers=_auth())
        assert response.status_code == 403, response.text
        row = pg_admin.execute(
            "SELECT status FROM okf_ingest_jobs WHERE track_id = %s", (track_id,)
        ).fetchone()
        assert row["status"] == "pending", "거부됐는데 파기 표시가 됐다"

    def test_another_tenant_cannot_purge_our_document(
        self, app_conn_factory, pg_admin, storage, tenant, other_tenant, store
    ) -> None:
        """RLS 가 **실제로** 막는지 본다 — 남의 테넌트 owner 는 우리 문서를 못 지운다."""
        _doc_id, track_id = self._upload(app_conn_factory, pg_admin, storage, tenant, store)
        doc_id = _doc_id
        intruder = str(uuid4())
        _member(pg_admin, other_tenant, intruder, "owner", None)
        client = _client(
            app_conn_factory, storage, ProductIdentity(other_tenant, intruder, "owner")
        )

        # 요청 자체는 202 다(존재를 알려 주지 않는다). 중요한 것은 **행이 안 바뀌는 것**이다.
        assert (
            client.delete(f"/v1/knowledge/documents/{doc_id}", headers=_auth()).status_code == 202
        )
        row = pg_admin.execute(
            "SELECT status FROM okf_ingest_jobs WHERE track_id = %s", (track_id,)
        ).fetchone()
        assert row["status"] == "pending", "남의 테넌트가 우리 문서를 파기 표시했다"


class TestReuploadingAfterPurge:
    """🔴 **업로드와 파기가 만나는 지점** (2026-08-18).

    두 경로를 각각 만들고 나서 그 사이를 봤다. `enqueue` 의 멱등 충돌 분기는 기존 잡의
    `track_id` 를 **상태를 보지 않고** 돌려준다. 그런데 그 잡이 `purge_pending` 이면?

        1. 문서 X 업로드          → pending
        2. 문서 X 파기 요청        → purge_pending
        3. 문서 X **다시 업로드**  → 충돌 → 기존 track_id 반환 (여전히 purge_pending!)
        4. 파기 워커가 집어 간다   → **방금 올린 문서가 사라진다**

    사용자는 201 을 받고 "다시 올렸다" 고 믿는데 문서는 조용히 지워진다. 두 경로가 각자
    옳아서 각자의 테스트는 통과한다 — 사이가 비어 있을 뿐이다.
    """

    def _upload(self, client, store):
        return client.post("/v1/knowledge/documents", headers=_auth(), json=_body(store))

    def test_reuploading_a_purge_marked_document_does_not_hand_it_to_the_worker(
        self, app_conn_factory, pg_admin, storage, tenant, store
    ) -> None:
        actor = str(uuid4())
        _member(pg_admin, tenant, actor, "owner", None)
        client = _client(app_conn_factory, storage, ProductIdentity(tenant, actor, "owner"))

        first = self._upload(client, store).json()
        assert (
            client.delete(f"/v1/knowledge/documents/{first['docId']}", headers=_auth()).status_code
            == 202
        )

        again = self._upload(client, store)
        assert again.status_code == 201, again.text

        row = pg_admin.execute(
            "SELECT status FROM okf_ingest_jobs WHERE track_id = %s", (again.json()["trackId"],)
        ).fetchone()
        assert row["status"] == "pending", (
            f"재업로드했는데 잡이 {row['status']} 다 — 파기 워커가 방금 올린 문서를 지운다. "
            "사용자는 201 을 받고 다시 올렸다고 믿는다."
        )

    def test_reuploading_while_the_purge_is_in_flight_is_a_conflict(
        self, app_conn_factory, pg_admin, storage, tenant, store
    ) -> None:
        """🔒 워커가 **이미 지우는 중**이면 되살리지 않는다.

        되살리면 파기가 끝난 뒤 `finish_purge` 가 행을 지워 업로드가 통째로 사라진다.
        409 로 사실을 말하면 사용자는 잠시 뒤 다시 올리면 된다.
        """
        actor = str(uuid4())
        _member(pg_admin, tenant, actor, "owner", None)
        client = _client(app_conn_factory, storage, ProductIdentity(tenant, actor, "owner"))

        first = self._upload(client, store).json()
        client.delete(f"/v1/knowledge/documents/{first['docId']}", headers=_auth())
        # 워커가 claim 한 상태를 재현한다.
        pg_admin.execute(
            "UPDATE okf_ingest_jobs SET status='purging' WHERE track_id = %s",
            (first["trackId"],),
        )

        again = self._upload(client, store)
        assert again.status_code == 409, again.text
        assert again.json()["detail"] == "document_purge_in_progress"

    def test_a_revived_document_keeps_its_track_id(
        self, app_conn_factory, pg_admin, storage, tenant, store
    ) -> None:
        """되살리기는 새 잡을 만들지 않는다 — 같은 문서이므로 추적 번호도 같다."""
        actor = str(uuid4())
        _member(pg_admin, tenant, actor, "owner", None)
        client = _client(app_conn_factory, storage, ProductIdentity(tenant, actor, "owner"))

        first = self._upload(client, store).json()
        client.delete(f"/v1/knowledge/documents/{first['docId']}", headers=_auth())
        again = self._upload(client, store).json()

        assert again["trackId"] == first["trackId"]


class TestTheTenantQuota:
    """결정 (c) — 가공비는 회사가 내고, 남용은 **보유량**으로 막는다 (사용자 2026-08-18).

    🔒 상한이 *총 보유량*이지 월 단위가 아닌 이유: 매장의 매뉴얼·계약서는 흐름이 아니라
    재고다. 월 창을 두면 시계·시간대·월 경계 버그를 사는 대신 얻는 것이 없다.
    """

    def _client(self, app_conn_factory, pg_admin, storage, tenant, **caps):
        actor = str(uuid4())
        _member(pg_admin, tenant, actor, "owner", None)
        return TestClient(
            create_app(
                readiness_probe=lambda: [],
                tick_runner=lambda: {},
                product_identity_resolver=lambda t: ProductIdentity(tenant, actor, "owner"),
                knowledge_upload_service=PostgresKnowledgeUploadService(
                    app_conn_factory,
                    storage=storage,
                    ingestion=PostgresKnowledgeIngestion(app_conn_factory),
                    **caps,
                ),
            )
        )

    def test_the_document_count_cap_rejects_the_next_upload(
        self, app_conn_factory, pg_admin, storage, tenant, store
    ) -> None:
        client = self._client(app_conn_factory, pg_admin, storage, tenant, max_documents=1)

        first = client.post("/v1/knowledge/documents", headers=_auth(), json=_body(store))
        assert first.status_code == 201, first.text
        second = client.post(
            "/v1/knowledge/documents", headers=_auth(), json=_body(store, data=_PDF + b"other")
        )
        assert second.status_code == 422, second.text

    def test_reuploading_an_existing_document_is_not_blocked_by_the_cap(
        self, app_conn_factory, pg_admin, storage, tenant, store
    ) -> None:
        """🔒 상한에 딱 걸친 매장이 **이미 가진 문서**를 다시 올릴 때 막히면 안 된다 —
        재업로드는 보유량을 늘리지 않는다.
        """
        client = self._client(app_conn_factory, pg_admin, storage, tenant, max_documents=1)

        assert (
            client.post("/v1/knowledge/documents", headers=_auth(), json=_body(store)).status_code
            == 201
        )
        again = client.post("/v1/knowledge/documents", headers=_auth(), json=_body(store))
        assert again.status_code == 201, again.text

    def test_the_byte_cap_counts_what_was_actually_stored(
        self, app_conn_factory, pg_admin, storage, tenant, store
    ) -> None:
        """용량 상한은 **저장된 크기**를 센다 — 잡 행에 크기가 남아야 셀 수 있다(`0083`)."""
        client = self._client(
            app_conn_factory, pg_admin, storage, tenant, max_total_bytes=len(_PDF) + 5
        )

        first = client.post("/v1/knowledge/documents", headers=_auth(), json=_body(store))
        assert first.status_code == 201, first.text
        row = pg_admin.execute(
            "SELECT size_bytes FROM okf_ingest_jobs WHERE track_id = %s",
            (first.json()["trackId"],),
        ).fetchone()
        assert row["size_bytes"] == len(_PDF), "크기가 안 남았다 — 용량 상한을 셀 수 없다"

        second = client.post(
            "/v1/knowledge/documents", headers=_auth(), json=_body(store, data=_PDF + b"more")
        )
        assert second.status_code == 422, second.text

    def test_a_document_awaiting_purge_does_not_hold_the_slot(
        self, app_conn_factory, pg_admin, storage, tenant, store
    ) -> None:
        """지우고 올리려는 정상 흐름이 잠기면 안 된다 — 곧 사라질 것은 자리를 안 차지한다."""
        client = self._client(app_conn_factory, pg_admin, storage, tenant, max_documents=1)

        first = client.post("/v1/knowledge/documents", headers=_auth(), json=_body(store)).json()
        assert (
            client.delete(f"/v1/knowledge/documents/{first['docId']}", headers=_auth()).status_code
            == 202
        )

        other = client.post(
            "/v1/knowledge/documents", headers=_auth(), json=_body(store, data=_PDF + b"other")
        )
        assert other.status_code == 201, other.text

    def test_the_cap_is_per_tenant_not_global(
        self, app_conn_factory, pg_admin, storage, tenant, other_tenant, store
    ) -> None:
        """양성 대조 — 남의 매장 문서가 우리 상한을 깎으면 안 된다."""
        mine = self._client(app_conn_factory, pg_admin, storage, tenant, max_documents=1)
        assert (
            mine.post("/v1/knowledge/documents", headers=_auth(), json=_body(store)).status_code
            == 201
        )

        theirs = self._client(app_conn_factory, pg_admin, storage, other_tenant, max_documents=1)
        assert (
            theirs.post("/v1/knowledge/documents", headers=_auth(), json=_body(None)).status_code
            == 201
        )
