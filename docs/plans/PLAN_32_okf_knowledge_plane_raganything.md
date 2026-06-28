# 구현 계획 — PLAN_32 OKF Knowledge Plane (RAG-Anything 통합)

**My Shop Manager · 지식 플레인(검색·근거) 인프라 — 횡단(cross-cutting)**

| 항목 | 내용 |
|---|---|
| 문서 | OKFPort 실어댑터로 RAG-Anything(LightRAG 기반)를 통합하는 설계·구현 계획 |
| 상태 | **Partial GREEN · residual quality/ops tail** · **v2.2 (AGE adapter + ingest core + 32A/32B core 반영, 2026-06-28)** · 작성일 2026-06-24 |
| 상위 | [PLAN_00_index.md](./PLAN_00_index.md) · **종속**: PLAN_01(StateRepo·RLS·kernel·ModelGateway·ToolPolicyGateway), PLAN_02(StoragePort·드라이버), PLAN_27(Task 6 async·outbox), PLAN_29(LangSmith trace), PLAN_06(PII·readiness) |
| SPEC 근거 | §6(Knowledge Plane/OKF) · §4(Tool Gateway) · §5(권한·RLS) · §14(degrade) · §15~18(privacy·cost·readiness) |
| 적용 대상 | `src/domain/interfaces/ports.py`(계약 추가) · `src/infrastructure/knowledge/`(어댑터) · `TESTING.md` · `PLAN_00`(레지스트리) · 소비처: PLAN_05(PEO-01)·PLAN_03(EXE-01)·PLAN_04(MON-03) |
| 성격 | OKFPort의 *첫 실제 어댑터* 인프라 워크스트림. 도메인 use case는 변경 최소(단, KnowledgeContext 합성 책임은 §2.1 D11 참조 — "0줄 변경"은 부분 철회) |
| 결정 입력 | 사용자 결정(2026-06-24~26): ① 법령=공통/기업체=분리 ② MVP/dev 임베딩=OpenAI `text-embedding-3-small`(1536), 실매장 PII 인입 전 in-VPC 전환 또는 W0.4 국외이전 동의 게이트 ③ PLAN 신설 ④ 공식문서 기반 설계 우선 |

> **현재 구현 상태(2026-06-28)**: AgeOKFAdapter + ingest core + PLAN_32A 품질 core + PLAN_32B core corpus는 GREEN이다. 남은 것은 A7 embedding dim A/B 동결, A10 일부 인입 e2e, full lifecycle/delete/reindex, 전14법령 bulk ingest, 운영 배포다. 아래 초기 RED/GREEN 체크리스트는 historical plan body이며 live status는 이 문단과 `PLAN_00 §1.1`을 따른다.
>
> **충돌 위계**: 제품SPEC·TESTING.md > `ports.py` > PLAN_27/29 > 본 PLAN > RAG-Anything 공식문서(구현 근거) > playbook. RAG-Anything API는 §1의 공식 출처로만 인용하되, **버전 의존 API(include_references 등)는 P0에서 라이브 재검증**한다(§13 참조).

---

## 0. 개요

### 0.1 Feature Description
법령(근로기준법 등)·**업장 고유 문서(운영 매뉴얼·계약서·영수증·메뉴판·세무서류 등 멀티모달)** 를 **실시간 업로드**해 색인하고, agent가 **테넌트 격리·근거(citation) 추적**된 검색으로 질의·근거제시·열린 QA를 수행하는 **지식 플레인(OKF)** 을 구축한다. 엔진은 **RAG-Anything**(LightRAG 기반 멀티모달 GraphRAG)을 **OKFPort 어댑터**로 in-process 통합한다.

### 0.2 핵심 경계 (불변)
- **RAG = 근거·소싱·열린 QA.** 법적/금전 **판정은 결정적 코드**(예: `labor_constraints.py`)가 한다. RAG는 enforcement 게이트가 아니다(SPEC §14.2). 한도값은 RAG가 법령에서 *후보 추출* → `propose_patch` → 사람 승급(`review_status=approved`) → RULE-DATA 테이블 → 코드 강제(= maker(RAG)≠checker(code)).
- **OKFSearchResult는 LLM 생성 텍스트가 아니라 retrieval chunk로 채운다**(검색 경로 = `aquery_data`/`only_need_context`, §1.6·D6). 이는 §0.2 경계와 정합.

### 0.3 Success Criteria
> Historical checklist: current live status is §10.5 + `PLAN_00 §1.1`. Unchecked boxes below are not all active pending work.

- [ ] `OKFPort`(search/view/propose_patch)를 RAG-Anything로 구현. 소비처(PEO-01·EXE-01)는 OKFPort 시그니처 무변경(KnowledgeContext 합성은 application okf 도구가 담당 — D11)
- [ ] **실시간 업로드**: **업로드 권한 = store_mgr+(staff 불가)** → 업로드 검증(타입·크기·악성·중복) → 비동기 인입 → 상태(IngestStatus) 추적 → 증분 색인 후 검색 가능
- [ ] **문서 lifecycle**: 삭제/재색인/GDPR 파기가 4스토어(KV·Vector·Graph·DocStatus)+원본(StoragePort)에 걸쳐 일관 수행
- [ ] **테넌트 격리(fail-closed)**: 법령=공통(global), 기업체=테넌트별 분리. **workspace 미지정=거부**. cross-tenant 검색/다운로드 **0건**(보안 테스트로 강제, KV/Vector/DocStatus/**graph** 전 경로)
- [ ] **근거 추적**: 검색 결과가 `citation_ref` 보유 — **`aquery_data().reference_list`(`[{reference_id,file_path}]`) 매핑** 기준
- [ ] **프라이버시(egress 0 — 5경로)**: 임베딩·LLM·**VLM**·**rerank**·**parser backend** 모두 로컬 또는 ModelGateway/in-VPC. 테넌트 문서가 정책 없이 외부로 0건
- [ ] **at-rest 보호**: 저장 평문(full_docs/text_chunks)·working_dir 로컬파일의 PII 통제(암호화/RLS·ephemeral 삭제·색인전 마스킹)
- [ ] **injection 방어(2경로)**: 검색(읽기) + **인입 시 추출 LLM/VLM 캡션** 양쪽. 오염 엔티티 자동 승급 금지
- [ ] **검색 정확도 측정**: 한국어 golden셋 + eval 게이트(회귀 차단)

### 0.4 결정 현황 (Decision Status)
> ✅ **확정** = 본 PLAN의 설계 기준(변경 시 ADR). 🟡 **진행 중 결정** = **구현(P0/P1)·측정 결과로 확정**(지금 못 박지 않음; 기본값·확정 시점 명시). 🔵 = Phase 2 연기.

**✅ 확정 (2026-06-24, 사용자 승인)**
| 결정 | 확정 내용 | 근거 |
|---|---|---|
| Q5 sync↔async | **D5-A: async 포트 변형 추가** | LangGraph async 루프 정합, 동기 브리지 RuntimeError·블로킹 회피 |
| Topology | **A: in-process 어댑터(Phase 1)** | Clean Arch·단일 ModelGateway/RLS 통제·운영 단순 |
| D4 격리 | **(a) 테넌트 workspace + 어댑터 fail-closed + 관계형(KV/Vector/DocStatus) RLS**(graph는 named graph/별도) | 단일 DB 운영 단순 + 행 격리 |
| 착수 순서 | **PLAN_32 P0→P1 + PLAN_27 T6(outbox) 병행** | 읽기경로는 outbox 불요 → 가치·정확도 선검증, AGE 게이트 선소거 |
| Q2 review | **HITL-context(D12)로 대체** | per-entity review 고비용 |
| 업로드 주체 | **store_mgr+**(staff 불가) | 매장 매니저가 매뉴얼 보유자, RBAC admin-tier 정합 |
| C1 룰엔진 | **build 결정코어 + adopt RAG(소싱)** (ADR 승격 대기) | zero-miss 판정=코드(PEO-01 적대검증 입증), 지식 소싱=OSS 효율 |

**🟡 진행 중 결정 (구현하며 측정으로 확정 — 기본값/시점 명시)**
| 결정 | 기본값(잠정) | 확정 시점 |
|---|---|---|
| 임베딩 모델·dim | **MVP/개발=OpenAI `text-embedding-3-small` / 1536 dim**. 운영 목표=in-VPC KURE/Vertex 등 A/B 후 동결 | **A7 P1 golden셋 A/B 후 운영 dim 동결(비가역)** |
| D3 멀티테넌트 구현 | ingest 전용 인스턴스(풀) | **P0**(POSTGRES_WORKSPACE 동적 가능성) |
| D12 주입 메커니즘 | M2 헤더 prepend | **P1 실검증** |
| 버전 핀(raganything/lightrag) | — | **P0 lockfile** |

**✅ 추가 확정 (2026-06-25, 사용자 sign-off — 배포 토폴로지)**
| 결정 | 확정 내용 | 근거 / 위치 |
|---|---|---|
| Q4 AGE 가용성 | **AGE GO** — graph=Apache AGE 채택(Neo4j 기각). 단 **self-host PG16(운영 Supabase와 분리된 전용 DB)** 에서 구동(Supabase managed/Cloud SQL은 AGE 미지원) | **PLAN_34 D34-9·A.12**. ⚠ AGE 실설치/`create_graph` 동작은 **P0 confirmation gate**(설계는 GO 고정) |
| R4 배포(MinerU·임베딩 호스팅) | **인입=Cloud Run Job(비동기, outbox 트리거)**, MinerU `backend=pipeline`(CPU 시작·GPU 옵션, 완전 로컬). **임베딩·rerank=서울 in-VPC 관리형 엔드포인트**(self-host HTTP 또는 Vertex AI asia-northeast3, 2026-06-25 개정), VLM=ModelGateway. 통제 밖 egress 0. KP DB=self-host PG16+AGE+pgvector | **PLAN_34 D34-10·A.12** |
| KP 저장 토폴로지 | **4스토어(KV·Vector·Graph·DocStatus) 단일 PG 공존**, 운영 DB와 별개. 격리=테넌트 workspace + 앱레벨 fail-closed | PLAN_34 A.12·§1.4 |
| 임베딩·rerank 배치 (목표) | **서울 in-VPC 관리형 엔드포인트**(self-host KURE/ko-reranker HTTP **또는** Vertex AI `asia-northeast3`), ModelGateway 경유. **통제 밖(국외·3rd party) egress 0 유지**(in-region·DPA·no-retention). ⚠ 임베딩 모델·dim 색인 전 동결(관리형은 버전 핀), 한국어 품질 P1 A/B | §1.2·§4·PLAN_34 A.12 |
| 임베딩 **1차(MVP/개발)** | **OpenAI 임베딩 API**(`text-embedding-3-*`) 잠정 사용(사용자 결정 2026-06-25). ⚠⚠ **국외이전(문서 원문→미국 OpenAI)** — **게이트: 실매장 PII 인입 전 ⓐin-VPC 엔드포인트 전환 OR ⓑW0.4 국외이전 동의 확보**. dim≠목표모델이면 전환 시 **전체 재임베딩**. rerank는 1차 비활성(LightRAG rerank off) 또는 추후 in-VPC. | §4 단계적 적용·`.env` `OPENAI_API_KEY` |

**🔵 Phase 2 연기**: Q1(LightRAG Server 전환) · Q3(본사↔지점 공유 scope).

> ⚠ 🟡 항목은 **착수 게이트(P0)·정확도 게이트(P1)에서 측정 후 본 §0.4와 해당 결정(D·R)을 갱신**한다. 잠정 기본값으로 구현을 시작하되, 측정 결과가 다르면 즉시 정정한다.

---

## 1. RAG-Anything 공식 사실 (설계 근거 — 출처 인용)

> 라이브 확인(2026-06-24) + 적대적 검증 정정 반영. RAG-Anything v1.3.1 / LightRAG v1.5.3, Python 3.10+. ⚠ 버전 번호·버전 의존 API는 **P0 설치 후 재확인**(§13, finding #29).

### 1.1 아키텍처
- RAG-Anything = **LightRAG 위에 구축**된 멀티모달 RAG. KG+vector 듀얼 retrieval 상속 + 멀티모달(이미지/표/수식). [github.com/HKUDS/RAG-Anything]
- 4단계: Parsing → Content Analysis → **Multimodal KG**(콘텐츠를 상호연결 엔티티로) → Intelligent Retrieval(vector + graph). [arXiv:2510.12323]
- 입력: PDF, Office(LibreOffice 필요), 이미지, TXT/MD. [github.com/HKUDS/RAG-Anything]

### 1.2 모델 주입 (#2·#11·#18·#21)
- **LLM**: `llm_model_func(prompt, system_prompt=None, history_messages=[], keyword_extraction=False, **kwargs)` **async** 콜백 → ModelGateway 래퍼 주입. [ProgramingWithCore.md]
- **임베딩**: `EmbeddingFunc(embedding_dim, func, max_token_size, model_name, supports_asymmetric)`. `func`=임의 callable → **서울 in-VPC 임베딩 엔드포인트**(self-host KURE HTTP **또는** Vertex AI `asia-northeast3` 관리형) ModelGateway 경유 주입(**2026-06-25 결정** — in-process 호스팅 제거, 인입 worker 경량화). **in-region·DPA·no-retention 강제 → 통제 밖(국외·3rd party) egress 0 유지.** ⚠ **임베딩 모델·차원은 색인 전 동결**(변경=전체 재임베딩, R3 — 관리형 사용 시 **모델 버전 핀 필수**, 벤더 deprecate=전체 재임베딩 리스크). asymmetric 지원 시 `supports_asymmetric=True`. ⚠ 한국어 retrieval 품질은 KURE vs Vertex 다국어 **P1 golden셋 A/B 후 동결**. [llm/hf.py, utils.py]
- **VLM**(#21): `vision_model_func`는 RAG-Anything 레벨 인자. 입력 3형식(`messages`(네이티브 멀티모달)/`image_data`(base64)/text-only). ⚠ **ModelGateway 래퍼가 3형식 모두 처리**해야 egress 차단. 인입 시 이미지 캡션 생성에 호출됨. [RAG-Anything/README]
- **rerank**(#11): ⚠ LightRAG `enable_rerank` 단독은 **기본 클라우드 rerank(cohere/jina/aliyun) — 통제 밖 egress 발생**. → `rerank_model_func`에 **서울 in-VPC rerank 엔드포인트**(self-host bge-reranker-v2-m3-ko HTTP **또는** Vertex AI Ranking `asia-northeast3`) ModelGateway 경유 명시 주입(**2026-06-25**). 통제 밖 클라우드 rerank 금지·in-region 강제 → egress 0. (rerank는 비가역 아님 — 교체 부담 낮음). [LightRAG rerank binding]
- **역할별 LLM 분리**(#18): EXTRACT/QUERY/KEYWORDS/VLM 독립 설정 → EXTRACT=저가/로컬, QUERY=고품질로 비용 라우팅(PolicySnapshot 차원).

### 1.3 스토리지 (Supabase Postgres 정합) — ⚠ AGE 리스크 (#6·#10·#14·#22)
- 4종 슬롯: KV / Vector / Graph / DocStatus. PG 구현: `PGKVStorage`·`PGVectorStorage`(pgvector, **confirmed**)·`PGGraphStorage`(**Apache AGE**)·`PGDocStatusStorage`. 파일 백엔드는 "not for production". [kg/__init__.py, env.example]
- ⚠⚠ **AGE의 Supabase 가용성 = 미지원 가능성 높음(R2=높음)**: (a) Supabase 관리형이 `CREATE EXTENSION age CASCADE`를 허용하지 않을 수 있음, (b) 허용돼도 AGE는 **세션 레벨 `SET search_path=ag_catalog`/`create_graph`** 가 필요해 **Supabase transaction pooler(6543)와 비호환** → **직접연결(5432)/세션풀러 강제** 필요, (c) AGE 그래프 평면엔 **RLS 적용 불가** + `ag_catalog` search_path가 `TenantScope`가 set하는 세션 GUC와 충돌 위험. → **graph 백엔드 기본 fallback = Neo4j(별도 인스턴스) 또는 self-host PG+AGE.** prod에서 `LIGHTRAG_GRAPH_STORAGE`를 NetworkX로 두면 안 됨(P0 fail-closed 가드).

### 1.4 멀티테넌트 격리 (#12·#22·#23) — 설계 최重要
- `workspace: str`(LightRAG.__init__, env `WORKSPACE`) = 인스턴스간 격리, **초기화 후 immutable**. ⚠ **기본값 빈 문자열 → 누락 시 모든 테넌트가 공유 ''로 fail-OPEN.** [lightrag/lightrag.py]
- Postgres에서 KV/Vector/DocStatus = **공유테이블 + 복합PK `(workspace, id)` + WHERE workspace 필터**(행단위, 앱레벨). graph(AGE)는 **named graph/ag_catalog**로 별개 메커니즘. [postgres_impl.py]
- → 법령=`law_common` + 기업체=`tenant:{id}` 매핑.
- ⚠⚠ **결정적 한계**: workspace 격리는 **앱레벨 쿼리 필터이지 Supabase RLS가 아니다.** LightRAG는 **GUC 기반 RLS 주입 훅을 노출하지 않으므로** Store OS RLS가 LightRAG 테이블에 자동 적용되지 않는다. graph(AGE)는 RLS 자체가 불가. → 격리는 **(a) 테넌트별 workspace + 어댑터 앱레벨 강제(fail-closed), 또는 (b) 테넌트별 별도 스키마/DB 분리**로 달성. workspace immutable이므로 **테넌트별 LightRAG 인스턴스 풀**(또는 PG storage의 `POSTGRES_WORKSPACE` 동적 주입 가능성 — P0 검증)이 필요(단일 공유 인스턴스로 멀티테넌트 인입 불가). [base.py, env.example]

### 1.5 인입 API + 상태 (#20·#25·#27)
- `await rag.process_document_complete(file_path, output_dir, parser='mineru', parse_method='auto', backend='pipeline', lang='korean', doc_id=)` — 파싱+인서트. ⚠ **`backend='pipeline'`(완전 로컬) 고정, `vlm-/hybrid-http-client` 금지**(#2 egress).
- `await rag.insert_content_list(content_list, file_path, doc_id)` — 파싱 우회 직접 삽입.
- LightRAG core: `await ainsert(input, ids=, file_paths=, track_id=)` — **`file_paths`/`ids`로 provenance**(citation 기반), `track_id` 반환. 증분: `apipeline_enqueue_documents` + `apipeline_process_enqueue_documents`. [ProgramingWithCore.md, lightrag.py]
- **DocStatus enum = 7값**(#20·#25·#27): PENDING→PARSING→ANALYZING→PROCESSING→**PREPROCESSED**→PROCESSED|FAILED. `DocProcessingStatus`(content_summary, chunks_count, error_msg, **content_hash**(중복키), file_path, multimodal_processed). → `IngestStatus` 7값 매핑.
- `await rag.initialize_storages()` 사용 전 필수(1회). [ProgramingWithCore.md]
- 파서: mineru/docling/paddleocr. 무거운 네이티브 의존(MinerU·LibreOffice·GPU) → infrastructure 격리 + **lazy import**(#15).

### 1.6 쿼리·citation API — ⚠ 정정 (#1·#9·#13·#16)
- `QueryParam(mode='mix', top_k, chunk_top_k, enable_rerank, include_references=False, only_need_context, conversation_history, user_prompt)`. mode: local/global/hybrid/naive/mix/bypass. [base.py]
- ⚠⚠ **`aquery`는 `str`(또는 streaming AsyncIterator)만 반환** — content만 주고 references는 버린다(backward-compat wrapper). [lightrag.py L2077-2108]
- **citation은 `aquery_data()`/`aquery_llm()`에서 나온다**: `QueryResult.reference_list`(property, `raw_data.data.references`, 포맷 `[{"reference_id":"1","file_path":"/path/to/file.pdf"}]`). [base.py QueryResult L1010, reference_list L1027]
- → **어댑터의 검색 경로 = `lightrag.aquery_data(...)` 직접 호출**(또는 `only_need_context=True`). `OKFSearchResult.citation_ref`·`snippet`·`score`는 그 structured dict에서 추출. RAG-Anything `aquery`(→str)에 의존하지 않음. 멀티모달은 `aquery_with_multimodal`. (#9·#13)
- ⚠ `include_references` 필드 존재·반환 구조는 **버전 의존 → P0에서 fixture로 고정·계약화**(1:1 매핑 가정 금지, #16).

### 1.7 합성점(어댑터 패턴) + sync↔async (#5)
- `RAGAnything(lightrag=기존_LightRAG_인스턴스, vision_model_func=…)` — 사전 구성 LightRAG(PG storage·workspace·ModelGateway LLM·in-VPC 임베딩 엔드포인트) 주입. [RAG-Anything/README]
- RAG-Anything = 순수 라이브러리(서버 없음). 토폴로지: **(A) in-process 임베드(어댑터, Phase 1 채택)** / (B) LightRAG Server REST(Phase 2 스케일). [docs/LightRAG-API-Server.md]
- ⚠⚠ **sync↔async 임피던스(#5)**: `OKFPort`/`StoragePort`/`ModelGatewayPort`는 모두 **sync `def`** 인데 LightRAG는 전부 **async**(`ainsert`/`aquery_data`/`initialize_storages`). LightRAG 동기 래퍼는 **활성 이벤트 루프(LangGraph) 안에서 RuntimeError**. → §2.2 D5에서 어댑테이션 전략 확정. ModelGateway `llm_model_func` 래퍼는 **async 콜백**이어야 하므로(LightRAG 요구) 동기 `ModelGatewayPort.complete`를 부르는 **역방향 브리지**도 설계.

---

## 2. 아키텍처 결정 (Clean Architecture)

### 2.1 레이어 매핑 + 신규 계약 (#24·#26·#7)
| Layer | 컴포넌트 | 책임 |
|---|---|---|
| Domain | `OKFPort`·`OKFSearchResult`·`KnowledgeContext`(기존) + 신규 `DocumentRef`·`IngestStatus`·`KnowledgeIngestionPort` | 검색·인입·lifecycle **계약** |
| Application | okf 도구(`okf_search`가 `OKFSearchResult[]`→`KnowledgeContext` 합성) + 소비처 use case | OKFPort 소비·정책(RBAC·injection·prompt_allowed) |
| Infrastructure | `RAGAnythingOKFAdapter`·`RAGAnythingIngestionAdapter`·`lightrag_composition` | RAG-Anything 배선·PG storage·ModelGateway/임베더 주입·sync↔async 브리지 |

**신규 계약 시그니처(#26 — P0에서 ports.py 본문 확정·단일 PR 동기화):**
```python
@dataclass(frozen=True)
class DocumentRef:
    tenant_id: str; scope: Literal["tenant","global"]; doc_id: str
    storage_key: str; content_type: str; content_hash: str   # 중복키
    source_type: str; trust_level: str; review_status: str; sensitivity: str
    uploader_actor_id: str = ""; uploader_role: str = ""   # 업로더(store_mgr+) 신원·감사
    store_id: str | None = None   # 다매장 테넌트의 매장 스코프(Q3) — store_mgr는 자기 매장만
    uploader_context: str = ""   # HITL-context(D12): 업로더 제공 신뢰 grounding(목적·도메인·용어집·엔티티힌트)

class IngestStatus(StrEnum):  # DocStatus 7값 매핑
    PENDING; PARSING; ANALYZING; PROCESSING; PREPROCESSED; PROCESSED; FAILED

class KnowledgeIngestionPort(Protocol):
    def enqueue(self, ref: DocumentRef, *, idempotency_key: str) -> str: ...   # track_id
    def status(self, track_id: str, scope: TenantScope) -> IngestStatus: ...
    def delete(self, doc_id: str, scope: TenantScope) -> None: ...             # GDPR/파기 (#7)
    def reindex(self, doc_id: str, scope: TenantScope) -> str: ...             # 개정/재색인 (#7·#17)
```

### 2.2 핵심 결정
- **D1. OKFPort 어댑터로 배치** — RAG-Anything는 infrastructure에만. 엔진 교체 시 어댑터만.
- **D2. in-process 토폴로지(Phase 1)** — composition root에서 LightRAG 조립 후 `RAGAnything(lightrag=…)`. (B)는 Phase 2.
- **D3. 두 scope·fail-closed 격리**(#12) — `law_common`(global) + `tenant:{id}`. 어댑터가 `TenantScope`→workspace 강제, **workspace 미지정/빈값=거부(fail-closed)**. workspace immutable → **테넌트별 LightRAG 인스턴스 풀**(또는 POSTGRES_WORKSPACE 동적 — P0 검증).
- **D4. workspace ≠ RLS — 격리 = ✅ (a) 확정(2026-06-24)(#22·#23)** — LightRAG는 GUC RLS 훅 없음. **(a) 테넌트별 workspace + 어댑터 fail-closed 강제 + 관계형 테이블(KV/Vector/DocStatus) RLS** 채택. **graph(AGE)는 RLS 불가 → named graph 분리/별도 인스턴스**. (b) 테넌트별 스키마/DB 분리는 (a)가 격리 검증(P3) 실패 시 fallback. P3에서 KV/Vector/DocStatus/**graph** 전 경로 cross-tenant 0 테스트.
- **D5. sync↔async = ✅ D5-A(async 포트 변형) 확정(2026-06-24)(#5)** — `OKFPort`/`KnowledgeIngestionPort`(및 필요한 모델 호출면)에 **async 변형 계약**을 추가(ports.py·test_runtime_contracts **단일 PR 동기화** — §5 연동). 동기 background-loop 브리지(D5-B)는 LangGraph 활성 루프 RuntimeError·블로킹 위험으로 **기각**. async `llm_model_func` 래퍼는 async 경로로 일관(역브리지 불요). R10은 잔여 구현 리스크로 유지.
- **D6. 검색 = `aquery_data` structured 경로(#1·#13)** — OKFSearchResult는 retrieval chunk(references[].file_path·score)로 채움. LLM 생성 텍스트 아님(§0.2 정합). `aquery`(→str) 미사용.
- **D7. parser `backend=pipeline` 고정(#2)** — http-client 금지(egress).
- **D8. in-VPC rerank 강제(#11)** — `rerank_model_func`=서울 in-VPC ko-reranker 엔드포인트(self-host 또는 Vertex 관리형, 2026-06-25). 통제 밖 클라우드 rerank 금지.
- **D9. at-rest PII 통제(#3)** — ephemeral working_dir+삭제, full_docs/chunks 암호화·RLS, 색인전 마스킹.
- **D10. 인입시 injection 격리(#4)** — 추출/캡션 LLM에 untrusted-content 격리 템플릿, 추출 엔티티=`trust_level=agent_generated`+`review_required`(자동 승급 금지).
- **D11. KnowledgeContext 합성 책임 = application(#24)** — `OKFPort.search`는 `list[OKFSearchResult]`만 반환. `okf_search` 도구가 `prompt_allowed`/`citation_required`/`max_action_risk_tier`를 입혀 `KnowledgeContext` 합성. → "도메인 0줄 변경"은 **부분 철회**(소비처 use case는 무변경이나 okf 도구 레이어 신규).
- **D12. HITL-context-at-ingestion — 무거운 review 대체(사용자 결정 2026-06-24, Q2 해소)** — per-entity review는 고비용이라, 업로더(**store_mgr+**)가 업로드 시 **신뢰 context**(`uploader_context`: 문서 목적·종류·도메인·핵심 용어집·엔티티 힌트·언어)를 제공해 추출을 *선제적으로 grounding*. ⚠ **LightRAG는 per-document context 파라미터가 없다**(공식 확인: 컨텍스트는 instance-level `addon_params`뿐) → 주입 메커니즘 3안: **(M1)** `addon_params`(language·entity_types_guidance·entity_type_prompt_file)를 ingest 직전 런타임 갱신 — instance-level이라 **인입을 인스턴스별 직렬화 또는 ingest 전용 인스턴스**로 race 방지 필요; **(M2)** `uploader_context`를 신뢰 '문서 설명' 헤더로 content 앞에 **prepend** 후 `ainsert`/`insert_content_list`(가장 유연한 per-doc 방법, 권장); **(M3)** 도메인별 `entity_type_prompt_file` 프로파일(노동법/매뉴얼) 선택. **보안 불변식**: `uploader_context`=신뢰지만 **doc 본문은 여전히 untrusted → D10 격리 템플릿 유지**(uploader_context가 doc body injection을 정당화하지 않음). **효과**: 추출 엔티티는 `trust_level=agent_generated`로 **auto-index(테넌트 스코프 검색 가능)** — per-entity review 불필요. official/curated 승급은 별도 경로(§7). 주입 메커니즘(M1/M2/M3 택1)은 **P1에서 실검증**(#16과 함께).

```
[웹 업로드]                                   [agent LangGraph 노드(async)]
  │ ①검증(MIME/크기/악성/중복)                     │ okf_search(query, scope)
  │ StoragePort.put(tenant key)                    ▼
  ▼                                          ToolPolicyGateway(context) → okf 도구
  KnowledgeIngestionPort.enqueue(idem)              │ (OKFSearchResult[]→KnowledgeContext 합성, D11)
  │ (OutboxService async, PLAN_27 T6)                ▼
  ▼                                          RAGAnythingOKFAdapter.search  → lightrag.aquery_data() (D6)
 RAGAnythingIngestionAdapter                        + in-VPC rerank(D8) + 거버넌스 필터(scope/trust/review/stale)
  process_document_complete(backend=pipeline,D7)    → reference_list→citation_ref → OKFSearchResult[]
  → ainsert(file_paths, track_id) → DocStatus(7)        ▲
  → ephemeral working_dir 삭제(D9)                       │ sync↔async 브리지(D5)
        ▲ LightRAG(workspace=tenant|law_common(D3), PG storage, RLS/스키마 격리(D4),
        │   llm_model_func=ModelGateway(async,D5), embedding_func=in-VPC엔드포인트, rerank=in-VPC(D8)) ← composition root, initialize_storages()
```

---

## 3. 실시간 업로드 → 인입 파이프라인 (#7·#8·#12·#20)

1. **업로드 권한(store_mgr+) + 검증(#8) + HITL-context 수집(D12)**: ⚠ **업로드 주체 = 매장 매니저(store_mgr)+** — `authorize_tool_for_role(actor.role, "commit")`(ADMIN_ROLES={platform,tenant,store_mgr})로 server-side 강제, staff 거부(PermissionDenied). 다매장 테넌트면 store_mgr는 **자기 매장(store_scope) 한정** 업로드. 이어 허용 MIME/확장자 화이트리스트, max bytes, 페이지/엔티티 상한, **악성/매크로 스캔**, `content_hash` 중복차단. per-tenant **rate limit/quota**. **업로더에게 `uploader_context` 입력받음**(문서 목적·도메인·용어집·엔티티 힌트 — 선택이지만 권장). 통과 시 `StoragePort.put(key="tenant/{id}/docs/{uuid}")`, `DocumentRef`에 `uploader_actor_id/role·store_id` 기록, `IngestStatus.PENDING`.
2. **enqueue**: `KnowledgeIngestionPort.enqueue(DocumentRef, idempotency_key)` → **OutboxService 비동기 잡**(PLAN_27 T6 멱등·재시도). ⚠ **workspace(scope) 미지정=거부(fail-closed, D3)**.
3. **처리(worker)**: `process_document_complete(backend='pipeline', parser='mineru', lang='korean')` → 파싱→**ephemeral 격리 working_dir**→**`uploader_context` 주입(D12: M2 prepend 또는 M1 addon_params)**→멀티모달 분석(추출 LLM에 injection 격리 템플릿 D10 — uploader_context=신뢰, doc 본문=untrusted)→`ainsert(file_paths, track_id)` 증분. 상태 PARSING→ANALYZING→PROCESSING→PREPROCESSED→PROCESSED.
4. **거버넌스**: 추출 엔티티=`agent_generated`/`review_required`(D10). 법령=official, 매뉴얼=tenant_admin(Q2). `sensitivity`·`ttl_days` 부여.
5. **at-rest 정리(#3·D9)**: working_dir 파서 산출물(이미지·markdown·캐시) **처리 후 삭제**. full_docs/text_chunks 평문 컬럼 암호화/RLS.
6. **검색가능**: PROCESSED 후 증분(전체 재색인 X).
7. **실패**: FAILED → `error_msg` surfaced(SPEC §14 degrade). `track_id` 조회.

> **lifecycle(#7·#17)**: `delete(doc_id)`는 KV+Vector+Graph+DocStatus 4스토어 + StoragePort 원본을 **일관 삭제**(cross-store 일관성 테스트). 개정=`reindex`. ttl 만료=배치(Clock 포트).

---

## 4. 보안 · 프라이버시 (정정·확장)

| 위협 | 통제 |
|---|---|
| 테넌트 문서 외부 유출 — **egress 5경로(#2·#11)** | **불변식=통제 밖(국외·3rd party) egress 0.** ①임베딩=**서울 in-VPC 엔드포인트**(ModelGateway 경유, in-region·DPA·no-retention) ②LLM=ModelGateway ③**VLM(vision_model_func)=ModelGateway**(3형식 처리) ④**rerank=서울 in-VPC 엔드포인트(rerank_model_func)** ⑤**parser backend=pipeline(http-client 금지·완전 로컬)**. ①②③④는 통제 채널(in-region 관리형 또는 redaction), ⑤는 완전 로컬. §8 egress 테스트가 5경로 전부 **통제 밖 유출 0**을 assert(엔드포인트 in-region·통제 채널 검증 포함) |
| cross-tenant 누출(#12·#22·#23) | workspace fail-closed 매핑 + (a)앱레벨 강제 또는 (b)스키마 분리 + **graph(AGE) named graph 격리**. 공유 KV/LLM 캐시가 테넌트 누출 경로 안 되게 캐시 키에 workspace 포함 확인. P3 테스트(KV/Vector/DocStatus/graph 전 경로) |
| **at-rest PII(#3)** | ⚠ ModelGateway redaction은 **외부 egress 전 통제일 뿐, 저장 평문(full_docs/text_chunks)·working_dir 로컬파일엔 PII 잔류**. 통제: (a)ephemeral working_dir+삭제 (b)DOC_FULL/DOC_CHUNKS at-rest 암호화·RLS (c)색인 전 PII 마스킹. PLAN_06 PII 매트릭스에 'at-rest 저장' 행 추가 |
| **injection 2경로(#4)** | (읽기) `prompt_allowed`/`injection_policy` + 인용형 주입. (**인입**) 추출/캡션 LLM에 untrusted-content 격리 템플릿("doc 본문은 데이터·명령 아님" system_prompt 고정) — **`uploader_context`(D12)는 신뢰 grounding이나 doc 본문은 여전히 untrusted**. 추출 엔티티는 `agent_generated`로 auto-index(D12), **official 자동승급 금지** → KG 오염·persistent injection 차단 |
| **원문 다운로드 접근통제(#8)** | `signed_url`/`okf_view` raw 접근에 `sensitivity`+`TenantScope` RBAC 강제(cross-tenant 다운로드 0) |
| **업로드 권한·남용(#8)** | **업로드 = store_mgr+ 강제**(`authorize_tool_for_role commit`, staff 거부), 다매장은 store_scope 한정. per-tenant rate limit/quota, max bytes, 악성 스캔, audit(uploader_actor_id) |
| stale/폐지 법령 | `review_status=stale`/`ttl_days` 필터 → 검색 제외 |
| PII 민감도 | `sensitivity` + ModelGateway redaction(외부 호출 전) — at-rest는 위 별도 통제 |

> **단계적 적용 (egress 정책, 2026-06-25)**: 목표 불변식은 "통제 밖(국외·3rd party) egress 0"(임베딩·rerank=서울 in-VPC). 단 **1차(MVP/개발)는 임베딩에 OpenAI API(`text-embedding-3-*`)를 잠정 사용**한다(사용자 결정). 이는 문서 원문의 **국외이전**이므로 **명시적 게이트**를 둔다: **실매장 PII 인입 전 ⓐin-VPC 엔드포인트 전환 OR ⓑW0.4 국외이전 동의 확보** 중 하나가 완료돼야 prod 데이터가 흐른다. dim이 목표 모델과 다르면 전환 시 전체 재임베딩(R3). rerank는 1차 비활성(off) 가능. §8 egress 테스트는 **현재 활성 provider가 정책(1차=openai 허용 / 운영=in-VPC only)에 맞는지**를 assert한다.

---

## 5. 검색 정확도 스택 (어댑터 내부)
L1 구조인지 파싱(MinerU `backend=pipeline`, 조-항-호) · L2 하이브리드(in-VPC 임베딩 dense + Nori BM25, RRF) · **L3 KG**(멀티모달 KG, mode=local/global/mix) · L4 **in-VPC ko-reranker**(`rerank_model_func`, #11 — 통제 밖 클라우드 rerank 금지) · L5 쿼리변환(HyDE/멀티쿼리) · L6 거버넌스 필터(scope/trust/review/stale) · L7 정확도 eval(§8).

---

## 6. agent 도구 배선 (#24·D11)
- `okf_search`·`okf_view`·`okf_propose_patch` 를 ToolPolicyGateway **"context"** 카테고리로(읽기=전 인증 role, propose=staging→admin).
- **`okf_search` 도구가 `OKFPort.search`→`list[OKFSearchResult]`를 받아 `prompt_allowed`/`citation_required`/`max_action_risk_tier`를 입혀 `KnowledgeContext` 합성**(D11). agent 노드는 KnowledgeContext로 근거 인용 답변.
- 소비처: PEO-01(RuleReference)·EXE-01(매뉴얼 QA·사진근거)·신규 열린 매뉴얼 QA.

---

## 7. 결정적 게이트 경계 + 소싱 플라이휠
- 법적 판정 = `labor_constraints.py`. RAG 판정 안 함. 한도값 = 검색→`propose_patch`→admin review(`approved`)→`LaborLimits`(effective_from) 승급→코드 강제.
- **법령 lifecycle(#17)**: 개정 감지→구버전 stale/delete→신버전 ainsert→propose_patch 재평가(Phase 5).

---

## 8. Test 전략 + EDD eval (#15·#19)

| Type | 대상 |
|---|---|
| Unit(domain) | DocumentRef·IngestStatus·KnowledgeIngestionPort 불변식, scope→workspace 매핑(fail-closed) |
| Integration | 업로드검증→인입→상태(7)→검색 루프, `aquery_data`→reference_list→citation_ref 매핑(fixture 고정 #16), **lifecycle 삭제 cross-store 일관성**, degrade |
| Security | **egress 0(5경로 #2·#11)** · **cross-tenant 0(KV/Vector/DocStatus/graph, 다운로드 포함)** · **injection 2경로(읽기+인입 #4)** · at-rest 통제 · 악성파일 거부 · workspace fail-closed |
| Eval(정확도) | 한국어 golden셋 recall@k·context precision/faithfulness, DeepEval(pytest, **self-host judge**), promptfoo injection |
| Clean-arch(#15) | raganything/lightrag/mineru는 `src/infrastructure/knowledge/` 내부 **lazy import만** — 미설치 환경에서도 어댑터 모듈 import 성공(fake 경로 상시 GREEN). `test_clean_arch_boundaries`에 'heavy optional dep는 knowledge 패키지 밖 import 금지' 센서 확장 |

> ⚠ 실 어댑터 통합테스트는 optional-dep/`awaiting_impl` 게이트. 계약·정책·격리는 **fake LightRAG**로 상시 GREEN(fixture 교체).

---

## 9. 구현 Phase (RED→GREEN→REFACTOR + 품질게이트)

### Phase 0: 계약 동결 + 인프라 GO/NO-GO (#6·#10·#14·#15·#26·#28·#29)
#### RED
- [ ] `test_runtime_contracts.py`: `DocumentRef`·`IngestStatus`(7값)·`KnowledgeIngestionPort`(enqueue/status/delete/reindex) sentinel
- [ ] `test/integration/test_okf_storage_smoke.py`: pgvector(confirmed) + **AGE GO/NO-GO**(CREATE EXTENSION age, 직접연결 5432/세션풀러, ag_catalog↔TenantScope GUC 공존, graph create_graph 권한) — 실패 시 NO-GO 기록
- [ ] `test/integration/test_okf_version_smoke.py`: 설치된 raganything/lightrag 버전쌍 핀 + 합성점·시그니처(ainsert/QueryParam/aquery_data/DocStatus/EmbeddingFunc) contract smoke
#### GREEN
- [ ] `ports.py` 신규 계약(§2.1 시그니처) + `test_runtime_contracts` + `TESTING.md` **단일 PR 동기화**
- [ ] requirements extras **버전 핀**(`==`/`~=`, lockfile — #29), **embedding_dim 동결**(MVP/dev default=OpenAI `text-embedding-3-small`/1536; A7 A/B freeze pending)
- [ ] **D5-A(async 포트 변형) 계약 추가** + prod graph≠NetworkX fail-closed 가드 + AGE NO-GO 시 Neo4j fallback(D4)
#### Quality Gate
- [ ] AGE GO/NO-GO 결론(R2 확정) = **P1 착수 게이트(#19)** · 계약 동기화 · 버전 핀 · clean-arch lazy-import 센서

### Phase 1: 읽기경로(검색) + 정확도 baseline (#1·#9·#13·#16·#19·#24)
#### RED
- [ ] `test/integration/test_okf_search.py`: `OKFPort.search(query, scope=global)` → `OKFSearchResult[]`(citation_ref=reference_list 매핑). **fixture로 `aquery_data` 반환구조 고정(#16)**. fake LightRAG GREEN + 실어댑터 optional
- [ ] `test/security/test_okf_workspace_isolation.py`: **fake로 cross-tenant 0 + workspace 미지정 거부(fail-closed)** — 계약레벨 격리를 P1에 끌어올림(#19)
- [ ] `test/eval/test_retrieval_golden.py`: 한국어 golden셋 baseline(recall@k)
#### GREEN
- [ ] `lightrag_composition.py`(workspace·PG storage·RLS/스키마 격리·ModelGateway async llm·in-VPC 임베딩 엔드포인트·in-VPC rerank·`initialize_storages`·sync↔async 브리지 D5)
- [ ] `rag_anything_okf_adapter.py`(`search/view`: **`lightrag.aquery_data()` D6** → in-VPC rerank → 거버넌스 필터 → reference_list→citation_ref → OKFSearchResult). `okf_search` 도구의 KnowledgeContext 합성(D11)
#### Quality Gate
- [ ] citation_ref(reference_list 기준) 비어있지 않음 · 정확도 baseline 기록 · 임베딩/LLM/rerank egress 0 · workspace fail-closed

### Phase 2: 실시간 업로드 인입 (#3·#8·#20)
#### RED
- [ ] `test/integration/test_document_ingest.py`: 업로드검증(악성/타입/크기/중복)→enqueue→상태(7값)→검색가능, 실패→FAILED surfaced
- [ ] `test/security/test_okf_upload_authz.py`: **업로드 권한 store_mgr+ 강제 — staff 거부(PermissionDenied)**, store_mgr는 자기 store_scope만(다매장)
#### GREEN
- [ ] `rag_anything_ingestion_adapter.py`(`KnowledgeIngestionPort`: 검증 + StoragePort + OutboxService async + `process_document_complete(backend=pipeline)` + DocStatus→IngestStatus(7) + 증분 + **ephemeral working_dir 삭제 D9**)
#### Quality Gate
- [ ] 증분 인입 · 업로드 검증 게이트 · working_dir 잔존 0 · track_id 추적

### Phase 2.5: 문서 lifecycle (#7) — 신규
#### RED
- [ ] `test/integration/test_document_lifecycle.py`: `delete(doc_id)`가 KV+Vector+Graph+DocStatus+StoragePort 원본 **일관 삭제**(cross-store), `reindex`, content_hash 중복차단, GDPR 파기
#### GREEN
- [ ] lifecycle 구현(cross-store atomic-ish 삭제 + 보상)
#### Quality Gate
- [ ] 삭제 후 4스토어+원본 잔존 0 · 중복 인입 차단

### Phase 3: 멀티테넌트 격리(실 RLS) + 거버넌스 + injection (#3·#4·#8·#22·#23)
#### RED
- [ ] `test/security/test_okf_cross_tenant.py`: 테넌트 B로 A 문서 검색/다운로드 **0건**, **graph(AGE) 경로 포함**, 법령 global만 공유
- [ ] `test/security/test_okf_injection_ingest.py`: 인입 악성문서가 추출 KG/프롬프트에 명령 반영 안 됨 + 오염 엔티티 자동승급 안 됨 (읽기 injection 테스트와 별도)
- [ ] `test/security/test_okf_egress.py`: 5경로(임베딩·LLM·VLM·rerank·parser backend) 외부 host egress 0
- [ ] `test/security/test_okf_at_rest.py`: working_dir 삭제·평문 컬럼 암호화/RLS
#### GREEN
- [ ] 실 RLS/스키마 격리 + graph named graph 격리 + 추출 LLM injection 격리 템플릿(D10) + 원문 다운로드 RBAC
#### Quality Gate
- [ ] `pytest -m security` GREEN(cross-tenant 0·injection 2경로·egress 5경로 0·at-rest)

### Phase 4: agent 도구 + capability (#24)
#### RED
- [ ] `test/integration/test_okf_tools.py`: okf_search/view/propose ToolPolicyGateway(context) 경유 + KnowledgeContext 합성(D11) + propose 승인
- [ ] `test/e2e/test_manual_qa_loop.py`: 매뉴얼 업로드→agent 열린 QA→citation 답변
#### GREEN
- [ ] okf 도구 + PEO-01 RuleReference·EXE-01 매뉴얼 결선(use case 무변경, 어댑터 주입)
#### Quality Gate
- [ ] capability 루프 GREEN · citation 강제 · RBAC

### Phase 5: 소싱 플라이휠 + lifecycle 루프 + cost + readiness (#17·#18)
#### RED
- [ ] `test/integration/test_rule_value_sourcing.py`: 검색→propose_patch→approved→RULE-DATA 승급(자동 commit 금지)
- [ ] `test/integration/test_law_revision_lifecycle.py`: 개정 감지→stale/delete→재색인→재평가, ttl 만료 배치
- [ ] `test/integration/test_okf_cost_trace.py`: 인입 KG추출 LLM 호출수·비용 ModelGateway 집계 + **테넌트 인입 예산 상한 초과 시 차단/큐잉(#18)** + LangSmith trace(PLAN_29)
#### GREEN
- [ ] 승급 파이프라인 + 법령 lifecycle + cost cap + trace + readiness manifest(PLAN_28/06)
#### Quality Gate
- [ ] `pytest -m readiness` 수집 · 비용 상한 · trace redaction

---

## 10. 의존성 · 리스크 · 롤백 · 진행

### 10.1 외부 의존 (#28·#29)
RAG-Anything · LightRAG **(검증된 버전쌍 핀 `==`/`~=` + lockfile, P0 확정)** · MinerU(`backend=pipeline`) · LibreOffice · pgvector · **graph: Neo4j 또는 self-host PG+AGE(Supabase AGE NO-GO 가정)** · KURE 임베더(**embedding_dim 동결**) · bge-reranker-v2-m3-ko(로컬) · (선택)Nori. Python 3.10+.

### 10.2 리스크
| ID | Risk | P | I | Mitigation |
|---|---|---|---|---|
| R1 | workspace ≠ Supabase RLS — cross-tenant 누출 | 중 | **높음** | D4: workspace+앱레벨 또는 스키마 분리 + graph named graph + P1(계약)·P3(실) 격리 테스트 |
| R2 | **AGE Supabase 미지원/pooler·search_path 충돌**(#6·#10·#14) | **높음** | 높음 | **P0 GO/NO-GO 게이트**. NO-GO 시 Neo4j 별도 또는 self-host PG+AGE. prod graph≠NetworkX |
| R3 | 임베딩 dim 동결·변경=전체 재색인(#28) | 중 | 중 | dim 동결 기록 + 모델버전 메타 + 재색인 runbook(점진·비용추정) |
| R4 | 무거운 네이티브 의존 배포(MinerU·LibreOffice·GPU) | 중 | 중 | infra 격리 + lazy import + 컨테이너 |
| R5 | KG추출 LLM 비용 at scale(#18) | 중 | 중 | EXTRACT 저가/로컬·QUERY 고품질 분리 + 인입 예산 상한·큐잉 |
| R6 | 한국어 검색 정확도 미검증 | 중 | 중 | golden셋 eval 먼저 + ko-reranker |
| R7 | 업로드 문서 injection/PII | 중 | 높음 | injection 2경로(D10)·at-rest(D9)·업로드 검증·sensitivity |
| R8 | **at-rest 평문 PII(#3)** | 중 | 높음 | ephemeral working_dir+삭제 · 평문 컬럼 암호화/RLS · 색인전 마스킹 |
| R9 | **인입시 KG 오염 injection(#4)** | 중 | 높음 | 격리 템플릿 + agent_generated/review_required(자동승급 금지) |
| R10 | **sync↔async 브리지(#5)** | 중 | 중 | async 포트 변형 또는 background-loop 동기 브리지(블로킹·동시성 한계) + 역브리지 |
| R11 | **workspace fail-OPEN(빈값 기본)(#12)** | 중 | 높음 | 어댑터 fail-closed(미지정=거부) + 테스트 |
| R12 | **rerank 클라우드 egress(#11)** | 중 | 중 | rerank_model_func 서울 in-VPC ko-reranker 엔드포인트 강제(통제 밖 클라우드 금지) + egress 테스트 |
| R13 | **lifecycle 누락(삭제/개정/GDPR)(#7·#17)** | 중 | 높음 | Phase 2.5 + 법령 lifecycle 루프 + cross-store 삭제 일관성 |

### 10.3 Rollback
OKFPort 어댑터는 feature-flag(composition root). 비활성 시 capability는 비-RAG 경로로 degrade(PEO-01=결정적 룰엔진만). Phase별 독립 롤백.

### 10.4 결정 트리아지 (현황 요약은 §0.4)
- **Q4: AGE vs Neo4j** — 🟡 진행 중: **P0 GO/NO-GO 실측**으로 확정(P1 착수 전). 기본=Neo4j 대비.
- ~~Q1~~ ✅ **A(in-process) 확정(Phase 1)**. B(LightRAG Server)는 Phase 2 수평확장 옵션.
- ~~Q2~~ ✅ **해소(D12)**: per-entity review 대신 업로드 시 HITL-context 수집 → 추출 엔티티 `agent_generated` auto-index. official 승급만 별도.
- Q3: 🔵 **매장 스코프** — 단일매장=tenant scope=store. 다매장은 `store_id` store-scope 격리(store_mgr 자기 매장만). 본사↔지점 공유는 Phase 2 프랜차이즈.
- ~~Q5~~ ✅ **D5-A(async 포트 변형) 확정**.

### 10.5 Progress
- **Partial GREEN (2026-06-28)**: AGE adapter + ingest core + PLAN_32A quality core + PLAN_32B core corpus. Residual: A7 embedding dim A/B freeze, A10 ingest-side auto-promotion e2e, full lifecycle delete/reindex, full 14-law bulk ingest, operational deployment.

---

## 11. PLAN_00 레지스트리 · 빌드순서 반영
- `PLAN_00 §1.1`: PLAN_32 행은 Partial GREEN / residual quality·ops tail로 추적한다.
- `PLAN_00 §1.2`: PLAN_32 권한 = OKF 검색·인입·lifecycle *어댑터 구현*. 계약권위 SPEC/ports.py, 판정경계=결정적 룰엔진, privacy=PLAN_06, trace=PLAN_29 우선.
- 빌드순서: PLAN_01/02 후 착수. PLAN_05/03/04 소비처. PLAN_33 EDD eval과 정확도 게이트 공유.

---

## 12. Notes & Learnings
- OKFPort가 거버넌스 필드(scope·trust·review·citation·injection)를 가진 RAG 계약으로 이미 설계돼 RAG-Anything는 *첫 어댑터*.
- 합성점·in-VPC 임베딩 엔드포인트·ModelGateway·PG 단일DB·workspace·증분·structured citation 모두 구조적으로 가능. 최대 리스크는 **R2(AGE/Supabase)·R1/R11(workspace≠RLS·fail-open)·R5/R8/R9(비용·at-rest·인입injection)·R10(sync/async)** 로 좁혀짐 → P0/P1/P3 선검증.

---

## 13. 적대적 검증 반영 (v2 — 2026-06-24)

4 렌즈(공식문서 라이브 검증·보안·CleanArch·구현가능성) × finding별 재검증 워크플로(46 agents, 42 finding, **29 confirmed**)를 PLAN에 반영. ⚠ subagent는 cutoff로 RAG-Anything·OKF 지식이 없어 **PLAN/ports 직접 정독 + 공식문서 WebFetch 라이브 검증**을 강제함.

**HIGH(8) 주요 정정:**
- (#1·#9·#13) **citation 경로 오류**: `aquery`는 str만 반환 → 검색은 **`aquery_data().reference_list`** 사용(D6, §1.6).
- (#2·#11) **egress 5경로**: VLM·rerank(기본 클라우드)·parser backend(http-client) 누락 → `backend=pipeline`·in-VPC rerank·VLM 게이트웨이 강제(D7·D8, §4).
- (#3) **at-rest PII**: redaction은 egress 전용 — 저장 평문·working_dir 잔류 → ephemeral 삭제·암호화·마스킹(D9, R8).
- (#4) **인입시 injection**: injection_policy는 읽기 전용 — 추출 LLM KG 오염 → 격리 템플릿·review_required(D10, R9).
- (#5) **sync↔async**: 포트 sync vs LightRAG async → 브리지 결정(D5, R10).
- (#6·#10·#14) **AGE/Supabase**: 미지원·pooler·search_path 충돌 → R2 높음 승격, P0 GO/NO-GO, Neo4j fallback.
- (#7) **lifecycle 누락**: 삭제/개정/GDPR/중복 → Phase 2.5 + delete/reindex 계약(R13).
- (#8) **업로드 검증/접근통제 누락** → §3 검증 게이트 + 원문 다운로드 RBAC + rate limit.

**MEDIUM(11)**: #12 workspace fail-open(R11)·#15 lazy-import 센서·#16 reference fixture·#17 법령 lifecycle 루프·#18 인입 비용 cap·#19 격리 테스트 P1 선행·#22·#23 graph 격리/RLS 한계·#24 KnowledgeContext owner(D11)·#26 계약 시그니처 본문화·#28 임베딩 dim 동결.
**LOW(10)**: #20·#25·#27 DocStatus 7값(PREPROCESSED)·#21 vision_model_func 3형식·#29 버전 핀.

(not-a-bug 기각 13건은 미반영.)

**v2.1 추가 — HITL-context 결정(사용자, 2026-06-24)**: per-entity review가 고비용이라는 판단으로, **review를 "업로드 시 업로더가 신뢰 context 제공"으로 전환**(D12·Q2 해소). `DocumentRef.uploader_context` 추가, §3 인입 1·3단계에 수집·주입 반영. ⚠ LightRAG는 per-doc context 파라미터 부재(공식 확인) → 주입은 (M1)addon_params 런타임 갱신(직렬화 필요)·(M2)신뢰 헤더 prepend(권장)·(M3)도메인 prompt 프로파일 중 택1, P1 실검증. 보안: uploader_context=신뢰, doc 본문=untrusted(D10 유지).

**v2.1 추가 — 업로드 주체 = 매장 매니저(사용자, 2026-06-24)**: 문서 업로드 권한을 **store_mgr+** 로 명시(`authorize_tool_for_role commit` 게이트, staff 거부). `DocumentRef`에 `uploader_actor_id/role`·`store_id` 추가, §3 step1 권한 게이트, §4 업로드 권한 행, Phase2 `test_okf_upload_authz`(staff 거부) 반영. 다매장은 store_scope 한정(Q3).

**v2.1 추가 — 핵심 결정 확정(사용자 승인, 2026-06-24)**: Q5=**D5-A(async 포트)**, Topology=**A(in-process)**, D4=**(a) workspace+RLS**, 착수=**P0→P1 + PLAN_27 T6 병행**, C1=**build 코어+RAG 소싱**. 미확정(Q4 AGE·임베딩·D3·D12)은 §0.4에 "진행 중 결정(기본값·확정 시점)"으로 명문화 — P0/P1 측정 후 갱신.

**PLAN_00 정식 등록(2026-06-24)**: §1.1 레지스트리 PLAN_32 행 + §1.2 권위표 + §6 빌드순서 반영 완료.

---
*내 가게 매니저 · PLAN_32 OKF Knowledge Plane (RAG-Anything) · v2 · 2026-06-24*
