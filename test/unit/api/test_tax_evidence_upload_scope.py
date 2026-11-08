"""동일한 증빙 바이트를 다른 매장에 올려도 원본 신원을 혼동하지 않아야 합니다.

실제 업로드 서비스와 엄격한 저장소·큐 대역을 사용하며 DB·worker·모델은 실행하지 않습니다.
"""

import base64
from contextlib import contextmanager
from dataclasses import replace
from uuid import uuid4

import pytest
from src.application.use_cases.product_actions import ProductIdentity
from src.domain.errors import IllegalTransition, PermissionDenied
from src.domain.services.knowledge_quota import TenantCorpusUsage
from src.domain.value_objects.knowledge import IngestStatus
from src.infrastructure.api.knowledge import KnowledgeUploadBody, PostgresKnowledgeUploadService
from test.fakes import InMemoryPhotoStorage

TENANT = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
FIRST = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
SECOND = "cccccccc-cccc-4ccc-8ccc-cccccccccccc"


class Queue:
    """실제 PG 큐와 같은 tenant·idempotency_key의 UNIQUE 계약입니다."""

    def __init__(self):
        self.jobs = {}
        self.states = {}

    def enqueue(self, ref, *, idempotency_key):
        key = ref.tenant_id, idempotency_key
        if key not in self.jobs:
            self.jobs[key] = (str(uuid4()), ref)
        track = self.jobs[key][0]
        if self.states.get(track) == IngestStatus.PURGING:
            raise IllegalTransition("synthetic purge in progress")
        self.states.setdefault(track, IngestStatus.PENDING)
        return track

    def status(self, track, scope):
        assert any(
            tenant == scope.tenant_id and job[0] == track for (tenant, _), job in self.jobs.items()
        )
        return self.states[track]


class Upload(PostgresKnowledgeUploadService):
    @contextmanager
    def _upload_admission(self, identity):
        yield

    def _existing_upload(self, identity, store_id, content_hash):
        for (tenant, key), (track, ref) in self._ingestion.jobs.items():
            if (tenant, ref.store_id, ref.content_hash) == (
                identity.tenant_id,
                store_id,
                content_hash,
            ):
                return ref, key, self._ingestion.states[track]
        return None

    def _require_store(self, identity, store_id):
        assert identity.tenant_id == TENANT
        if store_id not in {None, FIRST, SECOND}:
            raise PermissionDenied("synthetic store scope")

    def _recent_upload_count(self, identity):
        return 0

    def _record_upload_event(self, identity):
        pass

    def _usage_excluding(self, identity, idempotency_key):
        return TenantCorpusUsage(0, 0)


def world():
    def no_database():
        raise AssertionError("this unit test must not open a database")

    queue = Queue()
    storage = InMemoryPhotoStorage({})
    service = Upload(no_database, storage=storage, ingestion=queue)
    return service, queue, ProductIdentity(TENANT, "synthetic-owner", "owner")


def command(store):
    return KnowledgeUploadBody(
        storeId=store,
        filename="synthetic-tax-evidence.txt",
        contentType="text/plain",
        contentBase64=base64.b64encode(b"same synthetic evidence bytes\n").decode("ascii"),
        uploaderContext="합성 세무 증빙",
    )


def test_same_bytes_are_idempotent_within_one_store_but_not_between_stores():
    service, queue, identity = world()
    first = service.upload(identity, command(FIRST))
    repeated = service.upload(identity, command(FIRST))
    second = service.upload(identity, command(SECOND))
    assert first["storeId"] == FIRST and second["storeId"] == SECOND
    assert first["trackId"] == repeated["trackId"]
    assert first["contentHash"] == second["contentHash"]
    assert first["trackId"] != second["trackId"]
    assert {job.store_id for _, job in queue.jobs.values()} == {FIRST, SECOND}


def test_tenant_wide_original_does_not_replace_a_store_specific_upload():
    service, queue, identity = world()
    shared = service.upload(identity, command(None))
    store = service.upload(identity, command(FIRST))
    assert shared["contentHash"] == store["contentHash"]
    assert shared["trackId"] != store["trackId"]
    assert {job.store_id for _, job in queue.jobs.values()} == {None, FIRST}


def test_replay_keeps_the_first_original_type_and_storage_key():
    service, queue, identity = world()
    first = service.upload(identity, command(FIRST))
    markdown = command(FIRST).model_copy(
        update={"filename": "same-evidence.md", "content_type": "text/markdown"}
    )
    again = service.upload(identity, markdown)
    assert again["trackId"] == first["trackId"]
    assert again["docId"] == first["docId"]
    assert again["storageKey"] == first["storageKey"]
    assert len(service._storage.blobs) == 1
    assert next(iter(queue.jobs.values()))[1].content_type == "text/plain"


def test_replay_reports_the_actual_processed_state():
    service, queue, identity = world()
    first = service.upload(identity, command(FIRST))
    queue.states[first["trackId"]] = IngestStatus.PROCESSED
    again = service.upload(identity, command(FIRST))
    assert again["trackId"] == first["trackId"]
    assert again["ingestStatus"] == "processed"


def test_in_flight_purge_rejects_a_changed_filename_before_creating_another_object(monkeypatch):
    service, queue, identity = world()
    first = service.upload(identity, command(FIRST))
    queue.states[first["trackId"]] = IngestStatus.PURGING
    reads = []
    exists = service._storage.exists

    def read(key):
        reads.append(key)
        return exists(key)

    monkeypatch.setattr(service._storage, "exists", read)
    markdown = command(FIRST).model_copy(
        update={"filename": "same-evidence.md", "content_type": "text/markdown"}
    )
    with pytest.raises(IllegalTransition):
        service.upload(identity, markdown)
    assert len(service._storage.blobs) == 1
    assert reads == []


def test_same_scope_legacy_original_reuses_the_track_without_rewriting_its_identity():
    service, queue, identity = world()
    first = service.upload(identity, command(FIRST))
    _, ref = next(iter(queue.jobs.values()))
    queue.jobs = {
        (TENANT, ref.content_hash): (
            first["trackId"],
            replace(ref, doc_id=ref.content_hash, size_bytes=0),
        )
    }
    again = service.upload(identity, command(FIRST))
    assert again["trackId"] == first["trackId"]
    assert again["docId"] == first["contentHash"]
    assert again["size"] == first["size"]
    assert len(queue.jobs) == 1


def test_other_store_legacy_original_is_not_used_for_the_new_store():
    service, queue, identity = world()
    first = service.upload(identity, command(FIRST))
    _, ref = next(iter(queue.jobs.values()))
    queue.jobs = {
        (TENANT, ref.content_hash): (first["trackId"], replace(ref, doc_id=ref.content_hash))
    }
    second = service.upload(identity, command(SECOND))
    assert second["trackId"] != first["trackId"]
    assert second["docId"] != first["contentHash"]
    assert len(queue.jobs) == 2
