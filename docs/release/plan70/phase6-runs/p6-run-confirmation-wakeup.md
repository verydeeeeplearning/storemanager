# Phase 6 사람 확인과 후속 깨우기

## 범위와 실제 상태

Phase 6 공통 조립을 읽다가, 업무 run이 끝난 뒤 사람이 완료 조건을 확인해도 해당 업무를 다시 깨우는 입력이 없다는 간극을 확인했습니다. 확인 증빙만 저장하는 기존 API에 실제 원천 영수증을 연결합니다. API가 업무 완료를 직접 선언하지 않습니다. 기존 원 접수자의 검토 스냅샷과 완료 계약은 바꾸지 않습니다.

작업은 `codex/plan70-phase6` worktree에서만 진행했습니다. primary는 수정하지 않았습니다. PostgreSQL·브라우저 시험, migration 적용, 커밋은 실행하지 않았습니다. 아래 PG 항목은 작성하고 수집한 상태입니다.

## 저장과 실행 계약

- 지원 출처를 `manager.completion_confirmations` 하나만 추가했습니다. 나머지 출처와 기존 payload/hash 함수는 유지합니다.
- `confirmed=true`의 실제 새 증빙 INSERT가 끝난 같은 cursor에서 원천 영수증을 저장합니다. `source_row_id`는 서버가 만든 `attestation_id`이며, 업무 날짜는 기존 검토 날짜를 보존합니다. 검토 날짜가 없는 F06은 실제 확인 시각의 KST 날짜를 씁니다.
- 영수증 payload는 증빙·접수 스냅샷·업무·매장·원 행위자 참조, 업무 버전, 기록 당시 역할, 명시적 positive 값, 완료 계약 hash의 닫힌 필드입니다. 조건 본문과 질문·응답 본문은 넣지 않습니다.
- 확인 응답이 유실되어 같은 명령을 재생하면 기존 증빙만 반환합니다. 영수증을 다시 발행하지 않습니다. 새 부정 확인은 새 깨우기를 만들지 않으며, 더 오래된 positive 증빙의 효력을 차단합니다.
- 0188의 deferred constraint는 positive 증빙과 영수증이 같은 transaction에서 저장되도록 요구합니다. 새 출처의 INSERT trigger는 실제 증빙, 현재 원 접수자, 업무 버전·매장·날짜와 canonical hash를 대조합니다.
- inbox는 본문 없는 서버 증빙 메타데이터만 읽습니다. 최신 확인, 기록 역할과 원 producer 역할의 현재 소속, 보존 만료, agent 소유와 현재 업무 버전이 모두 맞아야 대상 업무를 반환합니다. 기존 0187 대상 조회와 CaseWakeups의 잠금·멱등·서비스 run 생성 경로를 그대로 사용합니다.
- 모델·도구의 현재 검증은 실제 latest 증빙과 기록 역할 membership을 Case lock 뒤 다시 확인합니다. 모델 입력에는 출처 종류와 검증된 증빙 ID·완료 계약 hash·업무 버전·`confirmed=true`의 닫힌 사실을 넣습니다. 행위자·역할·원문·서비스 권위는 넣지 않습니다. 완료 도구가 실제 정본 근거를 다시 검사합니다.
- 완료 뒤 일반 호출은 계속 막습니다. finalization에 한해 같은 원천 영수증/run의 실제 `complete_case` terminal receipt가 증빙의 업무 버전에서 현재 resolved 버전으로 이어지고, 원 입력 창 안에 저장되었을 때만 END 정리에 필요한 원천 검증을 허용합니다. 실제 run lease와 own receipt chain 검사는 기존 runner/followup 경계를 유지합니다.

## 원 접수자의 역할

계획 6.1에는 사람 확인을 owner만 하도록 제한하는 결정이 없습니다. native 접수에 이미 허용된 `store_manager`도 원 접수자 본인인 경우 확인할 수 있도록 service·API·0188·reader의 역할 계약을 맞췄습니다. 현재 해당 매장 membership이 있어야 합니다. owner/HQ의 기존 tenant-wide 규칙은 유지합니다. 다른 접수자나 현재 역할을 잃은 사람의 확인을 빌리지 않습니다.

최신 확인을 먼저 고른 다음 그 기록의 역할과 만료를 검사합니다. 따라서 역할을 바꾸거나 오래된 positive를 재생해 새 부정 기록을 숨길 수 없습니다. UI의 `ManagerCaseDetailSurface`와 `ManagerCompletionPanel`에는 owner-only 조건이 없어 UI를 수정하지 않았습니다.

## 검증 기록

- RED: 새 출처 import 미구현으로 collection error 1건을 확인했습니다. 별도 국소 실행에서는 지원 목록, store manager service, API 진입 시험 3건이 실패했습니다.
- GREEN: 직접 변경과 기존 증빙·원천 소비 영향 시험 8파일, **88건**이 통과했습니다. 실제 producer의 동일 cursor 영수증 발행, 응답 유실 재생, 영수증 실패 시 증빙 롤백, negative 미발행, 닫힌 payload, 최신 proof/계약 hash/기록 역할 철회/만료 거부를 포함합니다. 모델 입력의 구체적 증빙 projection은 추가 RED 1건을 확인하고 국소 GREEN으로 고쳤습니다. 최종 묶음 숫자는 아래 최종 검증 기록에 남깁니다.
- mypy: 변경한 소스 **7파일**이 통과했습니다.
- Ruff: 변경·전용 시험 **13파일**이 통과했습니다. format 검사는 13파일이 이미 정렬되어 있음을 확인했습니다.
- PG: 신규 `test_manager_confirmation_wakeup_pg.py` **12건**, 기존 followup **14건**, 합계 **26건을 수집만 했습니다**. DB 실행은 아직 하지 않았습니다.
- 기존 followup PG의 잘못된 DTO 소비 한 줄을 `human_attestation_required`에서 정본 `human_confirmation_required`로 고쳤습니다.

국소 명령은 `uv run --frozen --no-sync`와 `PYTHONUTF8=1`을 사용했습니다. PG 시험 환경 변수는 지우고 collection만 수행했습니다. 실제 SQL/트리거/RLS/다음 tick의 성공 여부는 조정 담당자의 단독 PG 실행 결과로만 확정합니다.

## 단독 PG 실행 대상

`test/integration/test_manager_confirmation_wakeup_pg.py`의 신규 12건은 owner/HQ/store manager의 실제 원 접수, 끝난 run 뒤 확인→새 run→완료→자기 END receipt, HTTP 재생 1회성, 부정 확인·원 역할 철회·중지·자연 만료, 다른 원 행위자와 다른 매장 거부, 실제 atomic positive bundle과 위조 영수증 거부를 검증하도록 작성했습니다. 외부 모델은 호출하지 않습니다.

`test/integration/test_manager_agent_attestations_pg.py`, `test_manager_agent_operational_inputs_pg.py`, `test_manager_agent_operational_recovery_pg.py`, `test_manager_agent_followups_pg.py`도 동일 0188 계약의 영향을 받습니다. 기존 finance·직원 회신·마감 출처 회귀와 함께 조정 담당자가 순차 실행해야 합니다.

## migration 재실행과 모델 입력 추가 검토

`pg_migrated`는 public 테이블을 지우지만 app의 PL/pgSQL 함수는 남깁니다. 조정 담당자의 지적을 반영하여 0188 함수는 `CREATE OR REPLACE`로 작성했습니다. 기존 matcher를 RENAME하지 않습니다. 앞 migration 0187이 복원한 실제 함수 정의를 `pg_get_functiondef`로 읽고, 본문 바이트를 그대로 형제 helper에 복사한 뒤 닫힌 confirmation wrapper를 구성합니다. 내부 helper는 PUBLIC·authenticated·app의 직접 실행 권한을 모두 닫았습니다. 두 번째 DB 세션에서의 실제 재적용은 조정 담당자의 PG 실행으로 확인해야 합니다.

모델 입력 unit은 검증된 DTO를 현재 Case lock cursor에서 받은 뒤, 실제 설치된 그래프 runner가 동일 닫힌 projection을 모델에 전달하는지 비교합니다. 신규 PG의 owner/HQ/store manager 3개 happy path도 실제 DB 원천을 읽는 `ManagerAgentOperationalGraphRunner`와 설치된 `create_agent`/terminal middleware를 사용해 모델 입력을 대조하고 실제 완료 도구와 END를 확인하도록 작성했습니다. 이 PG는 외부 모델 응답만 고정하며, production 공통 조립의 전체 quota·audit·DCM-009 검증을 대신하지 않습니다.

## 최종 국소 검증과 동결

- 관련 unit 8파일: **89 passed, 1 warning in 6.80s**, exit 0입니다. warning은 기존 FastAPI/Starlette test client의 httpx 전환 안내입니다.
- 소스 mypy 7파일: `Success: no issues found in 7 source files`, exit 0입니다.
- Ruff 13파일: `All checks passed!`, format `13 files already formatted`, exit 0입니다.
- confirmation 12건 + followup 14건: **26 tests collected in 6.58s**, exit 0입니다. 실행 결과가 아닙니다.
- source/test/docs는 이 기록 뒤 동결합니다. DB/DDL/브라우저 실행이나 커밋은 없습니다.

조정 담당자는 새 PG 파일과 영향 PG를 실행한 뒤, 별도 pytest 세션에서 같은 DB의 migration 재적용과 새 PG를 다시 확인해야 합니다. 이는 app 함수를 남기는 fixture의 두 번째 적용 함정을 실제로 검증하기 위한 절차이며, 여기서는 수행하지 않았습니다.
