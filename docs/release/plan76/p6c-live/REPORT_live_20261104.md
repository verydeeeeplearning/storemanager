# PLAN76 P6-C 실모델 검증과 서울 시험 환경 준비

기준일: 2026-11-04 · 검증 재개: 2026-11-05 · 상태: 로컬 검증 묶음 전체 게이트 통과, Cloud 인수 미완료 · W 미커밋

## 1. 이번에 확인한 범위

사용자는 실모델 검증을 최대 $0.20, 공급자 요청 8회, 회당 응답 2,048토큰, 자동 재시도 0회로 승인했습니다. 승인 참조는 `user-reply-call_2c729ad5bdea41da9d8a979b75616ada-20261104`입니다. [승인 기록](evidence/approval.json)을 보존합니다. Cloud 환경 질문에는 **새 서울 시험 환경안·견적 준비**를 선택했습니다. 이 선택은 자원 생성이나 비용 집행 승인이 아닙니다.

실제 DeepSeek 요청은 실패 입력의 1회를 포함해 **6회**입니다. 공급자가 보고한 입력은 16,940토큰, 출력은 2,678토큰입니다. 현재 peak 가격으로 계산하면 cache를 반영한 추정은 **$0.00584952**, 입력을 모두 cache miss로 계산한 추정은 **$0.0082956**입니다. 환율·세금을 제외한 가격 기반 추정이며 청구서 조회 결과는 아닙니다. 사용하지 않은 요청 2회를 채우기 위해 추가 호출하지 않았습니다. [사용량과 요청별 수신 기록](evidence/provider-usage.json), [가격 근거](https://api-docs.deepseek.com/quick_start/pricing/)를 따릅니다.

로컬 Native Agent Server, 서울 API 역할의 별도 HTTP 프로세스, PostgreSQL 16.15와 app RLS 역할, 기존 scheduler·Case API·job/lease/result owner, 실제 파일 Storage를 사용했습니다. 업무 자료·회원·정책·credential은 격리 DB에 만든 합성 자료입니다. 실운영 권한·공급자 송신·결제·고객 자료는 사용하지 않았습니다. UI 브라우저 인수는 하지 않았으며 사용자 결과는 기존 HTTP API 응답까지 확인했습니다.

## 2. 설치본·모델·관측 경계

구현 위치는 W, 브랜치는 `codex/plan71-handoff-20261017`, HEAD는 `c87dc5a99ac2b3d7e78eb6ff5e8bd5374ffac0c5`입니다. P2 독립 환경을 재사용했고 공유 `.venv`·`uv.lock`·`pnpm-lock.yaml`·`pyproject.toml`은 변경하지 않았습니다. 설치본은 LangGraph 1.2.11, API 0.13.3, SDK 0.4.2, CLI 0.4.33, LangChain 1.3.15, core 1.5.4, Deep Agents 0.7.5, psycopg 3.3.4입니다.

공급자 `GET /models`에서 현재 ID `deepseek-flash`를 확인하고 명시적으로 선택했습니다. 기존 전역 기본값 `deepseek-v4-flash`는 이 묶음에서 바꾸지 않았습니다. 신규 시험 환경안은 canonical ID를 명시합니다. thinking은 껐습니다. 공급자 문서의 제품 버전명과 API가 반환한 모델 ID를 구분하며 모델 weight를 별도로 검증한 것은 아닙니다.

`scripts/dev/plan76_live_budget.py`는 기존 ChatDeepSeek·ModelGateway 앞의 HTTP transport에 요청 수·body 크기·응답 토큰 한도를 둡니다. SQLite journal을 재시작해도 유지하며 전송 결과가 불명인 요청은 자동 재실행하지 않습니다. SDK와 명시적 외부 retry를 모두 0으로 설정했습니다. 제품의 LangChain 루프·ToolStrategy·상태 저장을 새로 만들지 않았습니다.

기존 ModelGateway의 KRW 원장은 자원 차단용 추정이며 공급자의 실제 청구액이 아닙니다. 새 canonical 모델에 대한 기존 보수적 fallback 가격은 바꾸지 않았습니다. 이번 USD 한도와 사용량은 별도 transport journal·공식 가격으로 대조했으며, 운영 모델 정책·가격표 인수는 Cloud 환경 준비에서 함께 확인해야 합니다.

sink는 `none`입니다. LangSmith/LangChain 자동 전송을 끄고 합성 입력의 명시적 로컬 callback과 RPC 수신을 JSONL로 기록했습니다. 입력, 응답, 도구 인자·결과, Native/root/child ID, source/job, operation/call ref, PG receipt와 저장 bytes를 읽었습니다. [전체 흐름 요약](evidence/trace-review.json)은 원본 trace를 대체하지 않습니다. 로컬 inmem serializer는 암호화 인수 대상이 아니므로 계속 `disable_persistence=True`입니다. Cloud checkpoint 암호화·TTL·삭제를 확인했다는 뜻이 아닙니다.

정상 dossier 부모의 실제 executable digest는 `sha256:31a421756cef785fd048b49f9d26ceeb6e5311b2ed7c1d6eab74847abee481d7`입니다. 당시 canonical manifest/resolver를 사용했습니다. [부모 신원·job·receipt](evidence/normal-pg-readback.json)를 따릅니다. 실모델 확인 뒤 추가한 기본 API/dispatcher 역할 분리와 provider 기본 retry 수정은 단위·PG·전체 게이트 대상입니다. 실모델은 명시적 DI와 retry 0 주입을 사용했으므로 **최종 기본 환경 조립의 Cloud 실모델 인수까지 끝났다고 표시하지 않습니다.** 최종 source bundle은 묶음 종료 코드이며 과거 모든 실행의 동일한 소스 스냅샷이라고 주장하지 않습니다.

## 3. 실제 실행과 결과 대조

| 경로 | source / Native ID | 관측·실제 결과 |
|---|---|---|
| 실제 예약 | `0baef065-7f29-5b6e-beb4-8b50b4c4b215` / `01a1a55f-e301-7c52-a683-b2ec771cf9d2` | 모델 3회, read 도구 4회. 같은 슬롯 중복 접수는 1회 실행으로 유지했습니다. PG completed·receipt `3298f273-3a27-5090-8d30-efe4b00e4970`과 대조했고 재조회로 모델을 추가 호출하지 않았습니다. |
| dossier 정상 | `5bb43b79-07f6-5035-ac15-a4a1878c6c2c` / `01a1a573-3105-70d1-9b8c-eafe8f4b04b7` | 모델 1회. Case `d5d16077-484d-405e-ab1a-09aa00a97e59`는 실제 API에서 draft_ready입니다. Storage bytes·SHA-256과 근거 4개를 확인했습니다. |
| 모델 응답 뒤 중지 | `15aecc14-54e8-5dc4-b717-6436a8d25c03` / `01a1a56b-1a4b-7c13-95bd-d66cd9ed4145` | 모델 1회. Native root interrupted, PG job cancelled, 결과·초안 0개, Case researching을 대조했습니다. |

예약 trace의 도구는 `retrieve_store_profile`, `retrieve_criteria`, `retrieve_external_notice`, `retrieve_case_history`입니다. RPC에서 현재 tenant/store 범위와 실제 반환 내용을 확인했습니다. profile·기준·이력은 absent, 공고는 stale이며 신선한 수집 결과가 없다는 경고를 반환했습니다. 최종 응답은 **판정 불가**로 설명했고 공고 부재를 단정하거나 `emit_signal`로 허위 알림을 만들지 않았습니다. 다만 수집 상태를 중단으로 단정하는 표현은 도구·기존 task prompt의 해석 한계가 있으며, 미수집·SLO 경과의 구분까지 증명한 것은 아닙니다.

이 예약 결과는 실행 영수증의 completed와 지원금 발굴이라는 사업 결과를 구별해야 합니다. 실제 공고·매장 자료가 없는 합성 환경이었고, Agent는 등록·복구 후 재조회를 사람에게 요청했습니다. 수집 복구, 자료 보충, 재계획을 스스로 이어 가는 경험은 이번에 인수하지 않았습니다. [예약 입력·응답·도구 trace](evidence/scheduled-trace.jsonl), [서울 RPC](evidence/scheduled-rpc.jsonl), [실행 결과](evidence/scheduled-result.json)를 함께 읽습니다.

정상 dossier는 canonical key `region`, `biz_type`, `employee_count`, `annual_revenue_krw`에 현재 허용된 fact ref를 연결했습니다. Case API에서 실제 값 **서울·음식점·4·50000000**이 available로 나왔고 unknown placeholder가 아닙니다. DTO 값은 문자열입니다. [저장 본문·해시·미리보기](evidence/storage-readback.json), [모델 입력·응답](evidence/dossier-normal-rpc.jsonl), [같은 결과 재조회](evidence/normal-reconciliation.json)를 대조했습니다. 공고 URL `official.example`은 합성 참조이며 외부 공식 공고를 조사했다는 의미가 아닙니다.

중지 실행에는 종료 callback을 받지 못한 model span `01a1a56b-4217-73c0-aff3-e6bd3f2b3655`가 1개 있습니다. 수신된 공급자 응답, Native root/RPC, 실제 PG 취소·결과 부재를 연결했지만 이 span을 정상 종료로 계산하지 않았습니다. [중지 trace](evidence/dossier-stop_after_model-trace.jsonl), [RPC](evidence/dossier-stop_after_model-rpc.jsonl), [결과](evidence/dossier-stop_after_model-result.json)를 보존합니다.

## 4. 실패와 수정

1. 최초 dossier 2개는 모델 호출 전에 `GrantDossierConflict`로 중단됐습니다. 새 live fixture가 기존 `ResearchReadyCase.facts` 중 응답 1개만 넘겨 frozen store 사실을 누락했습니다. 전체 사실을 넘기도록 수정했고 admission을 완화하지 않았습니다. [진단](evidence/dossier-input-diagnosis.json)을 보존합니다.
2. 다음 정상 시도 `b264fbf3-a799-58f0-bfc1-bf620afb7fcc`는 실제 모델 1회를 사용했습니다. 시험 bridge가 `citation_refs`도 누락한 상태에서 모델이 placeholder 인용과 표시명 key를 반환했고 결과 owner가 InvalidValue로 거절했습니다. 기존 운영 producer는 이미 citations를 넘기므로 이를 운영 producer의 URL 누락 버그라고 기록하지 않습니다. 시험 bridge 입력을 수정했습니다. 모델 출력의 필드명 모호성은 제품 prompt·schema에 **JSON 사실의 키를 그대로 쓰도록** 보완했습니다. 수동 파서·검증 우회는 추가하지 않았습니다. [실패 trace](evidence/failed-normal-trace.jsonl)를 유지합니다.
3. 마지막 정상 실행은 저장·Case API까지 성공했으나 시험이 `4`와 `"4"`를 혼동해 최종 assertion에서 실패했습니다. DTO 계약에 맞게 기대값을 고친 뒤 **같은 원본 실행**을 PG·API에서 다시 읽는 검사 1개가 통과했습니다. 재조회 전후 요청 수는 모두 6입니다. 최초 pytest 실행을 통과로 바꾸어 기록하거나 모델을 다시 호출하지 않았습니다.
4. 별도 SDK MockTransport 회귀에서 기존 provider 기본 SDK가 503에 3회 요청한 것을 재현했습니다. SDK `max_retries=0`과 현재 SDK 예외 분류를 추가해 기존 명시적 ResilientProvider가 retry를 소유하도록 했습니다. 합성 HTTP로 1회 요청·transient 분류를 확인했고 이 검사는 과금 요청이 아닙니다.
5. 기본 전역 조립이 API에서도 tenant 목록용 service DSN을 요구하는 점을 바로잡았습니다. `build_remote_execution_runtime(purpose="api")`는 service DSN·dispatch 역할을 pool 생성 전에 거절하며 API에는 app DSN만 줍니다. dispatcher CLI는 `purpose="dispatcher"`로 별도 service DSN을 사용하며 모델 provider/key를 만들지 않습니다. 이전 [P6-B2 조립](../p6b2-assembly/ASSEMBLY_global_20261104.md)의 환경 설명보다 이 수정이 우선합니다.

## 5. 회귀 검사와 묶음 종료

영향 단위 검사 75개, 실제 격리 PG 회귀 62개, mypy 1,071개 소스, 최종 변경 Python 18개 lint/format이 통과했습니다. OpenAPI 생성 타입은 현재 계약과 같습니다. 실모델 원본 pytest의 입력/기대값 실패 로그도 함께 남깁니다. 새 live 시험은 일반 suite에서 기본 skip이며 승인 flag 없이 공급자 호출을 하지 않습니다.

전체 검사 1차는 소스 10,313개·문서 731개가 전후 동일했으나 새 재조회 시험의 DSN 읽기 규칙 위반에서 중단됐습니다. `test_db_test_dsn_always_has_a_default`가 `os.environ[...]`을 지적했으며 제품 Agent 행동 실패가 아닙니다. conftest와 같은 로컬 fallback을 사용하도록 시험을 수정했습니다. [1차 고정 입력·실패](evidence/full-gate-attempt1.json)를 보존합니다. 이 수정 때문에 원래 업무나 실모델을 재실행하지 않았습니다.

사용자가 “일단 중지해보자 나중에 할께”라고 지시해 DSN 수정 뒤의 harness 재검사를 종료했습니다. 로그상 41% 이후 부분 진행이며 전체 통과가 아닙니다. 최종 `pnpm run verify:full` 재실행과 성공 closeout/source bundle은 하지 않았습니다. [중지 기록](evidence/pause.json)과 보존한 검사 로그를 확인합니다. 자동 재개하지 않으며, 재개 후 현재 입력을 확인한 다음 harness·전체 게이트가 남습니다. 기존 P6-B2 통과를 이번 코드 통과로 대신 쓰지 않습니다.

2026-11-05 사용자가 재개를 지시했습니다. 기존 검사 프로세스·평가 포트가 없고 source 차이는 DSN 수정 1개임을 확인했습니다. 실패했던 DSN 규칙 2개가 통과했고, 새 실모델 시험 4개는 승인 flag를 제거한 일반 검사에서 건너뛰었습니다. [재검사 로그](evidence/checks/dsn-recovery-20261105.log)를 보존합니다. 최종 전체 `verify:full`에 harness를 포함해 완료하며 실모델 원본 6회는 재실행하지 않습니다. 아래 결과 기록은 실제 검사 종료 뒤 갱신합니다.

전체 검사 2차는 798 passed·37 skipped 뒤 모델 게이트웨이 경계 규칙에서 중단됐습니다. DeepSeek 전송 계층의 OpenAI 공개 오류 타입 import가 기존 허용 목록에 없었습니다. 이 경로는 기존 ModelGateway 뒤의 `make_deepseek_provider`이며 새 모델 호출 우회가 아닙니다. 해당 파일의 `APIConnectionError`·`APIStatusError` import만 허용하는 별도 센서를 추가했습니다. OpenAI 클라이언트 생성은 계속 거절하며 주입 반례로 확인합니다. [2차 실패 입력](evidence/full-gate-attempt2.json)을 보존합니다. 관련 경계·provider 회귀 37개는 통과했습니다.

설치본은 `langchain-deepseek 1.1.0`, `openai 3.28.0`이고 `ChatDeepSeek`의 직접 기반 클래스는 `BaseChatOpenAI`입니다. 오류 타입·retry 설정은 [OpenAI SDK 공식 문서](https://github.com/openai/openai-python#handling-errors), [LangChain DeepSeek 가이드](https://docs.langchain.com/oss/python/integrations/chat/deepseek)와 설치본을 대조했습니다. 이 수정은 검사 계약 보완이며 새 SDK client·Agent loop·패키지 설치를 추가하지 않았습니다.

수정 뒤 전체 harness는 **1,051 passed·2 skipped**로 통과했습니다. `awaiting_impl` 수집은 17,959개 deselected·해당 시험 0개였습니다. 이는 스텁 표시 상태이며 운영·Cloud 인수를 대신하지 않습니다. 최종 전체 검사는 이 상태의 소스·문서를 다시 고정해 진행합니다.

최종 전체 `pnpm run verify:full`은 **2026-11-05 09:25:44 KST**에 exit 0으로 끝났습니다. 소스·설정 **10,313개**, Markdown **731개**가 검사 전후 같았습니다. 백엔드: `12883 passed, 5075 skipped, 1 xfailed, 342 warnings, 79 subtests passed in 1078.96s (0:17:58)`. 보안: `1125 passed, 1052 skipped, 15782 deselected, 1 warning in 123.47s (0:02:03)`. 웹 단위는 4682 passed·6 skipped입니다. 타입·린트·포맷·웹/모바일 타입·Node 검사·모바일 시험·OpenAPI·웹 빌드도 전체 명령에서 통과했습니다. DB/KP는 loopback 9번 포트로 명시적으로 차단했고 유료 key·live flag는 제거했습니다. 실제 PG 62개와 실모델 원본 6회는 앞 절의 별도 검증이며 이번 일반 전체 검사에서 재실행하지 않았습니다.

[최종 고정 입력·종료 기록](evidence/full-gate.json), [전체 로그](evidence/checks/full-gate.log), [최종 재조회·증분 source bundle](evidence/closeout.json)을 확인합니다. 결과 문서 갱신은 전체 검사 종료 뒤에만 했습니다. 증분 bundle은 P6-B2 기준의 후속 변경이며 독립적인 전체 저장소 사본은 아닙니다.

Node 검사는 14개, 동결 모바일 회귀는 61개가 통과했습니다. 웹 린트는 기존 35 warnings·오류 0개입니다. Python 종료 때 pool thread 정리 메시지 16개·이미 닫힌 logging stream 메시지 32개, 웹 단위의 JSDOM 페이지 이동 미지원 메시지 12개가 있었습니다. 이전 P6-B2 로그와 유형·건수가 같음을 [비교 기록](evidence/warning-review.json)으로 확인했습니다. 정확한 fixture와 pool 생성의 인과관계까지 추적한 것은 아니며 해결 완료로 표시하지 않습니다. 이를 제품 Agent의 실제 행동 실패나 새로운 실운영 DB 장애로 해석하지 않습니다.

## 6. Cloud 상태와 다음 순서

LangSmith control-plane GET만으로 기존 무료 P0가 READY임을 재확인했습니다. ID는 `30397c7a-433a-4300-be7a-6627f2859672`, revision은 `cd6d1b08-a003-49dd-833f-f029949fbe0a`, 유형은 `dev_free_zero`이며 무료 한도 1개가 이미 사용 중입니다. 기존 P0를 변경·삭제하거나 추가 무료 배포를 만들지 않았습니다. [읽기 전용 조회](evidence/remote-readiness.json)를 보존합니다.

새 서울 프로젝트·billing account·API origin과 새 Dedicated ID는 미지정입니다. D62-12 GCP 접촉 보류, 배포·비용·커밋·푸시의 기존 승인 경계를 유지합니다. GCP 프로젝트 API/CLI에는 접촉하지 않았습니다. 공개 가격표 조회와 오프라인 환경 검사는 자원 생성이 아닙니다. [서울 시험안·견적](PLAN_seoul_staging_20261104.md)과 [기계가 읽는 구성안](../../../../deploy/langsmith/staging-plan.json)을 다음 준비의 기준으로 둡니다.

기본 원격 플래그는 OFF입니다. Cloud용 staging Terraform root, auth·업무 adapter·migration 조립, Dedicated 암호화/TTL/tenant 반례/백업·복구·삭제, 배포된 trace와 사용자 화면, 실제 승인·replay 소유자, production manager admission, 만료·철회·장시간 복구, P7 이후 인수가 남습니다. 실모델 일부 경로 확인을 전체 64개 기능의 자율 운영 완료로 합산하지 않습니다.
