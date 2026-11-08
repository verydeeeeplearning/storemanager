# P3 조립과 활성화 조건

P3는 기존 `graph_runs` 1건을 Agent Server에 접수하는 경로입니다. 사용자 JSON으로 실행 신원이나 입력을 새로 만들지 않습니다. 새 대화의 자동 접수와 예약 dispatcher 전환은 P5입니다. 기존 대화 화면과 `/tick`을 새 경로로 자동 전환하지 않았습니다.

## 서울 API의 필수 조립

`create_app(agent_execution_registry=...)`에 `ExecutionRegistry`를 넣습니다. 기본값은 `None`이며 API는 503입니다. `AGENT_REMOTE_EXECUTION`도 기본 OFF입니다. 로그인 검증기만 넣거나 플래그만 켜서 업무 실행을 열 수 없습니다.

- `identity(token)`은 기존 서명·issuer·audience·기한 검증을 거친 `ProductIdentity`를 반환해야 합니다. 현재 매장 멤버십은 source에서 다시 확인합니다.
- `services(tenant_id, actor_id)`는 해당 tenant와 현재 actor에 고정한 `TenantScope`, `PostgresExecutionLedger`, `PostgresExecutionSource`, `ExecutionAuthority`, `ExecutionService`를 반환해야 합니다. 다른 요청의 scope나 DB 연결 설정을 전역 객체에 덮어쓰지 않습니다.
- `service_token(token)`은 Agent 전용 서비스 자격을 검증합니다. 일반 점주 JWT는 내부 인가 API의 서비스 자격이 아닙니다. 서명 키는 서울에만 둡니다.
- `check_runtime(state)`는 기존 동결 신원·정책과 현재 위임, 서비스 자격, 예산의 소유 경로를 검증합니다. 이전 로컬 worker의 live lease를 그대로 요구하는 함수를 무조건 연결하지 않습니다. 새 실행 소유권에 맞는 검증은 P4의 도구·모델 포트 조립과 함께 인수해야 합니다.
- `load_payload(record)`는 canonical run과 입력 원천의 기존 소유자를 통해 허용된 Agent 입력을 준비합니다. 본문·기한·매장·원천 해시 검증을 생략한 DB 직접 읽기 함수로 대체하지 않습니다. 이 callback은 실행·발송·승인·상태 전이를 하지 않습니다.
- `resume_from_approval(record, approval_id, native_state)`는 기존 승인 소유자가 확정한 결정만 읽습니다. run, 현재 버전, 입력/미리보기 해시, 실제 pending interrupt ID를 대조하고 `{resume: {interrupt_id: decision_payload}}`를 반환합니다. 새로운 승인 판단이나 outbox 실행을 하지 않습니다. P3 서비스도 pending interrupt 집합 밖의 ID와 `update` 등의 명령을 거절합니다.

기존 `manager_input_sha256`는 비공개 원천 본문의 해시입니다. 준비된 Agent JSON의 해시와 같다고 가정하지 않습니다. 원래 값은 동결 identity/policy 지문에 남기고, 기존 입력 소유자가 준비한 JSON의 해시를 별도로 실행 표에 결속합니다. `manager_message_id`와 운영 입력의 `manager_source_id`를 모두 원천 참조로 받습니다. 동결된 신원과 정책 자체는 수정하지 않습니다.

매니저 입력은 `manager_agent_initial_input(initial, prepared_at=...)`로 준비할 수 있습니다. 시각은 원천의 동결된 `manager_input_prepared_at`을 사용합니다. 현재 시각을 넣으면 재조회마다 스킬 파일의 metadata와 입력 해시가 달라집니다. 기존 호출은 인자를 생략할 수 있으며 이전 동작을 유지합니다. 원격 접수의 `load_payload`는 재조회와 재시도에서도 같은 JSON을 반환해야 합니다.

기존 `PostgresApprovalResumeAcknowledger`는 로컬 lease·nonce 계약입니다. 이를 새 callback에 그대로 연결해 승인이나 실행을 이중 처리하지 않습니다. 기존 승인 결정이 만든 outbox와 Native 재개 도구의 효과가 중복되지 않는지 실제 원장으로 확인한 뒤 활성화합니다. 이번 합성 시험의 승인 소유자는 이 부분의 대역입니다.

## DB와 실행 소유권

`0380_agent_remote_execution.sql`을 적용한 DB가 필요합니다. 마이그레이션은 작성만 했으며 실행하지 않았습니다. 새 원장 2개는 강제 RLS와 기존 매장/actor 정책을 사용합니다. 업무 입력 본문, JWT, 서명 키를 저장하지 않습니다.

`execution_backend`의 기본값은 `local`입니다. 최초 채택은 상태 `created`, lease 없음, 중지 없음, 동일 run 버전·identity·policy를 조건으로 한 UPDATE입니다. 이 UPDATE는 기존 queue의 행 잠금과 직렬화됩니다. 비공개 입력 준비 중에는 해당 행의 배타 잠금을 잡지 않습니다. 로컬 queue는 `local` 행만 claim합니다. 실제 PostgreSQL 동시 claim과 RLS는 미검증입니다.

`SqliteExecutionLedger`는 명시적 합성 평가 전용입니다. 운영 DB로 선택하지 않습니다. 평가에서는 repository를 다시 열어도 표 소비와 응답 불명 기록이 남는지 확인했습니다.

새 원장 2개는 기존 `manager_cases` 자료 반환에 포함합니다. 매장 범위와 기존 요청자 RLS를 유지하며 `manager_case` 파기 목록에도 식별자를 올립니다. 소비 기록을 지우면 중복 실행 방지가 깨질 수 있으므로, 실제 삭제는 기존 사례 원장과 같은 보존 검토로 남깁니다. 이 조립의 실제 PG 반환·파기는 미검증입니다.

## Agent Server와 replay

Agent Server에는 `HttpExecutionAuthority`와 서울 HTTPS 클라이언트의 서비스 자격만 넣습니다. 업무 DB 자격과 서명 키는 넣지 않습니다. 인증 후의 사용자 정보에 operation 참조를 넣으며, 입력 원천·기한·중지·현재 권한을 서울에서 다시 확인합니다. 조회용 JWT로 thread/run 생성과 상태 갱신을 할 수 없습니다.

읽기 전용 replay는 `ReplayExecutionBridge`와 `HttpReplayProvider`를 통해 기존 `ReplayAuthorizer`를 재사용합니다. `source_for(record)`는 기존 원본 run의 동결 신원을 읽는 필수 callback입니다. replay 요청의 actor나 매장을 원본 신원으로 복사해 검증을 대신하지 않습니다. 일회용 소비는 같은 영속 operation 원장을 사용합니다. 기존 읽기 전용 graph와 거부 notifier를 유지합니다.

## 중지·대사·SSE와 복귀

Native run ID는 SDK가 발급합니다. 전송 시작 뒤 응답을 잃으면 다시 생성하지 않고, 서버가 쓴 operation metadata로 대사합니다. 상태 `unconfirmed`는 성공을 뜻하지 않습니다. 중지는 원천과 원장을 먼저 닫은 뒤 Native cancel을 요청하며, 이미 진행된 외부 효과를 되돌렸다고 표시하지 않습니다.

SSE 첫 연결은 네이티브 커서 `0-0`, 재연결은 받은 `Last-Event-ID`를 전달합니다. 연결 해제 시 Native run을 취소하지 않습니다. 네이티브 버퍼가 남아 있는 동안의 복원이며 영구 이벤트 원장은 아닙니다. 완료 상태는 GET으로 다시 조회할 수 있습니다. Vercel 함수 제한과 Cloud 장시간 run의 실제 재연결 인수는 P6에 남습니다.

문제가 있으면 새 플래그를 OFF로 두고 신규 진입을 닫습니다. 이미 `langsmith`가 소유한 행을 일괄 `local`로 되돌리지 않습니다. 응답 불명 실행은 실제로 접수됐을 수 있으므로 Native run과 영수증을 먼저 대사해야 합니다. 마이그레이션·원장·checkpoint를 삭제하는 복귀는 이번 범위에 없습니다.

현재 기본 서버와 제품 플래그는 닫혀 있습니다. 실제 DB 조립, 기존 입력·승인 소유자 연결, P4의 도구/모델 원장 비교, P2 Cloud 저장 인수 없이 운영 활성화하지 않습니다.
