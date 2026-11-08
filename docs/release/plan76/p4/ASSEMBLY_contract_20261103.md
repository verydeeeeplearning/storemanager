# P4 원격 모델·도구 조립 계약

Agent Server는 `RuntimeTransport`, `HttpModelGateway`, `HttpBusinessTool`로 서울의 기존 포트를 호출합니다. 실행 루프, 도구 선택, interrupt와 checkpoint는 기존 LangChain·LangGraph·Deep Agents가 유지합니다. 도구 스키마는 `convert_to_openai_tool`로 전달하며, 모델 응답과 도구 메시지는 기존 포트 및 공식 메시지 직렬화를 사용합니다.

## 서울의 필수 조립

`create_app(agent_runtime_service=...)`에 `RuntimePortService`를 넣습니다. 기본값은 `None`이고 `AGENT_REMOTE_PORTS`도 기본 OFF입니다. 둘 중 하나라도 준비되지 않으면 실행할 수 없습니다. 일반 로그인 JWT는 Agent 서비스 자격을 대신하지 않습니다.

서비스에는 P3 `ExecutionRegistry`, `ledger_for(record)`, 현재 시계와 `bindings(record)`를 넣습니다. 원장은 검증한 canonical record의 tenant·actor에 맞춰 선택합니다. 한 요청의 scope를 전역 원장 객체에 덮어쓰지 않습니다. 고정 `ledger` 인자는 단일 scope 조립과 평가용이며 `ledger_for`와 함께 넣을 수 없습니다. bindings는 신뢰된 composition root가 아래 값을 반환해야 합니다.

- 현재 실행의 canonical `RunContext`. tenant·매장·접수 actor·run·버전·동결 identity/policy 지문을 P3 원천과 대조합니다. live lease, 현재 위임·서비스 자격·예산 검사는 기존 P3 `check_runtime` 소유자와 이어야 합니다. 요청 JSON으로 이 문맥을 만들지 않습니다.
- 기존 `ModelGatewayPort`와 서버 소유의 route별 `ModelRequest` template. 개인정보 판정, 모델 선택, 예산과 월간 원장을 기존 gateway에서 처리합니다. 클라이언트가 보내는 정책·예산·모델 이름을 실행 권위로 쓰지 않습니다.
- 실제 graph 코드에서 조립한 전체 모델 도구 스키마 manifest. Deep Agents 내장 도구·하위 Agent·검색 도구도 포함합니다. 요청에서 처음 본 스키마를 manifest에 등록하지 않습니다. 도구가 바뀌면 서버 코드와 manifest를 함께 갱신합니다.
- 업무 도구별 스키마와 canonical 실행 함수. Kernel 도구는 `KernelToolMiddleware.invoke_call(..., record_result=True)`로 기존 `ToolPolicyGateway`와 `ToolExecutionRegistry`를 재사용할 수 있습니다. 승인 소유자·업무 원장·outbox 연결을 대역 함수로 대신해 운영 활성화하지 않습니다.

Agent Server에는 서울 HTTPS 클라이언트의 서비스 자격을 넣습니다. 업무 DB 자격·서명 키·provider 키는 서울에서 소유합니다. `operation_ref`는 P3 인증 결과에서 가져옵니다. 조회용 사용자 문맥은 catalog/state를 읽을 수 있지만 모델·도구 실행을 요청할 수 없습니다. HTTP redirect를 따라가지 않습니다.

각 실행은 소비된 start/resume operation, 현재 멤버십·run 버전·입력 기한·중지를 다시 검사합니다. 실행 전과 응답 반환 전에 확인합니다. 이미 진행 중인 provider 호출을 중지했다고 그 비용이나 외부 효과가 취소됐다고 표시하지 않습니다.

## 호출 소비와 응답 유실

호출 키는 operation·method·framework call ID에 결속합니다. 같은 키를 다른 입력으로 재사용하면 거절합니다. 모델·도구 호출 전에 소비 기록을 만들며, 결과가 불명확해도 새 호출로 자동 재실행하지 않습니다. 응답 유실은 `/receipts`를 한 번 조회해 같은 결과를 복구합니다. 인자 충돌은 영수증 복구로 덮지 않습니다. 영수증도 없거나 실행 중/불명 상태이면 `RemoteCallUnconfirmed`로 멈춥니다.

SQLite 원장은 명시적 합성 평가 전용입니다. 운영에는 `PostgresCallLedger`와 `0381_agent_remote_calls.sql`이 필요합니다. 마이그레이션은 작성했으며 실제 DB에 적용하지 않았습니다. P3 `0380`과 기존 원천·승인 소유자의 운영 인수도 남습니다.

소비 기록과 응답 본문을 다른 표에 둡니다. 응답은 입력 기한 뒤 읽을 수 없으며 삭제해도 소비 표가 남습니다. 호출 소비 표는 자료 반환과 보존 검토에 포함하고 자동 파기하지 않습니다. 응답은 매장 범위의 반환·파기 경로에 등록했습니다. `expire()`는 만료 응답을 삭제하는 함수이며, 운영 주기 실행은 아직 조립하지 않았습니다. 보관 기한과 파기 완료를 동일하게 보고하지 않습니다.

## 현재 검증 범위와 활성화 전 잔여

실제 로컬 Native Server→서울 HTTP→기존 모델/도구 정책→지원금 초안 저장→사용자 상태 조회를 매니저 graph에서 확인했습니다. provider와 입력 원천은 합성이고 업무·소비 원장은 SQLite입니다. 지원금 제출·발송·결제는 하지 않았습니다. 나머지 graph의 실제 서울 포트 조립과 업무별 승인 동작은 이 대표 시험의 통과 수에 포함하지 않습니다.

gateway의 사용량은 RPC 응답과 모델 callback에 보존됩니다. 설치된 Native/메시지 변환 경로에서는 저장 후 조회한 AI 메시지의 사용량이 `additional_kwargs.usage_metadata`에 들어가고 최상위 `usage_metadata`는 null인 것을 관측했습니다. 이번에 별도 메시지 파서를 추가하지 않았습니다. 운영 사용량 판단은 기존 gateway 원장과 허용된 trace를 대조해야 합니다. 합성 시험의 사용량·금액은 실제 비용 측정이 아닙니다.

실제 PG RLS·동시성·반환/파기, 기존 입력·승인·lease·월간 모델/도구 원장의 조립, 실제 provider 응답, 시드니–서울 20개 이상 지연 표본, Cloud 저장 인수와 운영 감시 수신은 남습니다. 기본 OFF를 유지하며 P5 예약 실행을 자동 활성화하지 않습니다. 신규 접수를 닫아도 이미 소비한 호출 기록이나 응답 불명 업무를 지워 복귀하지 않습니다.
