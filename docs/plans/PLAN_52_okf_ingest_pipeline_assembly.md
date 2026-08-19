# PLAN_52 — OKF 인입 파이프라인 조립 (RAG-Anything 실측 기반)

**Status**: Phase 1–6 Complete (구현·검증·push 완료 2026-08-19)
**Started**: 2026-08-19
**Last Updated**: 2026-08-19

> ⚠️ **파이프라인이 GREEN 인 것과 운영에서 도는 것은 다르다.** 인입·파기 워커를
> 실행할 **Cloud Run Job 이 아직 없다**(PLAN_34 A.12). 지금 배포하면 업로드는
> `okf_ingest_jobs` 에 쌓이고 아무도 소비하지 않는다 — 실패가 아니라 침묵이다.
> 이 공백은 `test/unit/deploy/test_backend_deploy_workflow.py` 의 3개 단언이
> 등재하고 있으며, 잡을 만드는 순간 빨개지며 갱신을 요구한다.

**소유 범위**: 업로드된 문서가 실제로 지식 그래프가 되기까지의 **조립**.
파싱·추출·임베딩 알고리즘은 RAG-Anything/LightRAG 가 소유한다 — 우리는 경계만 소유한다.

---

## 0. 왜 이 계획서가 필요한가 (실측 2026-08-19)

문서 하나를 **실 워커 이미지 + 실 kp-db** 로 통과시킨 결과:

| kp-db | 결과 |
|---|---|
| `doc_full` · `doc_chunks` · `vdb_chunks` | 1건씩 — 임베딩은 됐다 |
| `vdb_entity` · `vdb_relation` | **0건 — 지식 그래프가 비었다** |
| 핸들러 반환 | **성공** |

그리고 `okf_ingest_jobs` 는 **전 기간 0행**이었다. 즉 이 파이프라인은 **한 번도 돈 적이 없다.**

### 🔴 만난 벽 9개 — 전부 이음매다

| # | 벽 | 이음매 | 상태 |
|---|---|---|---|
| ① | capability 카탈로그에 `okf_ingest` 없음 → 조립 불가 | 인입 ↔ 정책 | ✅ `6f62c0c` |
| ② | 워커 이미지에 실행 번들 8파일 누락 → `ExecutableDigestError` | 신원 ↔ 컨테이너 | ✅ Phase 3 |
| ③ | 테넌트 `allowed_models` 가 옛 모델명 | 코드 상수 ↔ 테넌트 데이터 | ✅ Phase 4 |
| ④ | 코퍼스 원장이 `embedding` route 만 허용 → 추출 차단 | 인입 ↔ 예산 | ✅ `1a198f7` |
| ⑤ | 추출 실패가 `processed` 로 보고됨 | 핸들러 ↔ LightRAG | ✅ `eb5b324` |
| ⑥ | 워커 이미지에 **우리 의존성이 없다**(`langchain_deepseek` 등) | `src/` ↔ 이미지 | ✅ Phase 3 |
| ⑦ | **런당 텍스트 모델 호출 1회** — 호출당 상한과 누적 상한이 같은 숫자 | 예산 ↔ 게이트웨이 | ✅ Phase 3 |
| ⑧ | **`system_prompt` 이 모델에 도달한 적 없음** | 게이트웨이 ↔ provider | ✅ Phase 3 |
| ⑨ | `backend=pipeline` 핀이 **코드에 없었다**(주석만 주장) | 파서 ↔ 배포 | ✅ Phase 5 |

**상자 안이 틀린 것은 하나도 없었다.** 그래서 이 계획서는 재설계가 아니라 **연결**이다.

### 🥇 최종 실측 (2026-08-19, 실 워커 이미지 + 실 kp-db + 실 DeepSeek/OpenAI)

```
doc_status              = processed
lightrag_vdb_chunks     = 1
lightrag_vdb_entity     = 24     ← 이 레포에서 처음 채워졌다
lightrag_vdb_relation   = 24
```

추출된 엔티티: `청춘로 커피` `김태환` `서울 성수동` `아메리카노` `환불` `영수증` …
관계: `서울 성수동 → 청춘로 커피`, `영수증 → 환불`.

### 🔴 ⑧ 이 가장 위험했다 — 보안 통제가 같은 구멍으로 새고 있었다

인입이 완주하고 `processed` 인데 지식 그래프가 0건이라, 모델이 실제로 무엇을 돌려줬는지
`lightrag_llm_cache` 에서 꺼내 봤다. **추출은 성공**해 있었다:

```
청춘로 커피|Organization        청춘로 커피|has_owner|김태환
```

그런데 LightRAG 의 튜플 구분자는 `|` 가 아니라 `<|#|>` 다. 모델은 일을 이해했지만
**형식을 안 지켰다.** 형식 지시는 `operate.py:3488` 이 `system_prompt=` 로 넘기는데,
`_to_messages`(`openai_provider.py:124`)가 그 필드를 **읽는 곳이 0곳**이었다.

같은 구멍으로 **D10 프롬프트 인젝션 격리 지시**도 새고 있었다. 빈 문자열을 보낸 것이
아니라 **필드째 버려져서** 아무도 눈치채지 못했다. vision 경로
(`_sanitize_vision_messages:161`)는 처음부터 넣고 있었다 — 두 경로가 갈라져 있었고,
갈라진 줄 몰랐다.

### 🔒 근원: 미러하도록 설계됐고, 미러가 설치된 적이 없다

LightRAG 는 자체 상태기계를 가진다(`lightrag/base.py:793`):

```
PENDING → PARSING → ANALYZING → PROCESSING → PROCESSED | FAILED
```

우리 `okf_ingest_jobs.status` CHECK 은 **정확히 같은 값 집합**이고(`0011_okf_ingest.sql:24`),
`domain/value_objects/knowledge.py:15` 는 *"LightRAG DocStatus 7값 + 파기 2값"* 이라고 적는다.

그런데 **우리 코드가 LightRAG `doc_status` 를 읽는 곳은 0건**이고,
`mark_ingest_processed` 는 핸들러가 반환하면 무조건 `processed` 를 쓴다.

LightRAG 는 실패를 **예외로 올리지 않는다**(`lightrag/pipeline.py:2937-2954` — 로그와
`pipeline_status` 에만 기록하고 계속 진행). 그래서 `ingest_handler` 의 계약
*"예외를 삼키지 않는다"* 는 **무력하다** — 삼킬 예외가 애초에 오지 않는다.

> ⇒ 우리 잡 상태는 **우리가 정하는 것이 아니라 LightRAG 에서 파생되어야 한다.**

---

## 1. RAG-Anything 실측 구조 (설치본 12,675줄 직독)

```
RAGAnything.process_document_complete(file_path)
  ├─ parse_document()               → MinerU            [파싱]
  ├─ insert_text_content()          → LightRAG ainsert
  │    ├─ 엔티티/관계 추출           → 텍스트 LLM  route=identity
  │    └─ 청크·엔티티·관계 임베딩     → embedding
  └─ _process_multimodal_content()  → VLM (이미지·표·수식)
```

**주입 표면**(생성자, `raganything/raganything.py:51-73`):
`llm_model_func` · `vision_model_func` · `embedding_func` · `lightrag` · `config` · `lightrag_kwargs`

**설정 표면**(`raganything/config.py`): `parser`(mineru|docling) · `parse_method` ·
`enable_image_processing` · `enable_table_processing` · `enable_equation_processing` ·
`max_concurrent_files` · `context_window`/`context_mode`

> ✅ **구조는 우리 경계와 맞물린다.** 세 모델 함수가 전부 주입 가능하므로 ModelGateway 를
> 그대로 꽂을 수 있고, 멀티모달 토글로 VLM 비용을 끌 수 있다. **교체할 이유가 없다** —
> 다른 오픈소스로 갈아타는 것은 이 문제를 풀지 않는다(문제는 라이브러리가 아니라 조립이다).

---

## 2. 아키텍처 (Clean Architecture 매핑)

| 층 | 구성요소 | 책임 |
|---|---|---|
| Domain | `value_objects/knowledge.py` `IngestStatus` | LightRAG DocStatus 를 **미러하는 값** — 이미 존재 |
| Domain | `services/*` | 순수 판정만. 라이브러리 개념 유입 금지 |
| Application | — | 이 슬라이스는 use case 를 새로 만들지 않는다 |
| Infrastructure | `okf/ingest_handler.py` | 잡 1건 → 파싱/인입 분기 + **사후 상태 회수** |
| Infrastructure | `okf/ingest_processor.py` | LightRAG/RAGAnything 호출 + doc_status 조회 |
| Infrastructure | `model/budget_ledger.py` | 코퍼스 지출 원장 — route 허용 범위 |
| Infrastructure | `deploy/local/ingest-worker/Dockerfile` | 실행 번들 완전성 |

🔒 **경계 원칙**: LightRAG 의 `DocStatus` 열거는 **infrastructure 안에서** 우리 도메인
`IngestStatus` 로 번역한다. 라이브러리 enum 을 domain 으로 넘기지 않는다.

---

## 3. Phase 분할

### Phase 1 — 상태 미러 설치 (⑤ 해소) 🥇 최우선

**Goal**: LightRAG 가 `FAILED` 라고 적은 문서가 우리 잡에서 `processed` 가 되지 않는다.

- **RED** `test/integration/test_okf_ingest_status_mirror.py`
  - `test_a_document_lightrag_marked_failed_never_becomes_processed`
  - `test_a_successful_document_reports_processed`
  - `test_missing_doc_status_is_treated_as_failure_not_success`
    (🔒 조회 실패를 성공으로 접으면 지금과 같은 침묵이 된다)
- **GREEN**
  - `ingest_processor.read_doc_status(kp_dsn, workspace, doc_id) -> IngestStatus`
    — `lightrag.doc_status.get_by_id` 경로를 쓴다(processor.py:266 이 쓰는 그것)
  - `ingest_handler.handle()` 이 인입 뒤 상태를 회수해 **불일치면 예외**를 올린다
    → `drain_ingest_jobs` 가 재시도/종단을 판정한다(기존 계약 그대로 살아난다)
- **REFACTOR**: DocStatus→IngestStatus 번역을 한 함수로 모은다

**독립 롤백 가능**: 이 Phase 만 되돌려도 나머지가 깨지지 않는다.

### Phase 2 — 추출 예산 route 허용 (④ 해소)

**결정(사용자, 2026-08-19)**: 코퍼스 원장이 `purpose='okf_ingest'` 일 때 `identity` route 를 받는다.

근거: `allowed_purposes={'okf_ingest'}` 가 **이미 진짜 방어선**이다 — 일반 에이전트 호출은
purpose 에서 걸리므로 route 를 넓혀도 원장이 일반 경로로 새지 않는다. 그리고 `PLAN_32:319`
가 *"인입 KG추출 LLM 호출수·비용 ModelGateway 집계"* 를 이미 요구한다(신규 결정이 아니다).

- **RED** `test/unit/model/test_platform_corpus_ledger_routes.py`
  - `test_extraction_llm_is_accepted_for_corpus_ingest`
  - `test_a_general_agent_call_is_still_rejected_by_purpose` ← 🔒 누수 없음의 양성 대조
  - `test_the_ceiling_still_applies_to_the_extraction_route`
- **GREEN**: `allowed_routes` 를 `{"embedding", "identity"}` 로 넓히고 purpose 가드는 유지
- **검증**: 실 워커로 재실행 → `vdb_entity > 0` 실측

### Phase 3 — 조립 게이트 (②의 재발 방지) 🥇 구조적 가치 최대

**Goal**: "이미지 안에서만 없는 파일" 류를 CI 가 잡는다.

오늘 ②는 **pytest 4,343건이 초록인 채로** 워커를 못 뜨게 하고 있었다. 이유는 단순하다 —
pytest 는 레포 루트에서 도니 그 파일들이 항상 있다. **조립된 시스템을 돌리는 게이트가 0개**다
(CI 잡 7개 중 워커 이미지를 빌드/실행하는 것 없음, 실측).

- **RED**
  - `test/unit/deploy/test_worker_image_carries_executable_bundle.py`
    — Dockerfile 의 `COPY` 목록 ⊇ `EXECUTABLE_BUNDLE_FILES ∪ TREES` (AST 아닌 파싱)
    🔒 **양성 대조 필수**: 목록에서 하나 빼면 빨개지는지 뮤테이션
  - `test/unit/deploy/test_ci_has_an_assembly_smoke.py`
    — 워커 이미지를 빌드하고 조립까지 돌리는 잡이 워크플로에 있는가
- **GREEN**
  - `deploy/local/ingest-worker/Dockerfile` 에 번들 COPY (**작성 완료·미커밋**)
  - `.github/workflows/backend-tests.yml` 에 `ingest-worker-smoke` 잡 추가:
    이미지 빌드 → `build_okf_ingest_callbacks` 조립만 확인(모델 호출 0)
    ⚠️ **가드를 진짜 검증 앞에 두지 않는다** — 앞 단계가 죽으면 뒤는 "실패"가 아니라
    "실행된 적 없음"이 되고 잡 결과로 구별이 안 된다(2026-08-18 실측 교훈)

### Phase 4 — 모델명 데이터 마이그레이션 (③ 해소)

`tenant_policies.allowed_models` 가 `["deepseek-chat"]` 인 채로 남으면 오늘 커밋
`a1b199e` 이후 **모든 run 이 거부**된다(실측: `the selected runtime model is not allowed`).

- **RED** `test/integration/test_tenant_allowed_models_migration_pg.py`
  - 구 별칭만 든 행이 마이그레이션 후 정식 ID 를 포함한다
  - 🔒 사용자가 손으로 넣은 다른 모델은 **보존**된다(전체 덮어쓰기 금지)
- **GREEN** `migrations/00NN_tenant_allowed_models_canonical.sql`
  — 별칭을 정식 ID 로 치환(중복 제거), 그 외 값은 건드리지 않는다

### Phase 5 — MinerU 모델을 이미지에 굽는다 (실측으로 확정)

**실측(2026-08-19, 실 워커 이미지 · 같은 컨테이너 안 연속 2회)**:

| 회차 | 시간 | 의미 |
|---|---|---|
| 1회차 | **316.2s** | 모델 다운로드 포함 |
| 2회차 | **29.4s** | 순수 파싱 |
| 모델 캐시 | **2.4 GB** | `/root/.cache/huggingface` |

⇒ **콜드 비용의 91% 가 다운로드**(≈287s)다. 파싱 자체는 29초다.

**결정: 이미지에 굽는다.** 두 가지가 같은 방향을 가리킨다.

1. **콜드스타트** — Cloud Run Job 은 인스턴스가 매번 새로 뜬다. 캐시 볼륨이 없으면
   문서 한 건마다 2.4 GB 를 받는다.
2. 🔒 **egress** — `PLAN_32:38` 이 *"parser backend 모두 로컬"*, `PLAN_32A:15` 가
   *"통제 밖 egress 0"* 을 요구한다. 런타임 HuggingFace 다운로드는 **ModelGateway 밖
   외부 호스트로 나가는 트래픽**이라 이 문장에 걸린다.
   ⚠️ 다만 **문서가 새는 것은 아니다** — 나가는 것은 가중치 요청이지 테넌트 데이터가
   아니다. 이 항목은 *유출*이 아니라 *통제 밖 의존*으로 세야 한다. 과장하지 않는다.

- **RED** `test/unit/deploy/test_worker_image_bakes_parser_models.py`
  - Dockerfile 이 모델 프리페치 단계를 가진다 (뮤테이션으로 양성 대조)
  - `MINERU_MODEL_SOURCE` 가 런타임에 원격을 가리키지 않는다
- **GREEN** `deploy/local/ingest-worker/Dockerfile` 빌드 단계에서 모델 프리페치
- **검증**: 네트워크 끊은 컨테이너(`--network none`)에서 파싱이 성공하는가
  🥇 이것이 진짜 증거다 — "받아 놨다"가 아니라 **"없이도 된다"**

⚠️ 이미지가 약 2.4 GB 커진다. 이건 대가이지 부작용이 아니다.

### Phase 6 — LightRAG 테이블 RLS (실 문서 유입 **전** 필수) 🔒

**실측(2026-08-19, 실 kp-db 조회)**:

```
okf_embeddings        rls=true    ← 우리 것
okf_source_audit      rls=true    ← 우리 것
lightrag_doc_full     rls=false   ← 문서 원문 전체가 여기 있다
lightrag_doc_chunks   rls=false
lightrag_vdb_chunks   rls=false
lightrag_vdb_entity   rls=false
lightrag_vdb_relation rls=false
… lightrag_* 11개 전부 rls=false
```

그리고 `kp_app` 은 `rolbypassrls=f`(RLS 를 우회 못 하는 리더)인데 **그 11개 전부에
SELECT 권한**을 갖는다.

> 🔴 **RLS 가 없는 테이블에서 NOBYPASSRLS 는 아무 의미가 없다.** 우리는 우리가 만든
> 테이블 2개를 잠그고, **문서 원문이 실제로 사는 11개를 열어 뒀다.** 격리는 지금
> LightRAG 가 모든 질의에 `workspace` 를 옳게 넣어 준다는 **제3자 라이브러리에 대한
> 신뢰** 하나로만 서 있다.

⚠️ AGE 그래프 데이터는 다르다 — workspace 별 **개별 스키마**
(`<ws>_chunk_entity_relation`)라 이름공간 격리가 걸려 있다. 이 Phase 대상이 아니다.

- **RED** `test/security/test_okf_kp_rls.py` 에 추가
  - `test_the_reader_role_cannot_read_another_workspaces_document_text`
  - 🔒 양성 대조: RLS 를 끄면 빨개지는지 뮤테이션
- **GREEN** `kp_migrations/0004_lightrag_rls.sql`
  — `lightrag_*` 에 RLS + FORCE + `workspace = current_setting(...)` 정책
- **검증**: 워크스페이스 2개를 넣고 한쪽 세션에서 다른 쪽이 **0행**인지 실측

⚠️ **순서 주의**: 이 Phase 는 Phase 1·2 의 *실행*을 막지 않는다(테스트 데이터뿐).
막는 것은 **실 테넌트 문서의 유입**이다. Phase 2 실증까지는 병행 가능, 제품 개방 전 필수.

---

## 4. 품질 게이트 (Phase 마다 전부 통과)

- [ ] RED→GREEN→REFACTOR 순서 준수
- [ ] `ruff check` · `ruff format --check` · `mypy src` clean
- [ ] 전체 `pytest` GREEN + **테스트 수 증감이 설명된다**(유실 0)
- [ ] Clean Architecture 종속규칙 (LightRAG enum 이 domain 에 유입되지 않음)
- [ ] **새 센서마다 뮤테이션 1회** — 빨개지는 것을 확인하지 않은 센서는 센서가 아니다
- [ ] Phase 1·2 는 **실 워커 이미지 + 실 kp-db** 로 재실행해 수치로 확인

## 5. 리스크

| 리스크 | 확률 | 영향 | 완화 |
|---|---|---|---|
| doc_status 조회가 LightRAG 내부 API 라 버전에 묶임 | 중 | 중 | 버전 핀 유지(1.5.4), 조회 실패=실패로 취급 |
| route 확대가 일반 경로 누수로 이어짐 | 낮 | 높 | purpose 가드 유지 + **양성 대조 테스트** |
| 이미지가 2.4 GB 커져 배포가 느려짐 | 높 | 낮 | 확정된 대가. 대안(런타임 다운로드)은 건당 287s |
| RLS 정책이 LightRAG 자체 질의를 막아 인입이 깨짐 | 중 | 높 | 워커는 owner 롤로 접속(RLS 대상 아님), `kp_app` 만 제한 |
| 마이그레이션이 사용자 지정 모델을 덮어씀 | 낮 | 높 | 치환만·보존 테스트 선행 |

## 6. 롤백

Phase 1·2·4·6 은 각각 단일 커밋으로 되돌릴 수 있다. Phase 3 의 CI 잡은 제거만 하면 된다.
Phase 5 는 이미지 태그를 이전 것으로 되돌린다.

## 7. 진척

| Phase | 내용 | 진척 |
|---|---|---|
| 1 | 상태 미러 (⑤) | ✅ `eb5b324` — 실 워커에서 `failed` 회수 확인 |
| 2 | 추출 route 허용 (④) | ✅ `1a198f7` — 차단 문구가 다음 벽으로 이동 |
| 3 | 조립 게이트 (② ⑥ ⑦ ⑧) | ✅ 센서 4종·CI 워크플로·이미지 안 스모크 4/4 |
| 4 | 모델명 마이그레이션 (③) | ✅ 실 PG 5 테스트, 뮤테이션 2종 |
| 5 | 파서 모델 굽기 + backend 핀 (⑨) | ✅ `--network none` 파싱 19.6s 실증 |
| 6 | LightRAG 리더 권한 회수 | ✅ 뮤테이션 확인 (RLS 대신 GRANT 회수 — 아래 참조) |

### Phase 6 이 RLS 가 아니라 **GRANT 회수**가 된 이유

처음 계획은 `lightrag_*` 에 RLS 를 거는 것이었다. 실물을 보고 바꿨다:

- **노출의 원인이 결정이 아니라 부수효과였다.** `0002` 의 `GRANT SELECT ON ALL TABLES IN
  SCHEMA ag_catalog`(AGE Cypher 용)에, LightRAG 가 같은 스키마에 테이블을 만들면서
  쓸려 들어갔다. 원인을 없애는 것이 정확한 수리다.
- **RLS 는 라이브러리 쓰기를 깨뜨릴 수 있다.** `FORCE ROW LEVEL SECURITY` 를 걸면
  LightRAG 자신의 쓰기가 정책을 통과해야 하는데 LightRAG 는 `app.tenant_id` 를 설정하지
  않는다. 쓰기 롤이 BYPASSRLS 인 배포에서만 **우연히** 동작한다.
- 어댑터는 이 테이블들을 읽지 않는다(실측: `ag_graph`·`okf_embeddings`·`cypher()` 만).
  그래서 회수가 읽기 경로를 깨지 않는다 — 양성 대조 테스트가 그것을 지킨다.

⚠️ 앞서 "RLS 는 전적으로 가능한데 그냥 없다" 고 적었던 진단을 이 실측이 정정한다.
가능한 것과 **옳은 것**이 달랐다.

## 8. 남은 것

- 🔴 **Phase 1·6 의 테스트가 주변 상태를 타고 있었다 — CI 가 빨갰다** (발견·수리 2026-08-19).
  `lightrag_*` 테이블은 **우리 마이그레이션이 만들지 않는다.** LightRAG 가 첫 인입 때
  런타임에 만든다. 그래서 `test_okf_at_rest_wiring`(5건)·`test_okf_kp_rls`(2건)이
  *"이 기계에서 예전에 실 인입이 돌았는가"* 에 의존했다 — 로컬 22개, fresh CI 0개.

  | | 로컬 (인입 후) | CI (fresh kp-db) |
  |---|---|---|
  | `lightrag_*` | 22개 | **0개** |
  | full run | 4,390 passed · exit 0 | **7 failed** (`UndefinedTable`) |

  🔒 **production 코드는 옳았다.** `read_doc_status` 의 docstring 이 *"테이블이 없으면
  예외가 그대로 올라간다 — 그것이 옳다"* 라고 적은 그대로다. 고칠 것은 테스트의 전제였다.
  이제 `test/okf_lightrag_stub.py` 가 대역을 세우고, RLS 쪽은 **`0002` 의 과거 노출을
  재현한 뒤 실제 `0004` 를 돌려** 회수가 무언가를 실제로 회수하는지 본다 — 예전엔 갓 만든
  테이블에 권한이 없어 *"줄 것이 없었다"* 로도 통과할 수 있었다. 검증은 로컬 22개를
  드롭해 CI 를 재현하고 17/17, 뮤테이션 2종이 같은 `UndefinedTable` 로 빨개지는 것으로 했다.

  ⚠️ **교훈**: 이 Phase 들은 실 인입을 돌린 직후에 작성됐다. 그 순간 개발 기계에는 CI 에
  없는 것이 생겨 있었고, 그것을 전제로 삼은 줄 몰랐다. **테스트가 자기 전제를 세우지
  않으면 통과는 코드가 아니라 기계에 대한 진술이다.**

- ⚠️ **Phase 5 의 최초 근거 수치를 정정했다.** 316.2s/29.4s/2.4GB 는 MinerU 기본
  backend(`hybrid-engine`, VLM)에서 잰 값인데, 같은 Phase 가 `pipeline` 을 핀했으므로
  그 측정은 지금 코드가 타는 경로의 값이 아니었다. pipeline 으로 다시 재니
  **`--network none` 에서 19.6s** — 결론은 그대로고 근거가 바뀌었다(오히려 더 빠르다).
- ✅ **이미지 크기 "불일치" 는 불일치가 아니었다** (해소 2026-08-19). 세 수치가 서로
  다른 세 질문에 답하고 있었다:

  | 측정 | 모델 없음 | 모델 구움 | 답하는 질문 |
  |---|---|---|---|
  | `docker images` | 3.05 GB | 7.84 GB | **로컬 디스크 사용량** |
  | `inspect .Size` = `docker save` | 0.64 GB | **2.68 GB** | **레지스트리 pull 크기**(압축) |
  | `docker history` 합 | 2.34 GB | 4.94 GB | 컨테이너 안 비압축 크기 |

  레이어는 딱 하나 늘었다(22 → 23). containerd 이미지 스토어는 같은 이미지를 **압축
  blob 과 풀어 놓은 스냅샷 두 형태로** 들고 있고, `docker images` 는 그 둘의 합이다:
  `0.64+2.34=2.98 vs 3.05`, `2.68+4.94=7.62 vs 7.84`(나머지는 매니페스트·어테스테이션).
  즉 그것은 **이미지의 성질이 아니라 내 디스크 사용량**이다.

  ⇒ 배포에서 의미 있는 숫자는 **pull 2.68 GB(+2.04 GB)** 하나다. `docker save` 가
  `inspect .Size` 와 일치하는 것으로 독립 확인했다.
  ⚠️ Cloud Run 의 이미지 크기 하드 리밋은 **확인하지 않았다** — PLAN_34 배포 항목이다.
  ⚠️ 진짜 고려 지점은 크기가 아니라 **잡의 모양**이다: 짧은 잡을 자주 띄우면 pull 이
  실행 시간을 지배한다. 대안(건당 287s 다운로드)보다는 여전히 압도적으로 낫다.
- Cloud Run Job 정의에 인입 command 반영은 **PLAN_34** 가 소유한다(이 계획서 밖)
- ⑦ 은 인입뿐 아니라 **에이전트 런타임**에도 있던 문제다(`run_context.py:131` 이 같은
  방식으로 `TokenBudget` 을 만든다). 함께 고쳤고, 비용 상한(테넌트 월 예산)은 안 건드렸다.
