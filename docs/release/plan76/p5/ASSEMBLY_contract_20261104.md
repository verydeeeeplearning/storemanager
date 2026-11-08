# P5 예약·백그라운드 실행 조립

P5의 worker는 한 번 순회해 Native 접수·조회·결과 반영을 수행합니다. 모델이나 Agent graph를 직접 실행하지 않고 완료까지 기다리지 않습니다. 기존 `/tick`과 local 실행은 유지합니다.

## 시작 조건과 운영 연결 잔여

`build_agent_dispatch_worker(bindings=..., flags=...)`에 `DispatchBindings`를 명시적으로 넣습니다. `AGENT_REMOTE_DISPATCH`는 기본 OFF입니다. 플래그가 켜져도 bindings가 없으면 조립에 실패합니다. 기본 CLI는 아직 실제 운영 소유자를 조립하지 않으므로 구성 없음 종료 코드 2를 반환합니다. 시험 wrapper를 운영 공급자로 사용하지 않습니다.

- `queues()`는 현재 tenant·actor RLS scope의 후보 저장소를 반환합니다. `PostgresDispatchQueue`의 `identity_for(row)`는 canonical 동결 신원과 현재 위임의 실제 소유자가 acting identity를 조회해야 합니다. 역할을 owner로 가정하거나 service principal을 사용자로 바꿔 채우지 않습니다.
- `services(identity)`는 P3 실행 권한·원천·영속 원장·Native 클라이언트 조립을 반환합니다. 실행 표의 서명 키와 업무 DB는 서울에서 소유합니다. 실제 입력·승인·서비스 자격/lease 조립은 P3/P4 잔여와 함께 연결해야 합니다.
- `owners(identity)`는 기존 업무 결과 소유자를 반환합니다. `receipt(record,key)`와 `apply(record,result,key)`가 같은 키의 동시 호출·재시작을 원자적으로 대사해야 합니다. callback이 없으면 실행을 시작하지 않습니다. 결과 반환은 UUID 또는 짧은 불투명 참조입니다. 답변 본문을 worker 로그에 넣지 않습니다.

`ManagerAnswerProjection`은 기존 `_final_answer`의 근거 검증과 메시지 게시 메서드를 사용합니다. `context_for`와 `assert_current`는 실제 run 버전·위임·lease를 검증해야 합니다. `finish`는 기존 상태 전이와 반영 영수증을 확정해야 합니다. 답변 게시 뒤 응답을 잃어도 `published_answer`와 canonical 영수증을 통해 모델이나 게시를 반복하지 않습니다.

`DossierDraftProjection`은 현재 job의 동결 입력·parent/policy/schema 핀과 실제 job lease를 소유자에서 확인해야 합니다. 완료된 Native 상태만 기존 `GraphDossierDraft.materialize`로 저장합니다. 내용 기반 Storage 키·digest·입력 provenance 계약을 유지합니다. `finish`는 기존 `deep_agent_results`/job 완료·실패·취소와 영수증을 반영해야 합니다. 가짜 parent run·lease·acting actor를 만들지 않습니다.

위 계약을 실제 PostgreSQL 매니저/업무/job 소유자에 연결하는 운영 조립은 아직 완료하지 않았습니다. 특히 서비스 주체 예약과 dossier parent/job의 권위·소유권을 새 실행 표에 어떻게 결속할지 기존 소유자 계약으로 인수해야 합니다. 이번 시험은 이 부분을 명시적 합성 원천·lease·업무 저장 대역으로 검증했습니다. 5개 graph 전체의 운영 이관 완료를 뜻하지 않습니다.

## 예약과 권한

기존 `AutomationScheduler`와 `AutomationEventWorker`가 현재 등록·서비스 자격을 통해 run을 생성합니다. UTC-aware 시각은 정본 KST로 바꾸고, 기존의 서울 분 단위 이벤트 키를 유지합니다. 현재 입력과 위임은 매 호출에서 다시 동결합니다. Native cron은 고정 입력을 반복하므로 기존의 짧은 일회용 실행 표를 그대로 반복 등록하지 않습니다. 새 cron 파서나 Agent 실행 루프를 추가하지 않았습니다.

사용자 JWT가 없는 worker는 짧은 `read` 표로 Native 상태를 조회합니다. 원래 입력 기한을 넘기지 않고 현재 멤버십/원천을 다시 확인합니다. 이 표는 실행·상태 갱신·취소에 소비할 수 없습니다. 공개 API의 사용자 JWT 검증은 그대로 유지합니다. 운영 클라이언트는 ticket이 있으면 해당 실행 표를 보내야 하며, read를 start/cancel로 취급하지 않습니다.

## 대사와 결과 판정

접수 키는 canonical run에 고정합니다. 전송한 start/resume operation은 다시 생성하지 않고 Native run ID·metadata로 조회합니다. 승인 재개 뒤 원래 입력을 다시 start하지 않습니다. Native 결과의 thread·consumed operation·run 버전을 확인하고, 반영 직전 현재 버전을 대조합니다. 실제 업무 소유자도 같은 transaction에서 현재 권한을 검사해야 합니다.

Native `success`만으로 업무 완료를 판단하지 않습니다. 설치된 로컬 서버는 HITL 대기에서도 success와 pending task interrupt를 함께 반환합니다. 실제 interrupt는 승인 대기, 아직 남은 정상 노드는 진행 중, 오류·timeout·중지는 실패/취소 결과로 구분합니다. 버전이 달라진 성공 산출물은 업무에 반영하지 않습니다.

중지가 확정되면 끝난 Native invocation에 남은 interrupt/next는 진행 중으로 유지하지 않고 취소 결과를 반영합니다. Native start operation이 한 번도 발급되지 않은 접수는 `not_started`와 중지 사실로 취소할 수 있습니다. 이미 전송한 operation의 응답 불명은 미실행으로 간주하지 않고 계속 대사합니다. 실제 효과가 되돌아갔다고 표시하지 않습니다.

`0382_agent_dispatch_poll.sql`은 후보 순회 시각만 추가합니다. 채택 CAS·실행 권위를 만들지 않습니다. `PostgresDispatchQueue`는 local created/lease 없음 후보 또는 이미 원격이 소유한 비종료 run을 조회합니다. 실제 채택의 경쟁은 기존 P3 source가 처리합니다. 반영 뒤 terminal 전이도 원래 업무 소유자의 몫입니다. 마이그레이션은 작성만 했으며 실제 RLS·claim·순회 공정성 검증은 남습니다.

## 검증 경계

로컬 Native/SDK·HTTP·독립 worker 프로세스·기존 모델/도구 게이트와 게시/초안 저장 코드는 실행했습니다. 원천·lease·업무/결과 소유자, 모델 응답과 Storage는 합성/SQLite/로컬 파일입니다. 실제 예약 서비스 활성화·실모델·운영 DB·24시간 내구 실행·Cloud 재시작/저장·운영 감시 수신은 확인하지 않았습니다. P2~P4의 저장/배포 잔여와 PLAN71 미결도 유지합니다.
