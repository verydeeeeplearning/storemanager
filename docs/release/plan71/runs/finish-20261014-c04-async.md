# C04 비동기 조사 추적과 종료 처리

2026-10-14 · PLAN71 전체 구현 goal 진행 중

실제 dossier 워커에 모델 추적과 job 이력 투영, 종료 시 전송 처리를 연결했습니다. [이전 준비실 자동 연결](finish-20261013-f031-projection.md)의 전체 통과 후보 이후 변경입니다. 현재 전체 검증 결과와 이전 결과를 구분합니다.

## 구현

`build_dossier_worker`가 선택한 exporter 하나를 모델 추적·job 이력·종료 처리에 함께 주입합니다. `FrozenPinDossierGraphs`는 기존 `TracingModelGateway`를 사용합니다. 부모의 identity·policy·예산과 job 위임 리스를 유지합니다. 모델 기록 키는 `dossier:<job_id>:attempt:<attempt>:model:<request_id>:<event>`이며 비용 참조는 실제 원장의 `model-budget:<request_id>`입니다. job 요약이나 부모 span에 비용을 다시 합산하지 않습니다.

`PostgresDossierTraceProjection`은 같은 테넌트의 MON-03 job 이력만 읽습니다. queued·claimed·reclaimed·완료·실패·취소·시한·예산 이력을 기존 부모 trajectory에 연결합니다. 원문과 heartbeat 상세는 옮기지 않습니다. 부모 root가 없으면 원래 `graph_runs.created_at`으로 기록합니다. 이미 있는 root의 시각과 route는 바꾸지 않습니다. `trace.persist`나 부모 종결을 job 종료로 덮지 않고 별도 업무 run도 만들지 않습니다.

투영은 한 번에 최대 200개입니다. 멱등 대조는 가림 때문에 달라질 수 있는 payload 참조 대신 기존 추적기의 결정론 span ID를 사용합니다. 가려진 앞 이력이 다음 취소 이력을 계속 막던 실패를 PG 시험으로 확인한 뒤 고쳤습니다.

CLI는 정상 반환·테넌트 오류·예외·SIGTERM에서도 같은 exporter를 flush하고 종료합니다. SIGTERM은 143으로 종료하며 기존 signal handler를 복원합니다. 전송·종료 오류는 종류만 기록하고 업무 결과를 바꾸거나 모델을 재실행하지 않습니다. 이 종료 시험은 Python의 실제 signal 등록 경로를 대역으로 검증하며 실제 Cloud Run 강제 종료 시험을 뜻하지 않습니다.

## 현재 검증

- 실제 PG 39건이 통과했습니다. 새 비동기 추적 16건, 기존 runner 8건, 준비실 투영 11건, trajectory query budget 4건입니다. 소유 평가 DB `storeos_plan71_eval_resume_c07`만 사용했고 skip은 없습니다.
- 새 추적 시험에는 기록용 sink와 실제 LangSmith SDK·비동기 전송 큐·전선 방어를 통과하는 합성 transport가 포함됩니다. 정상·재claim·취소·provider 오류·옵트아웃·호출 중 취소·부모 종료, 참조 가림과 다른 테넌트의 접근을 확인했습니다. 부모 상태·정책과 업무 run 수를 유지하고 모델 기록과 원장을 요청별로 대조합니다. 실제 외부 수신은 확인하지 않았습니다.
- 관측 단위 전체와 워커·보안·계층·설치 생태계 회귀 391건, 정적 검사 ruff·format 2,324개와 mypy 861개가 통과했습니다. 단위 수와 PG 수를 합산하지 않습니다. frozen lock 검사를 새 신선도 증거로 읽지 않습니다.
- CLI 미배선 RED, job/시도 미결속 RED, 가려진 이력의 정체 RED를 보존합니다. 초기 합성 policy의 알려지지 않은 관측 ref로 전송이 닫힌 실행과 잘못된 `scope_b` fixture setup 실패도 성공 기록으로 바꾸지 않습니다.

소스·시험·TESTING을 고정한 뒤 새 묶음 전체 게이트를 실행했고 exit 0으로 완료했습니다. 후보는 `p71-finish-20261014-c04-async`, manifest digest는 `162ec34c4c963661d7a9b02f2e140713239884ab52c8aaeedfb019023a755005`입니다. 1,316파일은 상속한 미커밋 변경을 포함한 수이며 이번 변경의 파일 수가 아닙니다. 검증 전후 코드·시험·TESTING의 변경은 0개입니다.

| 전체 검사 | 실제 결과 |
|---|---|
| backend | 11,011 passed / 3,755 skipped / 1 xfailed / 342 warnings · 811.58초 |
| web | 3,986 passed / 6 skipped |
| 추가 security | 1,031 passed / 798 skipped / 12,938 deselected / 1 warning · 60.97초 |
| 타입·OpenAPI·정적 검사 | 통과 |
| 웹 린트 | 오류 0 / 기존 경고 33 |
| Next 운영 빌드 | 통과 · 정적 페이지 75개 |

[검증 결과](finish-20261014-c04-async/validation.json)에 후보·원시 로그 hash·명령·결과와 범위를 남겼습니다. 전체 게이트는 업무 DB 연결을 닫은 loopback port 1을 사용했고, 실제 PG 39건은 소유 DB에서 별도로 강제 실행했습니다. 시험 수는 합산하지 않습니다. 이전 r2의 전체 통과를 새 변경의 결과로 재사용하지 않았습니다. pool 종료 경고와 앞선 RED·setup 실패도 보존합니다.

## 남은 범위

현재 job·모델 scope의 로컬 검증이며 PLAN71 전체 인수를 뜻하지 않습니다. C04 전체 실행 유형의 마지막 증거 대조, 실제 관측 수신·전환·삭제와 운영 종료, 과거 job 회복·보완 재조사, C05 운영 평가와 C06/C10의 남은 요구사항을 이어갑니다. 기능 64개·기반 7개·작업 76개의 원래 범위와 active goal을 유지합니다.
