"""P5 합성 원천/업무 저장. 실제 dispatcher·Native SDK·P4 HTTP 포트를 사용합니다."""

from __future__ import annotations

import json
import os
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from uuid import NAMESPACE_URL, uuid4, uuid5

from langgraph_sdk import get_sync_client
from src.application.use_cases.product_actions import ProductIdentity
from src.infrastructure.agent_execution.authority import FrozenExecution, payload_digest
from src.infrastructure.agent_execution.dispatch import AgentWork
from src.infrastructure.agents.dossier_draft_seam import _projection_input
from src.infrastructure.agents.manager_agent import manager_agent_initial_input
from src.infrastructure.api.feature_flags import Plan40FeatureFlags
from src.infrastructure.composition.agent_dispatch import (
    DispatchBindings,
    build_agent_dispatch_worker,
)
from src.infrastructure.composition.remote_agent_projection import (
    DossierDraftProjection,
    ManagerAnswerProjection,
)

from test.support import plan76_p4_seoul as p4
from test.support.plan76_graphs import SCOPE, bindings

if os.environ.get("STOREOS_P5_SYNTHETIC_SERVER") != "1":
    raise RuntimeError("P5 requires explicit synthetic mode")
root = Path(os.environ["STOREOS_P5_SCRATCH"])
db_path = root / "work.sqlite"
app, p3 = p4.app, p4.p3
with closing(sqlite3.connect(db_path)) as db, db:
    db.executescript("""
        CREATE TABLE IF NOT EXISTS work(run_id TEXT PRIMARY KEY,mode TEXT,kind TEXT,
            receipt TEXT,status TEXT,last_seen TEXT,ack_lost INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS answers(run_id TEXT PRIMARY KEY,text TEXT,call_id TEXT);
    """)


def row(run_id):
    with closing(sqlite3.connect(db_path)) as db:
        db.row_factory = sqlite3.Row
        return dict(db.execute("SELECT * FROM work WHERE run_id=?", (run_id,)).fetchone())


def native_client(record, ticket, bearer):
    headers = {"x-storeos-storage-ref": record.run_id}
    if ticket:
        headers["x-storeos-execution-grant"] = ticket
    else:
        headers["authorization"] = "Bearer " + (bearer or "")
    native = get_sync_client(url=os.environ["STOREOS_P3_SERVER_URL"], headers=headers)
    with (root / "client-auth.jsonl").open("a", encoding="utf-8") as file:
        action = p3.authority.verify(ticket)[0].action if ticket else "user_read"
        file.write(
            json.dumps(
                {"run_id": record.run_id, "action": action, "has_user_bearer": bearer is not None}
            )
            + "\n"
        )
    if ticket:
        op, _ = p3.authority.verify(ticket)
        if op.action == "start" and row(record.run_id)["mode"] == "lost_native_ack":

            def lost(*args, **kwargs):
                native.runs.create(*args, **kwargs)
                raise TimeoutError("synthetic native acknowledgement lost")

            return SimpleNamespace(
                threads=native.threads, runs=SimpleNamespace(create=lost, cancel=native.runs.cancel)
            )
    return native


p3.service.client_for = native_client


class Queue:
    tenant_id = SCOPE.tenant_id

    def pending(self, limit):
        selected = os.environ.get("STOREOS_P5_ACTIVE_WORK", "")
        with closing(sqlite3.connect(db_path)) as db:
            rows = db.execute(
                "SELECT run_id FROM work WHERE receipt IS NULL "
                "AND (?='' OR run_id=?) "
                "ORDER BY COALESCE(last_seen,''),rowid LIMIT ?",
                (selected, selected, limit),
            ).fetchall()
        return [
            AgentWork(ProductIdentity(SCOPE.tenant_id, SCOPE.actor_id, "owner"), item[0])
            for item in rows
        ]

    def observed(self, item):
        with closing(sqlite3.connect(db_path)) as db, db:
            db.execute(
                "UPDATE work SET last_seen=? WHERE run_id=?",
                (datetime.now().isoformat(), item.run_id),
            )


def receipt(record, key):
    value = row(record.run_id)["receipt"]
    return value if value == "synthetic-result:" + key else None


def finish(record, result, key):
    current = p3.owner.current(record)
    if current.run_version != record.run_version:
        raise PermissionError("synthetic source version changed")
    status = (
        "cancelled"
        if result.get("stopped")
        else ("completed" if result["native_status"] == "success" else "failed")
    )
    with closing(sqlite3.connect(db_path)) as db, db:
        db.execute(
            "UPDATE work SET receipt=?,status=? WHERE run_id=?",
            ("synthetic-result:" + key, status, record.run_id),
        )
        lose = (
            row(record.run_id)["mode"] == "lost_projection_ack"
            and not row(record.run_id)["ack_lost"]
        )
        if lose:
            db.execute("UPDATE work SET ack_lost=1 WHERE run_id=?", (record.run_id,))
    if lose:
        raise TimeoutError("synthetic projection acknowledgement lost")
    return "synthetic-result:" + key


class Messages:
    def assert_run_lease(self, ctx):
        # Explicit lease/source double; production uses the existing PG owner.
        record = p3.ledger.record(ctx.identity.run_id)
        p3.authority.check(record)
        assert ctx.lease_owner == "synthetic-only"

    def published_answer(self, ctx):
        with closing(sqlite3.connect(db_path)) as db:
            found = db.execute(
                "SELECT text FROM answers WHERE run_id=?", (ctx.identity.run_id,)
            ).fetchone()
        return found[0] if found else None

    def publish_answer(self, ctx, text, call_id):
        self.assert_run_lease(ctx)
        with closing(sqlite3.connect(db_path)) as db, db:
            db.execute(
                "INSERT INTO answers VALUES(?,?,?) ON CONFLICT DO NOTHING",
                (ctx.identity.run_id, text, call_id),
            )


class Storage:
    def put(self, key, data, *, content_type):
        base = (root / "objects").resolve()
        path = (base / key).resolve()
        assert path.is_relative_to(base)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)


def owner_for(identity):
    class Owner:
        def receipt(self, record, key):
            return receipt(record, key)

        def apply(self, record, result, key):
            if record.graph == "dossier":

                def complete(rec, job, draft, outcome, operation):
                    if draft:
                        p4.repo.insert(
                            "dossier_results",
                            {
                                "id": rec.run_id,
                                "result_ref": draft.result_ref,
                                "output_digest": draft.output_digest,
                                "provenance_refs": list(draft.provenance_refs),
                            },
                            p4.bind(rec).context.identity,
                        )
                    return finish(rec, outcome, operation)

                return DossierDraftProjection(
                    job_for=lambda rec: p3.source()["jobs"][rec.run_id],
                    assert_current=lambda rec, job: p3.authority.check(rec),
                    storage=Storage(),
                    lookup=receipt,
                    finish=complete,
                ).apply(record, result, key)
            if record.graph == "manager":
                return ManagerAnswerProjection(
                    context_for=lambda rec: p4.bind(rec).context,
                    messages=Messages(),
                    assert_current=lambda ctx: p3.authority.check(record),
                    lookup=receipt,
                    finish=lambda ctx, outcome, operation: finish(record, outcome, operation),
                ).apply(record, result, key)
            return finish(record, result, key)

    return Owner()


def worker():
    return build_agent_dispatch_worker(
        bindings=DispatchBindings(
            queues=lambda: [Queue()], services=lambda who: p3.service, owners=owner_for
        ),
        flags=Plan40FeatureFlags.from_env({"AGENT_REMOTE_DISPATCH": "true"}),
    )


@app.post("/synthetic/p5/enqueue")
def enqueue(body: dict):
    data = p3.source()
    kind, mode = body.get("kind", "manager"), body.get("mode", "normal")
    run_id = body.get("synthetic_run_id") or str(uuid4())
    with closing(sqlite3.connect(db_path)) as db:
        found = db.execute("SELECT run_id FROM work WHERE run_id=?", (run_id,)).fetchone()
    if found:
        return data["records"][run_id]
    if kind == "dossier":
        job = {
            **bindings("dossier").job,
            "job_id": run_id,
            "parent_run_id": run_id,
            "input_ref": "synthetic:dossier:" + run_id,
        }
        data.setdefault("jobs", {})[run_id] = job
        payload = _projection_input(job)
    else:
        payload = {"messages": [{"role": "user", "content": "synthetic grant draft"}]}
        if kind == "manager":
            payload = manager_agent_initial_input(
                payload, prepared_at=datetime.fromisoformat(data["now"])
            )
    record = FrozenExecution(
        run_id,
        SCOPE.tenant_id,
        SCOPE.store_id,
        SCOPE.actor_id,
        kind,
        1,
        "synthetic:work:" + run_id,
        datetime.fromisoformat(data["now"]) + timedelta(hours=1),
        payload_digest(payload),
    )
    data["records"][run_id], data["payloads"][run_id] = record.wire(), payload
    data.setdefault("modes", {})[run_id] = (
        mode if mode in {"budget", "stop_after_model"} else "normal"
    )
    p3.save(data)
    with closing(sqlite3.connect(db_path)) as db, db:
        db.execute(
            "INSERT INTO work(run_id,mode,kind,status) VALUES (?,?,?,'queued')",
            (run_id, mode, kind),
        )
    return record.wire()


@app.post("/synthetic/p5/schedule")
def schedule(body: dict):
    from src.application.automations.create_automation_run import (
        AutomationEventWorker,
        CreatedAutomationRun,
        PlatformServicePrincipal,
    )
    from src.infrastructure.runtime.automation_scheduler import (
        AutomationScheduler,
        ScheduledAutomation,
    )

    created = []

    class Gateway:
        def create_automation_run(self, *, event, principal, salt_version, allow_tenant_wide):
            run_id = str(uuid5(NAMESPACE_URL, SCOPE.tenant_id + ":" + event.event_id))
            with closing(sqlite3.connect(db_path)) as db:
                existed = (
                    db.execute("SELECT 1 FROM work WHERE run_id=?", (run_id,)).fetchone()
                    is not None
                )
            record = enqueue({"synthetic_run_id": run_id})
            created.append(record)
            return CreatedAutomationRun(
                record["run_id"], "created", "synthetic", "synthetic:v1", "claude", not existed
            )

    event_worker = AutomationEventWorker(
        resolve_principal=lambda tenant: PlatformServicePrincipal(
            tenant, "66666666-6666-4666-8666-666666666666", "synthetic-v1", 0, True
        ),
        gateway=Gateway(),
        salt_version="synthetic-v1",
        max_event_age=timedelta(hours=1),
    )
    scheduler = AutomationScheduler(
        tenant_ids=lambda: [SCOPE.tenant_id],
        scope_for=lambda tenant: None,
        schedules_for=lambda tenant, scope: [
            ScheduledAutomation("55555555-5555-4555-8555-555555555555", "0 0 * * *", SCOPE.store_id)
        ],
        handle=event_worker.handle,
        now=lambda: datetime.fromisoformat(body["at"]),
    )
    report = scheduler.run_once()
    return {"report": report, "record": created[0] if created else None}


@app.get("/synthetic/p5/work/{run_id}")
def inspect_work(run_id: str):
    value = row(run_id)
    with closing(sqlite3.connect(db_path)) as db:
        value["answers"] = db.execute(
            "SELECT text,call_id FROM answers WHERE run_id=?", (run_id,)
        ).fetchall()
    value["provider_calls"] = sum(r["run_id"] == run_id for r in p4.provider_seen)
    value["dossier_results"] = p4.repo.query(
        "dossier_results", {"id": run_id}, SimpleNamespace(tenant_id=SCOPE.tenant_id)
    )
    value["artifacts"] = [
        p.relative_to(root).as_posix()
        for p in (root / "objects" / SCOPE.tenant_id / "dossier-drafts" / run_id).glob("*.json")
    ]
    return value
