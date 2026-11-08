# PLAN76 전역 실행 조립 계약

작성일: 2026-11-04 · 기본 OFF · W 미커밋

## 같은 원장을 사용하는 진입점

`build_remote_execution_runtime`이 서울 API 기본 진입점과 `run_agent_dispatcher` CLI에 같은 원장 조립을 제공합니다. `ExecutionRegistry.for_run`은 tenant·actor·실제 run/job 참조로 source를 고릅니다. 공개 사용자 JWT를 플랫폼 서비스 계정의 신원으로 바꾸거나 owner를 기본값으로 만들지 않습니다.

| 원천 | 현재 신원·lease | 결과 소유자 |
|---|---|---|
| 매니저 | 현재 회원과 기존 매니저 grant·실제 graph run·원격 lease | 기존 answer 저장·terminal·영수증의 원자적 반영 |
| 예약/automation | 현재 등록과 DB에 등록·감사된 플랫폼 principal·credential/revocation epoch | 실제 graph run terminal·checkpoint 참조·원격 영수증 |
| dossier | 기존 job·Case·실제 parent run과 그 동결 세대·job 시도/lease | 기존 draft Storage·job 결과·원격 영수증, 이어서 기존 Case projection |

예약 후보는 automation 권한으로 생성된 실제 run입니다. workflow Decision이 붙은 별도 owner를 추정하지 않습니다. 이미 로컬에서 자식을 만든 부모는 새 원격 실행으로 접수하지 않습니다. 원격 부모는 Native가 끝나도 자식 결과와 Case 반영이 끝날 때까지 비종료 상태를 유지합니다. 자식 대기는 승인 대기로 바꾸지 않습니다.

각 DB 트랜잭션은 실제 현재 권한을 다시 확인합니다. 서비스 credential이 바뀌면 이전 source를 계속 실행할 수 없습니다. 전역 후보 조회에 필요한 완료 여부는 현재 검증된 서비스 권한에만 boolean으로 제공합니다. 사람 소유 source·operation 본문은 actor별 RLS에 남습니다.

## 서버 설정

`.env.example`은 빈 값과 OFF를 유지합니다. 실제 비밀 값은 서버의 비밀 설정에만 둡니다.

| 설정 | 사용처와 조건 |
|---|---|
| `AGENT_REMOTE_EXECUTION` | 전역 실행 경계입니다. OFF이면 DB·모델·Storage를 조립하지 않습니다. |
| `AGENT_REMOTE_PORTS` | 서울 모델/도구 RPC입니다. 실행 플래그 없이 켤 수 없습니다. |
| `AGENT_REMOTE_DISPATCH` | CLI 접수·대사입니다. 실행과 ports가 모두 필요합니다. |
| `AGENT_REMOTE_STORE` | 기존 서울 Store 권한입니다. 실행 플래그로 자동 활성화하지 않습니다. |
| `DATABASE_URL` 또는 `STOREOS_APP_DSN` | 기존 app 역할 연결입니다. 현재 권한·RLS를 통과해야 합니다. |
| `STOREOS_SERVICE_DSN` | 기존 tenant 열거 연결입니다. 개인 owner 신원을 대신하지 않습니다. |
| `STOREOS_AGENT_EXECUTION_SIGNING_KEY` | 최소 32바이트 실행 표 서명 키입니다. |
| `STOREOS_AGENT_INTERNAL_TOKEN` | 최소 32문자 서버 간 서비스 비밀입니다. 개인 LangSmith API 키를 전달하지 않습니다. |
| `AGENT_SERVER_URL` | 기존 Native Server 대상입니다. SDK에 `api_key=None`을 명시해 환경의 개인 API 키 자동 적재를 막습니다. |
| `STOREOS_AGENT_MODEL_SCHEMAS_FILE` | ports 활성화 시 필수인 검토된 JSON schema manifest 경로입니다. |
| `AGENT_REMOTE_INPUT_TTL_SECONDS` | 30~3600초입니다. 현재 60분 checkpoint TTL 안에 둡니다. |
| `STOREOS_SEOUL_API_URL` | Native Server에서 실제 서울 authority/ports에 접근할 주소입니다. |

실제 runtime artifact manifest, 검증된 사용자 신원 resolver, Storage adapter도 기존 composition 설정으로 구성해야 합니다. 항목이 없으면 오류로 닫힙니다. 검증용 로컬 파일 Storage는 개발 환경에서만 허용합니다. Cloud 암호화·삭제·내구성 인수의 대체물이 아닙니다.

모델 schema manifest 형식은 다음과 같습니다. 실제 실행 코드와 같은 빌드에서 framework의 도구 정의를 추출하고 검토해야 합니다. 임의 JSON 예제를 실행 schema로 사용하지 않습니다.

```json
{
  "executable_digest": "<동결 executable digest>",
  "tool_registry_version": "<동결 tool registry version>",
  "schemas": ["<framework가 생성한 실제 도구 schema object>"]
}
```

위 문자열 자리 표시는 형식 설명이며 실행 가능한 설정이 아닙니다. `executable_digest`와 `tool_registry_version`이 현재 실행의 pin과 다르면 거부합니다. dossier의 구조화 출력 schema도 LangChain `ToolStrategy`의 정의를 사용합니다. 업무 도구 호출은 별도 실제 Kernel tool registry와 middleware를 통과합니다.

Native lifecycle은 이미 명시된 graph provider가 있으면 유지합니다. 없을 때만 위 서울 설정으로 production bootstrap을 구성합니다. dossier·patrol·manager는 기존 builder를 사용합니다. concierge의 승인 소유자와 replay의 재현 소유자가 없으면 명시적으로 닫힙니다. 이 문서는 이 두 경로의 운영 인수를 주장하지 않습니다.

## RPC와 대사

Native 실행 표는 tenant·actor·store·source 세대·policy·input·thread·graph와 operation을 연결합니다. 실제 Native operation이 소비됐는지도 서울이 확인합니다. dossier의 실행 키는 job이고 모델 context는 실제 parent입니다. 임의 parent를 만들거나 parent 세대를 현재 세대로 바꾸지 않습니다.

모델·업무 도구·Store·알림 요청은 기존 호출 원장에 같은 call key로 기록합니다. 응답이 불명확하면 조회로 대사하며 같은 외부 효과를 다시 POST하지 않습니다. Store namespace는 현재 매장의 store/ledger와 공유 읽기로 제한합니다. 보호 기억과 공유 자료 쓰기는 허용하지 않습니다. 알림 RPC는 실제 원장의 PASS disposition과 candidate가 일치해야 기존 notifier를 호출합니다. 실제 발송 인수는 별도입니다.

heartbeat는 소비된 operation과 현재 실행 권한을 확인한 후 실제 job/graph lease를 갱신합니다. async Native middleware는 동기 HTTP를 thread로 옮깁니다. blocking guard를 비활성화하지 않습니다.

Native 결과는 실제 thread·소비된 operation·세대·동일 result key를 대조합니다. 성공 상태라도 다음 노드·interrupt·대기 중 자식 또는 아직 Case에 보이지 않는 자식 결과가 있으면 완료 영수증을 만들지 않습니다. 실패·중지 결과에 남은 `next`를 성공으로 취급하지 않습니다. 완료된 같은 결과의 재대사는 모델을 호출하지 않습니다.

Storage의 내용 주소 객체가 이미 있으면 정확히 같은 bytes일 때만 재사용합니다. 다른 내용이면 오류로 닫고 덮어쓰지 않습니다. DB 반영이 실패해도 같은 객체와 결과 키로 복구할 수 있습니다.

## 검증과 미인수

실제 로컬 실행 ID와 처음 불일치한 trace, PG·Storage·기존 Case API 대조는 [검증 기록](REPORT_assembly_20261104.md)을 따릅니다. 명시적 합성 callback만 사용했고 외부 sink는 `none`입니다. 운영 tracing의 동의·보존·수집 목적지를 자동으로 바꾸지 않습니다.

기술 확인에는 [공식 background run 문서](https://docs.langchain.com/langsmith/background-run), [Deep Agents subagent 문서](https://docs.langchain.com/oss/python/deepagents/subagents)와 설치본 API를 사용했습니다. SDK inmem 0.33.6의 파일 serializer는 암호화 저장으로 인수하지 않았으며 로컬 검증에서 `disable_persistence=True`를 유지했습니다.

기본 OFF, 실제 모델·생산 capability·승인 재개, 만료/철회 정리·24시간 운영·Cloud 저장·복구·배포·비용·운영 경보의 경계는 그대로입니다. 원격 branch, 기존 무료 APAC P0 배포, GCP·Engine 자원은 이 작업에서 바꾸지 않았습니다.
