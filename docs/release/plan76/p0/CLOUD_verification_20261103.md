# PLAN76 P0 Cloud 검증 기록

기준일: 2026-11-03 · 판정: APAC 합성 시험의 기본 실행·격리·저장·trace·TTL 삭제 확인, P1 범위와 배포 유지·삭제 결정은 미결

## 1. 승인과 실제 배포

사용자가 무료 Serverless Small 슬롯과 포함 trace 잔여량이 확인되면 시험 배포 1개를 만들겠다는 제안 뒤 계속 진행을 지시했습니다. 이어 사용자가 Windows 사용자 환경 변수에 LangSmith API 키를 설정했다고 알렸습니다. 키는 해당 변수에서 읽어 하위 프로세스에 전달했고 값은 출력하거나 파일에 쓰지 않았습니다.

계정의 인증 API에서 `plus_10_2026`, 무료 배포 한도 1개·사용 0개, 현재 플랜의 trace 사용량 0건을 확인한 뒤 생성했습니다. CLI 0.4.40을 사용하되 생성 요청을 공개 API의 무료 유형 `dev_free_zero`로 고정했습니다. 무료 여력이 없으면 유료 유형으로 바꾸지 않고 거절합니다. 이 경계는 대역 API·CLI 시험으로도 확인했습니다.

| 항목 | 실제 값 |
|---|---|
| 이름 | `storeos-plan76-p0-probe` |
| Deployment ID | `30397c7a-433a-4300-be7a-6627f2859672` |
| 활성 revision | `cd6d1b08-a003-49dd-833f-f029949fbe0a` |
| 유형·크기 | `dev_free_zero`, `SERVERLESS_S` |
| 제어 경로 | APAC control plane·LangSmith API |
| 실행 API | `https://storeos-plan76-p0-probe-a7ad08cee0f75338809c9d17f27633e7.apac.langgraph.app` |
| 배포 상태 | `DEPLOYED`, 활성 revision 일치 |
| trace project | `01a19f75-3801-7abd-90b1-2d75971e2fb1` |
| 실행 버전 | Python 3.12 이미지·API 0.13.3·LangGraph 1.2.11 |

[배포 콘솔](https://apac.smith.langchain.com/o/9685d878-dcaf-4455-807d-bd09de628e66/host/deployments/30397c7a-433a-4300-be7a-6627f2859672)에서 조회할 수 있습니다. 실행 API는 시험 bearer 토큰이 필요하며 일반 사용자의 Store OS 화면이 아닙니다. 브라우저 조작은 사용자 Esc 중지 뒤 이어가지 않았고, 이후 확인은 인증 API·SDK로 했습니다.

12:30 KST에 원격 build를 시작해 12:36 KST에 배포 완료를 확인했습니다. 업로드는 graph·인증·설정·requirements 4개 파일뿐입니다. 전체 저장소나 `.env`를 업로드하지 않았습니다. CLI의 `.env` 자동 탐색을 우회하고 시험 토큰 표와 AES 키만 메모리에서 배포 secret으로 전달했습니다. LangSmith 사용자 키는 이 secret 목록에 넣지 않았습니다.

근거는 `evidence/cloud-v1/preflight.json`, `capacity-at-create.json`, `created.json`, `cli.log`, `status.json`, `uploaded-source-manifest.json`입니다.

## 2. 실행·격리·암호화 설정

실제 Cloud API에서 다음 6개 시나리오가 통과했습니다. 같은 코드를 원격 URL로 실행한 결과이며 로컬 대역으로 세지 않습니다.

- 토큰 없음·알 수 없는 토큰 거절
- 다른 tenant의 thread·상태·이력·run 목록 조회, 실행·수정·검색·삭제 차단과 소유 tenant의 정상 동작
- thread 없는 run·assistant 변경·cron·store 차단
- 합성 표지가 없는 요청의 실패 뒤 같은 thread의 정상 입력 처리
- 같은 thread에서 첫 실행 1회와 후속 20회 측정
- 새 thread에서 첫 실행 1회와 후속 20회 측정

추가 확인에서 tenant B도 자기 thread를 만들고 조회했으며 A는 그 thread를 404로 거절당했습니다. 유효한 workspace API 키만 보내고 시험 bearer를 생략한 요청도 401이었습니다. 따라서 현재 설정에서는 workspace 키를 가진 것만으로 custom-auth 실행 권한을 우회하지 못합니다. 반면 workspace의 trace 조회 권한은 실행 API의 tenant 필터와 별도이며, 해당 키로 합성 A의 trace를 읽었습니다. 운영 workspace 접근 제한·내용 가림은 P7까지 유지해야 합니다.

배포 secret 이름은 `P0_PROBE_TENANT_TOKENS`, `LANGGRAPH_AES_KEY` 2개입니다. AES 키를 넣고 `pycryptodome`을 포함한 실제 배포에서 run과 checkpoint 저장·상태 조회가 정상인 것을 확인했습니다. 내장 DB의 ciphertext를 직접 열어 본 것은 아니며 tenant별 키 암호화도 시험하지 않았습니다. 이 확인을 암호화 방식 전체의 운영 인수로 확대하지 않습니다.

근거는 `evidence/cloud-v1/runtime/remote-tests.xml`, `platform-checks.json`, `ttl.json`입니다.

Native Agent Server API의 run 조회에서는 `kwargs.input`에 `synthetic: true`, `steps: 5`가 저장된 것을 직접 확인했습니다. 마지막 stream report와 checkpoint report도 같습니다(`run-input-and-checkpoint.json`). checkpoint AES 설정이 run의 JSON 입력 필드나 trace까지 모두 암호화한다는 뜻은 아닙니다. P2에서 각 저장 표면의 암호화·보존 경계를 따로 검증해야 합니다.

## 3. 실제 수신 trace와 실패·복구

측정 실행 42개와 TTL 실행 2개, **정상 root trace 44개·하위 포함 span 560개**를 LangSmith에서 직접 읽었습니다. 합성 입력, guard·step·route·report 순서, parent·trace ID, 오류·종료, 결과 report와 revision을 검토했습니다. 실행 중 받은 stream과 서버의 run 상태·checkpoint 조회 결과도 대조했습니다. 코드만 추가하거나 최종 성공 표시만 본 결과가 아닙니다.

TTL의 대표 실행은 `01a19f7b-da77-7252-9d0f-be6a26348afb`입니다. 합성 표지와 steps 2 입력, guard 뒤 2개 step·2개 route, report, 같은 revision의 저장 결과를 수신 trace 7개 span과 대조했습니다.

합성 표지 누락의 예상 실패 trace `01a19f7b-edfd-7920-b3fc-68cf164b1170`도 읽었습니다. guard에서 `synthetic must be true`로 거절됐고, 같은 thread의 뒤 실행은 성공해 steps 2의 결과를 저장했습니다. 관측 실패를 고치려고 업무를 다시 실행하지 않았습니다. 이 실패는 제품 모델의 판단 실패가 아니라 P0 입력 경계의 의도된 거절입니다.

수신 trace에는 `actor_id`가 없고 모델 span·토큰 사용도 없습니다. 숨은 사고과정 수집은 하지 않았습니다. 시험 입력·출력과 허용된 metadata만 확인했습니다. 삭제된 TTL thread의 trace가 이후에도 조회되는 점도 확인했습니다. **thread·checkpoint TTL과 LangSmith trace 보존은 별도입니다.** 이 합성 자료의 보존을 실제 개인정보 전체 파기로 표시하지 않습니다.

근거는 `evidence/cloud-v1/runtime/traces/`, `traces-after-ttl/`, `negative-and-recovery.json`입니다. SDK의 legacy `read_run`에 2027-01-31 이후 제거 예정 경고가 있었지만 조회·대조는 성공했습니다. 새 SDK 표면의 전환은 P1 버전 검토에 남깁니다.

## 4. TTL 실제 관찰과 한계

1분·3분 TTL을 각각 준 합성 thread를 만들고 정상 run·checkpoint 조회까지 확인한 뒤 같은 ID만 조회했습니다. 관측을 위해 새 업무나 대체 thread를 만들지 않았습니다.

| KST 관찰 시각 | 1분 thread | 3분 thread |
|---|---|---|
| 12:38:10 | 200 | 200 |
| 12:40:19 | 404 | 200 |
| 12:43:03 | 404 | 200 |
| 12:47:45 | 404 | 404 |

생성 시각은 각각 12:37:36·12:37:37입니다. 3분 thread가 명목 기한 뒤에도 200이었던 구간을 보존합니다. 설정한 sweep 주기는 1분이지만 이 관측만으로 실제 삭제 주기를 1분이라고 확정하지 않습니다. TTL 관련 runtime 로그 조회에는 해당 항목이 없어 지연 원인은 확정하지 못했습니다.

기본 TTL 60분의 별도 합성 B thread도 `include=ttl`로 확인했습니다. 12:43:03 생성, 13:43:03 만료였고 12:50·12:51 조회에서 만료 시각이 바뀌지 않았습니다. 관찰한 `delete` 전략에서 조회가 만료 시각을 갱신한다는 근거는 없습니다.

**P0에서 확인한 것은 thread별 TTL 지정과 비동기 삭제입니다. 만료 즉시 접근 차단은 확인하지 못했습니다.** P2는 원래 입력의 기한 뒤 요청 차단과 삭제 확인을 함께 구현하고, 정리 지연 중 조회를 반례로 유지해야 합니다. 이를 구현하기 전 운영 보존 기한을 인수하지 않습니다. tenant별 저장 암호화, 장기 store H8도 P2의 결정·검증 대상으로 남습니다.

근거는 `ttl.json`, `ttl.observations.jsonl`, `ttl-final-details.json`, `default-ttl-inspection.jsonl`, `ttl-runtime-logs.json`입니다.

## 5. 측정과 품질 검사

| 방식 | 후속 표본 수 | 클라이언트 왕복 중앙값 / p95 | 서버 superstep 중앙값 / p95 |
|---|---:|---|---|
| 같은 thread | 20 | 390.5 / 440.0 ms | 11.7 / 16.6 ms |
| 새 thread | 20 | 400.5 / 470.6 ms | 12.4 / 19.2 ms |

각 방식의 첫 실행 1회는 별도 기록했습니다. 새 컨테이너의 cold start를 증명한 것은 아닙니다. 클라이언트 시간은 네트워크·worker·stream을 포함하고, 서버 단계 시간은 노드와 checkpoint 처리 등의 근사값입니다. 이를 DB 쓰기만의 시간이나 실제 매니저·LLM 응답 속도로 읽지 않습니다.

최종 로컬 P0 시험은 **104개**, Cloud 시나리오는 **6개**가 각각 통과했습니다. 6개 P0 실행 모듈의 branch 포함 커버리지는 **88.3%**입니다. 이 값은 로컬 pytest와 실제 Cloud의 읽기 전용 TTL·trace 검사 실행을 함께 수집한 값이며, 로컬 단위 시험만의 커버리지가 아닙니다. 기존 4개 core 모듈의 93.4%와 분모가 다릅니다. 새 배포 경계 시험은 유료 전환 방지, 현재 청구 기간 사용량 조회, 허용된 4개 소스만 업로드, secret 미저장, 반복 실행의 중복 생성 방지를 검사했습니다.

정적 검사·계획서 관련 센서의 최신 결과는 연결한 로그를 따릅니다. 제품 전체 `verify:full`·실제 Store OS Agent·실제 모델·운영 매장 인수는 이번 P0 결과에 포함하지 않습니다.

## 6. 비용·보안·남은 결정

계정에서 무료 유형 `dev_free_zero`와 Small을 확인했고 현재 무료 슬롯 사용은 1개입니다. 모델 호출은 0회이며 Engine·Dedicated·GCP 자원을 만들지 않았습니다. 청구 사용량 API는 검증 뒤에도 trace usage rows가 비어 있어 실제 수신 trace 수와 대시보드 집계 시차를 구분합니다. 추가 청구서 확정까지 확인했다고 주장하지 않습니다.

실제 API 키·시험 토큰·AES 키 문자열로 코드·증거·업로드 파일 157개를 검사했고 포함된 값은 0개였습니다. 개인정보·실제 매장 자료를 넣지 않았습니다. `src/`·`uv.lock`·`pyproject.toml` 1,261개 입력은 시작 시점과 같은 해시입니다. 커밋·푸시·공유 가상환경 변경은 없습니다.

지역은 APAC 엔드포인트와 실제 배포까지 확인했습니다. 물리 zone을 별도로 조회하려 한 data-plane API는 403이어서 Sydney의 물리 위치를 직접 조회한 것으로 표시하지 않습니다. Cloud 공식 문서는 background run 기본 86,400초, 연결 제한 1시간을 설명하지만 이번에 장기 실행 상한을 실제로 소진하는 시험은 하지 않았습니다. [공식 환경 변수](https://docs.langchain.com/langsmith/env-var-cloud)

실행 중 계정 설정·인가·기준을 완화하지 않았습니다. 첫 배포 상태 조회의 일시적인 502는 같은 Deployment ID를 다시 읽어 복구했고 생성 요청을 반복하지 않았습니다.

다음은 [P1 실행 계획 초안](../p1/PLAN_p1_20261103.md)의 범위 판단과 P0 시험 배포 유지·삭제 결정입니다. 삭제는 아직 승인받지 않아 수행하지 않았습니다. 원래 PLAN71의 실제 제품 인수 미결도 그대로입니다.
