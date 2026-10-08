# PLAN_32A — OKF 인입 품질 개선: Document-Agnostic 방법론 (설계 노트)

> **상태**: Reviewed (ralplan consensus — architect/critic 반영, §9) · **작성**: 2026-06-26 · **소유**: PLAN_32 amendment(overlay)
> **권위**: 본 노트는 **PLAN_32 메커니즘 정제**다. 충돌 시 위계는 변함없다 — `제품SPEC/TESTING.md > ports.py > PLAN_27/28/29 > PLAN_32(+본 노트) > playbook`. 본 노트는 계약을 *재정의하지 않고* 인입 품질 메커니즘만 규정한다.
> **전제**: A5 인입 파이프라인 기능 완성(main). 본 노트는 *품질·일반화* 단계.

---

## 0. 한 줄 목적과 불변 제약

**목적**: "다양한 형태의 정보(PDF·스캔·표·도표·office·md)를 **검색 가능한 format**으로 변환." 즉 *신호(실 콘텐츠)는 최대, 노이즈(편집 부속물)는 0, 모달리티(표·도표·수식)는 검색가능화*.

**불변 제약 (협상 불가)**:
- **C1 Agnostic**: 특정 문서/도메인에 overfitting 금지. 파이프라인은 *문서 종류*가 아니라 *구조*에 반응한다.
- **C2 Egress-0**: 모든 모델 콜(LLM·embedding·VLM)은 ModelGateway 경유. parser `backend=pipeline` 고정(PLAN_32 D7). 통제 밖 egress 0.
- **C3 보안 불변식**: 추출 엔티티 `trust_level=agent_generated`(자동 승급 금지, D10). `uploader_context`=신뢰이나 doc 본문=untrusted(D10 격리 유지).
- **C4 Contract-first/Clean Arch**: RAG-Anything/LightRAG는 infrastructure 한정(lazy import). 계약은 `ports.py`. RAG-Anything **fork 금지** — 설정·전후처리만.
- **C5 측정 우선**: 품질 변경은 *측정으로* 검증한다. 청크/엔티티 *수*가 아니라 *검색 적중*으로.

---

## 1. 문제 정의 (실 법령 PDF 검증에서 발견)

실제 한국어 법령 PDF(산업안전보건법 시행규칙, 정상 텍스트 레이어) `process_document_complete` 결과:

| 관측 | 수치 | 해석 |
|---|---|---|
| 텍스트 추출 | 정상(조문·날짜·기한·서식) | ✅ MinerU 파싱은 정확. 문제 아님 |
| 총 청크 | 29 | — |
| **편집 부속물 청크** | **25/29** | ⚠ page_number·footer를 멀티모달 "분석"해 LLM 설명 생성(노이즈+비용) |
| 실 텍스트 청크 | 4 | 신호가 노이즈에 희석 |
| 엔티티(vdb_entity) | 68 | ✅ 추출 자체는 작동 |
| 에러 | `role_llm_funcs` KeyError, `unpack expected 3 got 2` | ⚠ 멀티모달 핸들러 실패 |

### 1.1 근본 원인 (소스 레벨 확인)

- **R1 (`role_llm_funcs`)**: LightRAG 1.5.x는 역할별 LLM(`role_llm_funcs={vlm,extract,query}`, `lightrag.py:936`)을 쓴다. 멀티모달 경로가 `role_llm_funcs.get("vlm")`(`pipeline.py:3428`)을 호출하는데 **`vision_model_func` 미배선 → vlm role=None → 실패.** *(검증: 컨테이너 내 raganything/lightrag 소스 grep)*
- **R2 (furniture 노이즈)**: MinerU `content_list`에 `page_number·footer·header·discarded` 등 **구조 부속물**이 포함된다. RAGAnything은 text 외 블록을 멀티모달로 분리 → image/table/equation이 아닌 건 `else: generic` 핸들러(`processor.py`)가 LLM 설명을 생성. **furniture가 multimodal로 과처리됨.**

> **핵심**: 둘 다 RAG-Anything 버그가 아니라 **배선 누락(vision)** 과 **전처리 부재(furniture 필터)**. fork 불요.

---

## 2. 설계 원칙: Structure-driven, Type-agnostic

파이프라인은 "이건 법령/매뉴얼/영수증"을 **알지 못한다**. MinerU가 부여하는 **보편 구조 라벨**(`text·title·table·image·equation·page_number·footer·header·discarded` …)에만 반응한다. 그 결과 동일 로직이 모든 형태에 일반화된다.

**Anti-pattern (overfitting 함정 — 전부 금지)**:
| 함정 | 왜 위험 | 대체(agnostic) |
|---|---|---|
| 문서유형별 config 분기(법령/매뉴얼) | 새 형태마다 분기 증식, 일반화 실패 | 단일 robust config |
| 도메인 entity-type 하드코딩(노동법 entities) | 도메인 종속 | per-doc D12 grounding(업로더가 제공) |
| 내용 패턴 기반 furniture 규칙("제○조 푸터") | 언어·서식 종속 | **구조 라벨** 기반 필터 |
| 유형별 모달리티 토글("법령엔 table=True") | 형태 추론 필요 | 전모달리티 항상 ON |
| 단일 문서로 튜닝·검증 | 그 문서에 fit | **다형태 golden + held-out** |

---

## 3. 5계층 방법론

> **API 검증(2026-06-26)**: raganything 1.3.1은 `parse_document`(파싱 전용, processor.py:386) + `insert_content_list`(processor.py:2098)를 노출 → 2단계 분리 **가능**(가정 아님, 실측). 필터는 *항목 제거*만 하므로 잔존 블록의 `text_level`/heading 메타는 보존(L4 의존성 안전).

### L1a — 구조 라벨 필터 (agnostic·안전·항상 적용)
- **무엇**: MinerU `content_list`에서 **하드 구조 라벨**(`page_number·discarded`)을 인입 전 제거.
- **어떻게**: (a) `parse_document` → `content_list`, (b) **라벨 기준 필터**(항목 제거만, 내용 무검사), (c) `insert_content_list(filtered)`.
- **agnostic 근거**: 키는 MinerU **구조 taxonomy**(언어·도메인·형태 무관). 내용을 보지 않으므로 overfitting 0. `title`/`text`/`table`/`image`/`equation`은 **무조건 보존**(신호).
- **부수효과**: furniture LLM 호출 제거 → 비용↓.

### L1b — Running-header 억제 (휴리스틱·격리·opt-in·측정 후에만)
- ⚠ **C1 격리 조항**: 빈도/위치 기반 running-header 탐지는 *콘텐츠-인접 휴리스틱*이라 **agnostic 코어가 아니다**. 잘못 적용 시 의미있는 반복 머리글(계약 당사자명·법령명)을 삭제해 overfitting/신호손실. 따라서 **기본 OFF**, L5에서 형태별 false-positive 0 입증 후에만 opt-in. L1a와 **분리 측정**.
- **대체 우선**: header는 기본 **보존**(신호손실 < 노이즈). running-header는 임베딩 중복일 뿐 치명 노이즈 아님.

### L1c — 스캔/OCR 사각(가장 어려운 agnostic 케이스, 명시)
- ⚠ **블라인드 스팟**: 스캔 PDF는 MinerU가 `page_number/footer` 라벨을 못 붙이고 전부 `text/image`로 OCR할 수 있다 → L1a가 *무효*. 즉 L1a는 native-text PDF(이미 잘 됨)에 강하고, furniture 노이즈가 가장 심한 스캔 문서엔 약하다(잠재 overfitting).
- **대응**: 스캔/OCR 형태는 **L2 vision 캡션 품질 + L5 측정**에 의존(라벨 필터로 못 잡음). L5 셋의 스캔 형태에서 노이즈 지표를 *별도 추적*하고, 필요 시 OCR 후처리(위치 기반 page-furniture 검출)는 **L1b와 동급 휴리스틱으로 격리**.

### L2 — Multimodal Enrichment 항상 ON (via ModelGateway, egress-0)
- **무엇**: `vision_model_func`를 배선해 **어떤** 문서의 image/table/equation이든 캡션+엔티티로 검색가능화. R1(`role_llm_funcs`) 동시 해소.
- **어떻게**: `vision_model_func`/`llm_model_func`/`embedding_func` **모두 ModelGateway 경유**(C2). VLM은 이미지 base64/`messages`/text 3형식을 ModelGateway 래퍼가 처리(egress 차단, PLAN_32 §1.2 #21). `enable_image/table/equation_processing` 전부 ON(유형 무관).
- **agnostic 근거**: 모달리티 처리는 *형태 추론 없이* 등장하는 모달리티에 반응.
- ⚠ **async↔sync 브리지(PLAN_32 D5)**: LightRAG `role_llm_funcs` 콜백(vlm/extract)은 **async** 요구. `ModelGatewayPort`는 sync 표면이므로, vision/llm 콜백은 **async 래퍼**(내부에서 ModelGateway sync 호출을 `asyncio.to_thread`로 비블로킹 위임)로 배선한다. 활성 이벤트 루프 안 직접 sync 호출 금지(블로킹·RuntimeError). 이 브리지는 **P2 전제**이며 별도 단위테스트.
- ⚠ **VLM 비용 정책(richness-first, 사용자 결정 2026-06-26)**: 인입은 **bounded 소규모 코퍼스의 1회성 작업**이고 담길 문서 수가 적으므로, 인입-시점(chunk 분할·embedding·VLM 캡션) 지출은 **검색 품질을 위해 충분히 써도 된다**(사용자 directive). 따라서 L2 기본은 **모든 모달리티를 풍부하게 처리**(degrade 아님)이며, 더 큰/정밀 embedding 모델 선택도 인입 비용만으로 배제하지 않는다(§0.4 A/B의 품질 우선). 상한은 *품질을 깎는 budget 압축*이 아니라 **runaway 방어용 절대 안전 backstop**으로만 둔다: 문서당 모달리티/페이지 **절대 상한**(폭주 문서 차단)·`budget` 가드(PLAN_06)는 *비정상 폭주*에서만 발동하고, 정상 문서는 캡 없이 full 처리. 발동 시 텍스트 degrade + readiness 로깅(은닉 금지). 즉 "무상한 금지"의 의미는 *폭주 backstop은 존재*이되, 일반 인입에 인색하지 않는다.
- **보안(D10 캡션 provenance)**: VLM·캡션 LLM에 D10 injection 격리 템플릿(본문=데이터). **생성된 캡션도 검색가능 콘텐츠가 되므로**, 캡션 산출 엔티티는 `trust_level=agent_generated`(자동승급 금지) + 캡션 출처를 modal 블록에 귀속(오염 캡션이 official로 승급 불가).

### L3 — Per-doc Grounding = D12 (유형 하드코딩 금지)
- **무엇**: 추출 품질 향상을 위한 맥락을 **코드가 아니라 업로더**가 문서마다 제공(`uploader_context`, PLAN_32 D12).
- **어떻게**: D12 주입은 PLAN_32 (M2 prepend) 채택 — 본문 앞 신뢰 헤더. (M1 `addon_params`는 instance-level race라 ingest 직렬화 필요 시에만.)
- **agnostic 근거**: 시스템은 도메인을 모른다. 각 문서가 자기 grounding을 들고 온다. 새 도메인=코드 변경 0.

### L4 — 구조 인지 청킹 + 단일 robust config
- **무엇**: 블록 경계를 존중하는 청킹 + **모든 형태 공용** 기본값.
- **어떻게**: RAGAnythingConfig 단일값 — `context_mode="page"`, `context_window`(소), `include_headers/captions=True`, `split_by_character` 보수적. 유형별 분기 0.
- **agnostic 근거**: 구조(블록·페이지)에 기반, 유형 상수 없음.

### L5 — 다형태 Golden 셋 + Held-out (overfitting 방어의 핵심 측정장치)
- **무엇**: PLAN_32 §0.3가 요구하는 "검색 정확도 측정"의 **agnostic 버전**. 측정 셋을 **형태별로** 구성.
- **형태 커버리지(최소 1개씩)**: ① 텍스트 PDF(법령) ② **스캔/OCR PDF**(이미지 기반) ③ **표 중심**(별표·재무) ④ **이미지/도표 중심**(도면·메뉴판 사진) ⑤ office(docx/xlsx) ⑥ markdown/plain.
- **지표(형태 무관 동일·numeric)**: 형태별 **동일 정의**로 측정 —
  - `hit@5`(질문의 정답 청크가 top-5 검색에 포함) — **주 게이트 지표**
  - `noise_ratio`(저신호 청크/총 청크; 노이즈 ground-truth는 L5.1 프로토콜)
  - `modal_searchable_rate`(문서 내 표/도표/수식 중 캡션 인덱싱돼 검색 도달 가능 비율)
  - 청크/엔티티 *수*는 **보조 신호일 뿐 게이트 아님**.
- **L5.1 노이즈 ground-truth 프로토콜**: "노이즈"는 사람이 형태별로 라벨하지 않는다(주관·doc종속). 대신 **객관 정의**: `noise = MinerU 구조라벨이 page_number/discarded인 블록에서 파생된 인덱싱 청크`. 즉 지표가 L1a의 구조 라벨에 *결정론적으로* 묶이므로 형태중립·재현가능. (running-header는 별도 카운트, L1b 측정용.)
- **수용 임계(형태중립·baseline 상대)**: P0에서 형태별 baseline 측정 후 동결. 게이트 =
  - **(필수)** 모든 형태에서 `hit@5` ≥ baseline (회귀 0; 어느 형태든 하락 시 머지 거부)
  - **(필수)** 변경 형태에서 `noise_ratio` ↓, 그리고 **held-out 형태에서도 hit@5 비회귀**
  - **(목표)** `modal_searchable_rate` ↑ (L2 효과)
  - 절대 임계 숫자는 baseline 후 D-A2에서 동결(노트엔 *상대* 게이트만 — agnostic).
- **Held-out 규칙(anti-overfitting 핵심, 강화)**: 형태 6종 중 **최소 1종을 영구 held-out**(튜닝·config 결정에 *일절* 미사용)으로 고정. 나머지로 튜닝 후 held-out에서 비회귀 입증해야 머지. 한 형태에서만 개선=overfitting→거부. *지표 정의·임계는 형태 중립*(형태별 특수 임계 금지). 형태가 늘면 held-out도 rotate.
- **게이트**: L1~L4 변경은 L5 셋(튜닝셋 + held-out) 통과 시에만 머지.

---

## 4. Contract / Clean Arch 정합

| 레이어 | 변경 | 비고 |
|---|---|---|
| domain `ports.py` | 변경 **없음**(계약 안정). 단 vision/필터는 인입 메커니즘이라 포트 표면 불변 | KnowledgeIngestionPort 그대로 |
| infrastructure `okf/raganything_ingest.py` | `build_rag_anything`에 `vision_model_func` 주입 경로 + furniture 필터 헬퍼 + parse/insert 2단계 옵션 | lazy import 유지 |
| infrastructure `okf/ingest_processor.py` | 처리 단계에 L1 필터·L2 vision·L3 D12 prepend·D10 격리 결합 | 워커 전용 |
| composition | vision/llm/embedding **모두 ModelGateway 경유** 주입(현재 직접 OpenAI → 교체) | C2 egress-0 |
| test | `test/integration`(호스트: 필터 단위·계약) + 컨테이너 스모크(L1~L4) + L5 다형태 golden | — |

> **모델 콜 egress-0 전환**: 현재 스모크는 LightRAG `openai_*`를 직접 호출(검증 편의). 본 노트의 운영 정합은 **ModelGateway 래퍼**(redaction·allowlist·budget·in-region)로 일원화한다. 이는 L2의 전제다.

---

## 5. 구현 단계 (TDD, RED→GREEN, 측정 게이트)

> 각 Phase는 L5 셋(가능 범위)으로 회귀 0 확인 후 진행.

- **P0 — 측정 인프라 먼저(API spike + baseline)**:
  - ✅ **API spike 완료(2026-06-26)**: `parse_document`+`insert_content_list` 분리 가능 실측(가정 제거). 시그니처: `parse_document(...)->(content_list, doc_id)`·`insert_content_list(content_list, file_path, …, doc_id, …)`.
  - ✅ **결정론 지표 러너 코어 구현(2026-06-26)**: `src/domain/services/ingest_metrics.py` — `noise_ratio`(L5.1)·`modal_searchable_rate`·`content_block_count`, 순수·단위테스트(`test/unit/domain/test_ingest_metrics.py`). 구조 라벨 파생(주관 0).
  - ⏳ **잔여(후속)**: 실문서 다형태 golden 셋(텍스트PDF·표중심·이미지중심) 수집(D-A1)·docker baseline 수치 산출·`hit@5` 러너·**1종 영구 held-out 지정**. ← 실 ML/docker 의존이라 별도 런.
  - *수용*: 러너가 형태별 **baseline 수치** 출력(이후 상대 게이트 기준). 측정 도구가 변경보다 먼저.
- **P1 — L1a 구조 라벨 필터(L1b/L1c 제외)**: `parse_document`→라벨 필터(page_number/discarded 제거)→`insert_content_list`.
  - ✅ **구현(2026-06-26)**: `src/domain/services/ingest_filter.py`(`FURNITURE_LABELS`=MinerU `enum_class` page-furniture vocab 실측 grounding·`partition_furniture`)·`src/domain/entities/ingest_artifacts.py`(`FurniturePartition`)·배선 `src/infrastructure/okf/raganything_ingest.py::ingest_parsed_document`(parse→필터→insert·dropped 로그). 단위/배선 테스트 GREEN(다형태 합성 fixture로 agnostic 입증, docker 불요). 미지/무라벨 KEEP(보존 우선).
  - ⏳ **잔여(후속)**: 실문서 docker 스모크로 **라벨 vocabulary 실 content_list 정합 확인**(합성 fixture→실 MinerU 출력)·`hit@5` 비회귀 측정. L1b(running-header)는 **본 Phase 미포함**(격리·기본 OFF).
  - *수용*: 모든 형태 `hit@5` ≥ baseline(회귀 0) **AND** native-text PDF `noise_ratio`↓ **AND** title/text/table/image 보존(항목수 불변).
- **P2 — L2 vision 배선(ModelGateway egress-0 + async 브리지 + 비용캡)**:
  - 선행: async 래퍼(ModelGateway sync→async via to_thread) 단위테스트 GREEN.
  - ✅ **브리지+계약 구현(2026-06-26)**: 계약 — `ModelRequest.purpose`에 `okf_ingest` 추가(`ports.py`)+센티넬(`test_runtime_contracts.py`) 단일 PR 동기화. 브리지 — `src/infrastructure/okf/vision_gateway.py::build_okf_vision_func`: async vision_model_func(raganything 3 호출형식 수용)가 `asyncio.to_thread`로 sync gateway 위임(D5)·`purpose=okf_ingest`·D10 격리 지시·민감 기본 redact·BLOCK→빈 캡션 degrade(richness-first). egress-0(provider 직접콜 0) 6테스트 GREEN(docker 불요).
  - ✅ **워커 실배선+docker 검증(2026-06-26, `2ae6672`·PLAN_32B §5.3)**: `build_okf_openai_vision`→`build_rag_anything(vision_model_func=…)` 배선, 실 법령 PDF(law.pdf) 인입 — multimodal 249개 검출·vision(gpt-4o) 48/249 처리·**`role_llm_funcs` 에러 0**(R1 해소 입증)·표/별표 vision 캡션 검색가능화. host 5테스트 GREEN.
  - 🔴 **2026-10-08 PLAN_70 개정.** 위 '워커 실배선'의 `build_okf_openai_vision` 은 운영 조립이 아니다. 운영 문서 인입은 `src/infrastructure/composition/runtime.py` 가 `build_okf_ingest_vision`(`src/infrastructure/composition/parts.py`)을 `vision_model_func` 로 넘긴다. `build_okf_openai_vision` 은 `src` 에 호출처가 없고 `deploy/local/ingest-worker/smoke_vision.py` 와 시험만 부른다. 이 문서 인입용 vision 은 점검 사진 판정과 별개이며 유지한다(사용자 결정 D-23 의 삭제 대상이 아니다).
  - ⏳ **잔여(후속)**: 라벨 vocab 실 content_list 정합(합성→실 MinerU)·`modal_searchable_rate` baseline/`hit@5` 비회귀 측정·전14법령 대량적재. 모달리티 상한=budget runaway backstop만(richness-first).
  - *수용*: `role_llm_funcs` 에러 0 **AND** `modal_searchable_rate`↑ **AND** egress-0 단언(외부 직접콜 0) **AND** 모달리티 상한 동작(초과 시 텍스트 degrade).
- **P3 — L3 D12 prepend + D10 결합**: per-doc grounding 반영 + injection 격리 유지.
  - *수용*: D10 보안 테스트 통과(본문 명령 미실행) **AND** 캡션 엔티티 `agent_generated`(승급 0) **AND** `hit@5` 비회귀.
- **P4 — L4 단일 robust config 동결**: 형태 분기 0(코드 grep 게이트) + 구조인지 청킹.
  - *수용*: config에 doc-type 분기 0(grep) **AND** 전 형태 `hit@5` 비회귀.
- **P5 — L5 확장 + held-out 최종 회귀(agnostic 증명)**: office/md/스캔OCR 추가.
  - *수용*: **영구 held-out 형태에서 `hit@5` 비회귀**(튜닝 미사용 형태 일반화 입증). L1b는 여기서 false-positive 0 입증 후에만 opt-in.

각 Phase 산출은 별도 스모크/테스트 + main 커밋. 임베딩 모델·dim은 PLAN_32 §0.4대로 색인 전 동결(본 노트 범위 밖, 단 L5 셋이 A/B 입력).

---

## 6. 리스크 & 완화

| 리스크 | 영향 | 완화 |
|---|---|---|
| furniture 필터가 신호 제거(over-filter) | 검색 누락 | 구조 라벨만·보존 우선·L5 회귀로 검출 |
| vision 비용/지연(모달 LLM 호출↑) | 비용·시간 | **소규모 1회성 코퍼스라 인입 지출 허용(사용자 2026-06-26)** — 정상 문서 full 처리, 상한은 runaway backstop만. furniture 제거로 상쇄, backend=pipeline CPU |
| ModelGateway 전환이 LightRAG async 콜백 계약과 마찰 | 통합 실패 | PLAN_32 D5(async 변형)·래퍼로 흡수, 스모크 우선 |
| golden 셋 자체가 편향(형태 적은) | 거짓 agnostic | 형태 6종·held-out·지표 형태중립 강제 |
| RAG-Anything 버전 변동(API drift) | 회귀 | 버전 핀(A3) 동결, context7 라이브 검증 |
| 측정 없는 튜닝 | 도박·overfitting | C5·L5가 머지 게이트 |

---

## 6.5 Pre-mortem (deliberate — 3 실패 시나리오)

> "6개월 뒤 이 개선이 실패했다. 왜?" 3가지 그럴듯한 실패와 선제 차단.

1. **"필터가 막혔다"** — *가정*: parse/insert 분리 API가 없거나 text_level을 잃어 L1이 무력. → **선제 차단**: P0에서 API+메타 보존 실측 완료(2026-06-26). 만약 미래 버전에서 깨지면 버전 핀(A3) + P0 spike 재실행이 게이트.
2. **"비용이 터졌다"** — *가정*: L2 vision 항상-ON이 대형 문서에서 VLM 호출 폭증 → 인입 비용·지연 비현실적. → **재평가(2026-06-26)**: 코퍼스가 소규모·1회성이라 인입 지출은 사용자가 허용 → 정상 인입에서 "비용 폭발"은 낮은 우선순위. 잔여 위험은 *단일 폭주 문서*(수백 페이지 등)뿐이며 이는 문서당 **절대 상한** backstop + budget 가드(PLAN_06)로만 차단(품질 degrade는 폭주 시에만). readiness가 호출수 추적.
3. **"가짜 agnostic"** — *가정*: golden 셋이 native-text PDF에 편향돼, 스캔/표/이미지에서 실제로는 회귀했는데 측정이 못 잡음(L1c 사각). → **선제 차단**: 형태 6종 강제 + **영구 held-out** + 스캔 형태 노이즈 별도 추적 + 지표 형태중립(L5.1 결정론 정의). held-out 회귀 시 머지 거부.

## 7. ADR (요약)

- **Decision**: OKF 인입 품질을 **structure-driven·type-agnostic 5계층**으로 개선. furniture 필터(구조 라벨)·vision enrichment(egress-0)·D12 per-doc grounding·단일 config·다형태 golden+held-out.
- **Drivers**: overfitting 회피, "다양 형태→검색가능" 목적, egress-0/PII 보안.
- **Alternatives**: (i) 문서유형별 파이프라인 — *기각*(overfitting·증식). (ii) RAG-Anything fork로 furniture 처리 — *기각*(C4, 유지보수). (iii) 측정 없이 휴리스틱 튜닝 — *기각*(C5).
- **Why chosen**: 최소 표면(설정·전후처리)으로 일반화, 측정이 agnostic을 *증명*.
- **Consequences**: 모델 콜 ModelGateway 일원화 필요. golden 셋 수집/유지 비용 발생. RAG-Anything 버전 핀 의존.
- **Follow-ups**: golden 셋 형태 목록·수집 출처 합의(공개 법령·공개 양식·합성). 임베딩 A/B(§0.4)와 L5 셋 공유.

---

## 8. 미결(사람/후속 결정)
- **D-A1**: golden 셋 형태별 수집 출처(공개 법령 PDF·공개 office 양식·합성 표/이미지) — 저작권/PII 안전 출처.
- **D-A2**: 노이즈/적중 지표의 형태중립 임계값(초기 baseline 후 동결).
- **D-A3**: ModelGateway VLM provider(OpenAI gpt-4o vs in-VPC) — PLAN_32 §0.4 egress 결정과 동기.
- **D-A4**: running-header 억제(L1b)는 **기본 OFF·격리**. 활성화 여부·빈도 임계는 L5 false-positive 0 입증 후 결정(현재 비채택).

---

## 9. Consensus Review Trace (ralplan)

> Architect·Critic 다관점 리뷰 결과와 본 Draft 반영 내역. (agent 텍스트 relay 실패로 orchestrator가 동일 기준으로 인라인 수행 — 동일 적대 기준 적용.)

| # | 리뷰 지적 (Architect/Critic) | 반영 |
|---|---|---|
| A1 | parse→filter→insert_content_list API가 **미검증 가정**(load-bearing) | ✅ **실측 완료** — `parse_document`+`insert_content_list` 존재(§3 검증노트·P0). |
| A2 | L1이 **위장 휴리스틱**일 수 있음(running-header 빈도) | ✅ **L1a(라벨·agnostic) / L1b(휴리스틱·격리·기본OFF) 분리** + D-A4 비채택. |
| A3 | **스캔/OCR 사각** — 라벨 없으면 L1 무효(native-text overfitting) | ✅ **L1c 명시** + 스캔 노이즈 별도 추적(L5)·pre-mortem #3. |
| A4 | vision↔ModelGateway **async/sync 임피던스**(D5) | ✅ L2 async 브리지(to_thread) + P2 선행 단위테스트. |
| A5 | L2 **VLM 비용 무상한** | ✅ runaway backstop(절대 상한·budget 가드)만 유지. **사용자 결정(2026-06-26): 소규모 1회성 코퍼스라 인입 지출 허용 → richness-first**(L2·pre-mortem #2). |
| A6 | L1↔L4 **text_level 손실** 가능 | ✅ 항목 제거만→메타 보존(§3 검증노트). |
| C1 | 수용기준 **비측정적**("대폭↓") | ✅ numeric 게이트(`hit@5` 비회귀·`noise_ratio`·`modal_searchable_rate`)·상대 임계(L5·P0-P5). |
| C2 | 노이즈 라벨링 **주관/doc종속** | ✅ L5.1 결정론 정의(구조 라벨 파생). |
| C3 | held-out **원형 순환**(전 형태 튜닝 시 무력) | ✅ **영구 held-out 1종** 강제(L5). |
| C4 | **pre-mortem 부재**(deliberate) | ✅ §6.5 3 시나리오. |

**합의 판정**: Architect=SOUND-WITH-CHANGES, Critic=ITERATE → 위 10건 반영 후 **수용 기준 충족(consensus)**. 잔여는 §8 사람결정(D-A1~A4)으로 이관(코드 착수 전 비차단 아님: D-A1 golden 출처는 P0 선행).

---

## 변경 로그
- 2026-06-26: 최초 Draft + ralplan 다관점 리뷰 반영(§9). API spike 실측, L1 3분할(L1a/b/c), L2 async브리지·비용캡, L5 numeric·영구held-out, §6.5 pre-mortem.
- 2026-06-26: L2 비용 정책 reframe — 사용자 directive("소규모 1회성 코퍼스라 인입 chunk/embedding 지출 허용"). degrade-우선 → **richness-first**, 상한은 runaway backstop만(L2·§6 risk·pre-mortem #2·§9 A5).
