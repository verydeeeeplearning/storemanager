"""OKF Knowledge Plane 실어댑터 — Apache AGE(graph) + pgvector(embedding) (PLAN_32 · TRAJECTORY C).

concept를 AGE graph의 `Concept` vertex로 저장(source of truth)하고, 임베딩은 pgvector
`okf_embeddings`에 둔다. search는 hybrid: 임베딩 top-k(테넌트/workspace 격리) → cypher hydrate.
thin adapter(deep lock-in 금지, SPEC §6) — cypher/pgvector를 OKFPort 뒤에 격리한다.

격리: tenant + workspace(D4). 전역(tenant='')은 read 허용, cross-tenant는 0건(USING 술어).
propose_patch는 staging-only(PendingWriteId 반환, 그래프 미변경) — 직접 쓰기 0(R-tier 준수).
주입 안전: cypher는 파라미터(agtype JSON)로만 값 전달, 식별자/그래프명은 고정.
임베딩 차원/모델(D3/D12)은 PLAN_32 §0.4 사람 결정 — 여기선 주입형 embedder + 기본 1536차원.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any, cast
from uuid import uuid4

from psycopg import Connection

from src.domain.interfaces.ports import InjectionPolicy, ModelUsage, OKFSearchResult

ConnFactory = Callable[[], Connection]
# bare-list 또는 (vector, ModelUsage) 둘 다 허용 — _embed_vec가 정규화(F-A 측정 seam·하위호환).
Embedder = Callable[[str], "list[float] | tuple[list[float], ModelUsage]"]
UsageSink = Callable[[ModelUsage], None]

EMBED_DIM = 1536  # OpenAI text-embedding-3-small 기본(운영 확정은 PLAN_32 §0.4)
_GRAPH = "okf"
_SEARCH_K = 20
_MAX_DEPTH = 3  # RELATES 다단계 traversal 최대 홉(폭주/순환 비용 방어)

# cypher 쿼리 f-string에 보간을 허용하는 식별자 allowlist (PLAN_38 9A sec-okf-cypher lock-in).
# 전부 상수/클램프 정수/고정 식별자(_GRAPH=그래프명·set_clause/ret=고정속성·hops=클램프·cols=상수·
# c/p=상수 iterable 루프변수)다 — 값(query/cid/tenant/body 등)은 절대 보간 금지(전부 $param agtype).
# test/security/test_okf_cypher_static_guard.py가 이 집합 밖 보간을 머지 차단한다.
ALLOWED_CYPHER_INTERP = frozenset({"_GRAPH", "set_clause", "ret", "hops", "cols", "c", "p"})

# Concept vertex가 보유하는 스칼라 속성(전부 cypher 파라미터로만 set).
_PROPS = (
    "public_cid",
    "title",
    "body",
    "type",
    "trust_level",
    "review_status",
    "sensitivity",
    "injection_policy",
    "ttl_days",
    "source_url",
    "citation_ref",
    "tenant",
    "workspace",
)
_INJECTION_POLICIES = {"allow", "sanitize", "quarantine", "block"}


def _injection_policy(raw: Any) -> InjectionPolicy:
    if raw in _INJECTION_POLICIES:
        return cast(InjectionPolicy, raw)
    return "quarantine"


def _vec_literal(values: list[float]) -> str:
    return "[" + ",".join(repr(float(v)) for v in values) + "]"


def _storage_cid(tenant: str, workspace: str, public_cid: str) -> str:
    return json.dumps(
        {"tenant": tenant, "workspace": workspace, "cid": public_cid},
        sort_keys=True,
        separators=(",", ":"),
    )


def _candidate_storage_cids(tenant: str, workspace: str, public_cid: str) -> list[str]:
    tenant_cid = _storage_cid(tenant, workspace, public_cid)
    if not tenant:
        return [tenant_cid]
    return [tenant_cid, _storage_cid("", workspace, public_cid)]


def _ag(value: Any) -> Any:
    """agtype(JSON 인코딩 스칼라) → python."""
    return json.loads(value) if value is not None else None


class AgeOKFAdapter:
    """OKFPort 구현 — AGE vertex 저장 + pgvector hybrid search. conn_factory는 kp-db 커넥션."""

    def __init__(
        self,
        conn_factory: ConnFactory,
        *,
        embedder: Embedder,
        usage_sink: UsageSink | None = None,
        writer_conn_factory: ConnFactory | None = None,
        embedding_tenant_id: str | None = None,
    ) -> None:
        # reader=conn_factory(kp_app, RLS — read마다 GUC app.tenant_id 설정). writer는
        # migration/ingestion 조립에서만 명시적으로 주입한다.
        self._connect = conn_factory
        self._connect_writer = writer_conn_factory
        self._embedder = embedder
        self._usage_sink = usage_sink
        self._embedding_tenant_id = embedding_tenant_id

    def _writer(self) -> Connection:
        if self._connect_writer is None:
            raise RuntimeError("OKF adapter is read-only")
        return self._connect_writer()

    def _embed_vec(
        self, text: str, *, tenant: str | None = None, allow_global: bool = False
    ) -> str:
        """임베더 결과를 pgvector 리터럴로. bare-list/(vector, usage) 둘 다 정규화하고,
        측정 usage가 있으면 usage_sink로 흘린다(감사 F-A: search-time 임베딩 비용 관측).

        🔒 `embedding_tenant_id`가 막는 것은 **테넌트 A의 예산·privacy 판정으로 고정된
        임베더가 테넌트 B의 본문을 provider로 보내는 것**이다. 그 보호는 그대로 둔다.

        🔴 다만 `allow_global`(인입 쓰기 경로)에서 **전역 코퍼스(`tenant=''`)만** 예외다.
        *누가 비용을 내는가*와 *그 데이터가 누구 것인가*는 원래 다른 축인데 한 필드가 둘 다
        답하고 있었고, 그 탓에 전역 법령 적재는 **첫 조문에서 죽었다**(실측 2026-08-18).
        전역 코퍼스는 아무 테넌트의 것도 아닌 공개 법령이라 A의 신원으로 임베딩해도 다른
        테넌트의 데이터가 새지 않는다.

        ⚠️ **검색 경로는 열지 않는다.** 거기서 `tenant=''`는 "전역 자산"이 아니라 "테넌트를
        모르는 호출자"라는 뜻이라, 열면 신원 없는 요청이 남의 게이트웨이 임베더를 태워
        그 테넌트의 예산을 쓴다.
        """
        if self._embedding_tenant_id is not None and tenant != self._embedding_tenant_id:
            if not (allow_global and tenant == ""):
                raise ValueError("OKF embedding tenant mismatch")
        result = self._embedder(text)
        if isinstance(result, tuple):
            vector, usage = result
            if self._usage_sink is not None:
                self._usage_sink(usage)
        else:
            vector = result
        return _vec_literal(vector)

    @staticmethod
    def _prep(conn: Connection, *, load_age: bool = True) -> None:
        from psycopg.errors import InsufficientPrivilege

        if not load_age:
            conn.execute("SET search_path = ag_catalog, public")
            return

        try:
            conn.execute("LOAD 'age'")  # superuser writer 경로.
        except InsufficientPrivilege:
            # kp_app(non-superuser, 9B)는 LOAD 불가 — age는 ALTER ROLE session_preload_libraries로
            # 세션 시작 시 사전 로드된다(0002_okf_rls.sql). autocommit이라 실패가 txn을 깨지 않는다.
            pass
        conn.execute("SET search_path = ag_catalog, public")

    @staticmethod
    def _scope(conn: Connection, tenant: str) -> None:
        """kp_app reader RLS용 세션 GUC 설정 (9B sec-okf-rls). okf_embeddings 정책이
        current_setting('app.tenant_id')로 self+global을 강제한다. superuser면 RLS 우회라 무효.
        """
        conn.execute("SELECT set_config('app.tenant_id', %s, true)", (tenant,))

    def ensure_schema(self) -> None:
        """create_graph(okf) + okf_embeddings 테이블 (idempotent). 운영은 kp_migrations."""
        with self._writer() as conn:  # DDL = service-role writer
            conn.autocommit = True
            self._prep(conn)
            exists = conn.execute("SELECT 1 FROM ag_graph WHERE name = %s", (_GRAPH,)).fetchone()
            if not exists:
                conn.execute("SELECT create_graph(%s)", (_GRAPH,))
            conn.execute(
                f"CREATE TABLE IF NOT EXISTS okf_embeddings ("
                f"  cid text PRIMARY KEY, tenant text NOT NULL DEFAULT '', "
                f"  workspace text NOT NULL DEFAULT 'default', "
                f"  embedding vector({EMBED_DIM}) NOT NULL)"
            )

    def upsert(self, concept: dict[str, Any], scope: Any, *, workspace: str = "default") -> str:
        """Concept vertex + 임베딩 upsert(ingest 경로). 반환=concept_id."""
        # 🔒 **돈을 쓰기 전에 막는다.** 임베딩은 `_writer()`보다 먼저 일어나므로, 읽기
        #    전용 어댑터로 upsert를 부르면 provider 호출을 끝낸 뒤에야 "read-only"로
        #    죽었다. 실패는 같지만 청구서는 남는다.
        if self._connect_writer is None:
            raise RuntimeError("OKF adapter is read-only")
        cid = str(concept["concept_id"])
        tenant = scope.tenant_id or ""
        storage_cid = _storage_cid(tenant, workspace, cid)
        props = {
            "cid": storage_cid,
            "public_cid": cid,
            "title": concept.get("title", ""),
            "body": concept.get("body", ""),
            "type": concept.get("source_type", "manual"),
            "trust_level": concept.get("trust_level", "tenant_admin"),
            "review_status": concept.get("review_status", "approved"),
            "sensitivity": concept.get("sensitivity", "internal"),
            # fail-closed 기본(9B Finding 5): 미지정 concept은 quarantine — 검색측 게이트가
            # 에이전트 컨텍스트에서 제외한다. allow/sanitize는 인입 경로가 명시 opt-in해야 한다.
            "injection_policy": concept.get("injection_policy", "quarantine"),
            "ttl_days": concept.get("ttl_days"),
            "source_url": concept.get("source_url"),
            "citation_ref": concept.get("citation_ref", cid),
            "tenant": tenant,
            "workspace": workspace,
        }
        set_clause = ", ".join(f"n.{p} = ${p}" for p in _PROPS)
        cypher = (
            f"SELECT * FROM cypher('{_GRAPH}', $$ MERGE (n:Concept {{cid: $cid}}) "
            f"SET {set_clause} $$, %s) AS (v agtype)"
        )
        emb = self._embed_vec(f"{props['title']} {props['body']}", tenant=tenant, allow_global=True)
        with self._writer() as conn:  # upsert(전역/테넌트 corpus 쓰기) = service-role
            with conn.transaction():
                self._prep(conn)
                conn.execute(cypher, (json.dumps(props),))
                conn.execute(
                    "INSERT INTO okf_embeddings(cid, tenant, workspace, embedding) "
                    "VALUES (%s, %s, %s, %s::vector) "
                    "ON CONFLICT (cid) DO UPDATE SET embedding = EXCLUDED.embedding, "
                    "tenant = EXCLUDED.tenant, workspace = EXCLUDED.workspace",
                    (storage_cid, tenant, workspace, emb),
                )
        return cid

    def search(
        self,
        query: str,
        type: str | None,
        tags: list[str] | None,
        scope: Any,
        *,
        workspace: str = "default",
    ) -> list[OKFSearchResult]:
        """hybrid 검색: 임베딩 top-k(테넌트/workspace 격리·전역 허용) → hydrate + type 필터."""
        tenant = scope.tenant_id or ""
        qvec = self._embed_vec(query, tenant=tenant) if query else None
        with self._connect() as conn:
            conn.autocommit = True
            self._prep(conn)
            conn.autocommit = False
            self._scope(conn, tenant)  # kp_app RLS — okf_embeddings self+global 필터
            if qvec is not None:
                rows = conn.execute(
                    "SELECT cid, 1 - (embedding <=> %s::vector) AS score "
                    "FROM okf_embeddings "
                    "WHERE tenant IN (%s, '') AND workspace = %s "
                    "ORDER BY embedding <=> %s::vector LIMIT %s",
                    (qvec, tenant, workspace, qvec, _SEARCH_K),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT cid, 1.0 AS score FROM okf_embeddings "
                    "WHERE tenant IN (%s, '') AND workspace = %s LIMIT %s",
                    (tenant, workspace, _SEARCH_K),
                ).fetchall()
            scores = {str(cid): float(score) for cid, score in rows}
            if not scores:
                return []
            hydrated = self._hydrate(conn, list(scores), tenant)
        results = [
            self._to_result(node, score=scores.get(node["cid"], 0.0))
            for node in hydrated
            if type is None or node.get("type") == type
        ]
        results.sort(key=lambda r: r.score, reverse=True)
        return results

    def view(self, concept_id: str, scope: Any, *, workspace: str = "default") -> Any | None:
        """concept_id로 단건 조회 — 테넌트/workspace 격리(타 테넌트는 None)."""
        tenant = scope.tenant_id or ""
        with self._connect() as conn:
            conn.autocommit = True
            self._prep(conn)
            conn.autocommit = False
            self._scope(conn, tenant)  # kp_app RLS
            nodes = self._hydrate(
                conn, _candidate_storage_cids(tenant, workspace, concept_id), tenant
            )
        visible = [
            node
            for node in nodes
            if (node.get("public_cid") or node["cid"]) == concept_id
            and node.get("workspace") == workspace
        ]
        visible.sort(key=lambda node: 0 if node.get("tenant") == tenant else 1)
        if visible:
            return self._public_node(visible[0])
        return None

    def propose_patch(self, concept_id: str, patch: Any, rationale: str) -> str:
        """staging-only — PendingWriteId만 반환하고 그래프는 변경하지 않는다(직접 쓰기 0)."""
        return f"pw-okf-{concept_id}-{uuid4().hex[:8]}"

    def relate(
        self,
        src_cid: str,
        dst_cid: str,
        scope: Any,
        *,
        kind: str = "relates",
        workspace: str = "default",
    ) -> bool:
        """두 Concept 간 RELATES 엣지 생성(MERGE=멱등). 반환=생성 여부.

        fail-closed 격리: 양 끝점이 모두 테넌트 가시(tenant∈{self,''})·동일 workspace일 때만 엣지를
        만든다 — cross-tenant/cross-workspace 엣지 0. 엣지 라벨은 고정(RELATES, 식별자 주입 방지),
        의미 종류는 `kind` 속성으로 파라미터 전달. 끝점 미가시면 엣지 미생성(False).
        """
        tenant = scope.tenant_id or ""
        cypher = (
            f"SELECT * FROM cypher('{_GRAPH}', $$ "
            f"MATCH (a:Concept {{cid: $src}}), (b:Concept {{cid: $dst}}) "
            f"WHERE (a.tenant = $tenant OR a.tenant = '') "
            f"  AND (b.tenant = $tenant OR b.tenant = '') "
            f"  AND a.workspace = $ws AND b.workspace = $ws "
            f"MERGE (a)-[r:RELATES]->(b) SET r.kind = $kind "
            f"RETURN a.cid $$, %s) AS (a agtype)"
        )
        with self._writer() as conn:  # 엣지 생성(write) = service-role
            with conn.transaction():
                self._prep(conn)
                src_candidates = _candidate_storage_cids(tenant, workspace, src_cid)
                dst_candidates = _candidate_storage_cids(tenant, workspace, dst_cid)
                src_storage = self._pick_storage_cid(
                    self._hydrate(conn, src_candidates, tenant), src_candidates, workspace
                )
                dst_storage = self._pick_storage_cid(
                    self._hydrate(conn, dst_candidates, tenant), dst_candidates, workspace
                )
                if src_storage is None or dst_storage is None:
                    return False
                params = {
                    "src": src_storage,
                    "dst": dst_storage,
                    "tenant": tenant,
                    "ws": workspace,
                    "kind": kind,
                }
                rows = conn.execute(cypher, (json.dumps(params),)).fetchall()
        return bool(rows)

    def related(
        self,
        concept_id: str,
        scope: Any,
        *,
        depth: int = 1,
        workspace: str = "default",
    ) -> list[OKFSearchResult]:
        """concept_id에서 RELATES를 1..depth 홉 traversal → 연결된 개념(검색 근거 결합).

        테넌트/workspace 격리: 반환 개념은 테넌트 가시(tenant∈{self,''})·동일 workspace만. 자기
        자신 제외, 다중 경로로 도달한 개념은 1회만(distinct). depth는 [1, _MAX_DEPTH]로 클램프.
        """
        hops = max(1, min(int(depth), _MAX_DEPTH))
        tenant = scope.tenant_id or ""
        cols = ("cid",) + _PROPS
        ret = ", ".join(f"m.{c}" for c in cols)
        # depth는 정수 클램프 값이라 식별자 위치에 안전 인라인(값은 전부 파라미터).
        cypher = (
            f"SELECT * FROM cypher('{_GRAPH}', $$ "
            f"MATCH (n:Concept)-[:RELATES*1..{hops}]->(m:Concept) "
            # 시작 노드 n도 테넌트 가시여야 한다(존재 오라클 차단 — 타테넌트 cid의 관계 노출 방지).
            f"WHERE n.cid IN $cids AND (n.tenant = $tenant OR n.tenant = '') "
            f"  AND (m.tenant = $tenant OR m.tenant = '') AND m.workspace = $ws "
            f"  AND NOT m.cid IN $cids "
            f"RETURN {ret} $$, %s) AS ({', '.join(f'{c} agtype' for c in cols)})"
        )
        params = json.dumps(
            {
                "cids": _candidate_storage_cids(tenant, workspace, concept_id),
                "tenant": tenant,
                "ws": workspace,
            }
        )
        with self._connect() as conn:
            conn.autocommit = True
            self._prep(conn)
            conn.autocommit = False
            self._scope(conn, tenant)  # kp_app RLS
            rows = conn.execute(cypher, (params,)).fetchall()
        seen: dict[str, dict[str, Any]] = {}
        for row in rows:
            node = {col: _ag(val) for col, val in zip(cols, row, strict=True)}
            seen.setdefault(node["cid"], node)  # distinct(첫 도달 유지)
        results = [self._to_result(node, score=1.0) for node in seen.values()]
        results.sort(key=lambda r: r.concept_id)  # 결정론 순서
        return results

    def _hydrate(self, conn: Connection, cids: list[str], tenant: str) -> list[dict[str, Any]]:
        """cid 목록 → Concept vertex 속성(테넌트/전역만 — cross-tenant 0)."""
        cols = ("cid",) + _PROPS
        ret = ", ".join(f"n.{c}" for c in cols)
        cypher = (
            f"SELECT * FROM cypher('{_GRAPH}', $$ MATCH (n:Concept) "
            f"WHERE n.cid IN $cids AND (n.tenant = $tenant OR n.tenant = '') "
            f"RETURN {ret} $$, %s) AS ({', '.join(f'{c} agtype' for c in cols)})"
        )
        params = json.dumps({"cids": cids, "tenant": tenant})
        rows = conn.execute(cypher, (params,)).fetchall()
        return [{col: _ag(val) for col, val in zip(cols, row, strict=True)} for row in rows]

    @staticmethod
    def _pick_storage_cid(
        nodes: list[dict[str, Any]], candidates: list[str], workspace: str
    ) -> str | None:
        available = {node["cid"] for node in nodes if node.get("workspace") == workspace}
        for cid in candidates:
            if cid in available:
                return cid
        return None

    @staticmethod
    def _public_node(node: dict[str, Any]) -> dict[str, Any]:
        public = dict(node)
        public["cid"] = node.get("public_cid") or node["cid"]
        return public

    @staticmethod
    def _to_result(node: dict[str, Any], *, score: float) -> OKFSearchResult:
        tenant = node.get("tenant") or None
        body = node.get("body") or ""
        public_cid = node.get("public_cid") or node["cid"]
        return OKFSearchResult(
            concept_id=public_cid,
            tenant_id=tenant,
            scope="global" if tenant is None else "tenant",
            title=node.get("title") or "",
            snippet=body[:200],
            citation_ref=node.get("citation_ref") or public_cid,
            source_url=node.get("source_url"),
            source_type=node.get("type") or "manual",
            trust_level=node.get("trust_level") or "tenant_admin",
            review_status=node.get("review_status") or "approved",
            sensitivity=node.get("sensitivity") or "internal",
            injection_policy=_injection_policy(node.get("injection_policy")),
            ttl_days=node.get("ttl_days"),
            stale=False,
            score=score,
        )
