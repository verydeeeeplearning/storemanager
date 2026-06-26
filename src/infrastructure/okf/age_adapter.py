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
from typing import Any
from uuid import uuid4

from psycopg import Connection

from src.domain.interfaces.ports import OKFSearchResult

ConnFactory = Callable[[], Connection]
Embedder = Callable[[str], list[float]]

EMBED_DIM = 1536  # OpenAI text-embedding-3-small 기본(운영 확정은 PLAN_32 §0.4)
_GRAPH = "okf"
_SEARCH_K = 20
_MAX_DEPTH = 3  # RELATES 다단계 traversal 최대 홉(폭주/순환 비용 방어)

# Concept vertex가 보유하는 스칼라 속성(전부 cypher 파라미터로만 set).
_PROPS = (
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


def _vec_literal(values: list[float]) -> str:
    return "[" + ",".join(repr(float(v)) for v in values) + "]"


def _ag(value: Any) -> Any:
    """agtype(JSON 인코딩 스칼라) → python."""
    return json.loads(value) if value is not None else None


class AgeOKFAdapter:
    """OKFPort 구현 — AGE vertex 저장 + pgvector hybrid search. conn_factory는 kp-db 커넥션."""

    def __init__(self, conn_factory: ConnFactory, *, embedder: Embedder) -> None:
        self._connect = conn_factory
        self._embedder = embedder

    @staticmethod
    def _prep(conn: Connection) -> None:
        conn.execute("LOAD 'age'")
        conn.execute("SET search_path = ag_catalog, public")

    def ensure_schema(self) -> None:
        """create_graph(okf) + okf_embeddings 테이블 (idempotent). 운영은 kp_migrations."""
        with self._connect() as conn:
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
        cid = str(concept["concept_id"])
        tenant = scope.tenant_id or ""
        props = {
            "cid": cid,
            "title": concept.get("title", ""),
            "body": concept.get("body", ""),
            "type": concept.get("source_type", "manual"),
            "trust_level": concept.get("trust_level", "tenant_admin"),
            "review_status": concept.get("review_status", "approved"),
            "sensitivity": concept.get("sensitivity", "internal"),
            "injection_policy": concept.get("injection_policy", "sanitize"),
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
        emb = _vec_literal(self._embedder(f"{props['title']} {props['body']}"))
        with self._connect() as conn:
            conn.autocommit = True
            self._prep(conn)
            conn.execute(cypher, (json.dumps(props),))
            conn.execute(
                "INSERT INTO okf_embeddings(cid, tenant, workspace, embedding) "
                "VALUES (%s, %s, %s, %s::vector) "
                "ON CONFLICT (cid) DO UPDATE SET embedding = EXCLUDED.embedding, "
                "tenant = EXCLUDED.tenant, workspace = EXCLUDED.workspace",
                (cid, tenant, workspace, emb),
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
        qvec = _vec_literal(self._embedder(query)) if query else None
        with self._connect() as conn:
            conn.autocommit = True
            self._prep(conn)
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
            nodes = self._hydrate(conn, [concept_id], tenant)
        for node in nodes:
            if node["cid"] == concept_id and node.get("workspace") == workspace:
                return node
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
        params = {
            "src": src_cid,
            "dst": dst_cid,
            "tenant": tenant,
            "ws": workspace,
            "kind": kind,
        }
        cypher = (
            f"SELECT * FROM cypher('{_GRAPH}', $$ "
            f"MATCH (a:Concept {{cid: $src}}), (b:Concept {{cid: $dst}}) "
            f"WHERE (a.tenant = $tenant OR a.tenant = '') "
            f"  AND (b.tenant = $tenant OR b.tenant = '') "
            f"  AND a.workspace = $ws AND b.workspace = $ws "
            f"MERGE (a)-[r:RELATES]->(b) SET r.kind = $kind "
            f"RETURN a.cid $$, %s) AS (a agtype)"
        )
        with self._connect() as conn:
            conn.autocommit = True
            self._prep(conn)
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
            f"MATCH (n:Concept {{cid: $cid}})-[:RELATES*1..{hops}]->(m:Concept) "
            f"WHERE (m.tenant = $tenant OR m.tenant = '') AND m.workspace = $ws "
            f"  AND m.cid <> $cid "
            f"RETURN {ret} $$, %s) AS ({', '.join(f'{c} agtype' for c in cols)})"
        )
        params = json.dumps({"cid": concept_id, "tenant": tenant, "ws": workspace})
        with self._connect() as conn:
            conn.autocommit = True
            self._prep(conn)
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
    def _to_result(node: dict[str, Any], *, score: float) -> OKFSearchResult:
        tenant = node.get("tenant") or None
        body = node.get("body") or ""
        return OKFSearchResult(
            concept_id=node["cid"],
            tenant_id=tenant,
            scope="global" if tenant is None else "tenant",
            title=node.get("title") or "",
            snippet=body[:200],
            citation_ref=node.get("citation_ref") or node["cid"],
            source_url=node.get("source_url"),
            source_type=node.get("type") or "manual",
            trust_level=node.get("trust_level") or "tenant_admin",
            review_status=node.get("review_status") or "approved",
            sensitivity=node.get("sensitivity") or "internal",
            injection_policy=node.get("injection_policy") or "sanitize",
            ttl_days=node.get("ttl_days"),
            stale=False,
            score=score,
        )
