# C01 완료 확인 수리 — 2026-10-10

후보: p71-p6-fix1-20261010 · [후보 manifest](p71-p6-fix1-manifest.json) · 아직 C01/Phase6 완료가 아닙니다.

## 고친 원인

1. 완료 확인 원천의 store_id가 UUID 객체로 돌아와 문자열 영수증과 불일치했습니다. 다른 원천과 같이 SQL projection을 text로 맞췄습니다. actor·날짜·payload hash 검사는 유지했습니다.
2. 전체 Case와 receipt를 잠근 뒤 서비스 actor로 사람 확인을 재조회했습니다. 기존 per-target 원래 접수자 결속 뒤,할당 전에 원천을 재검증합니다. 전체 잠금 순서·lease/CAS·현재 역할과 원자 rollback을 유지했습니다.
3. DB operational wake 허용 목록에 완료 확인 원천이 없었습니다. forward0191은 기존 predicate가 정확히 한 번 있는지 검사하고,canonical Case matcher가 참인 완료 확인만 추가합니다. 나머지 guard와 함수 identity는 보존합니다.

시험에서는 bare GUC만으로 비공개 확인을 읽지 못함을 유지하고,실제 human access session으로 허용된 조회를 검사합니다. ScriptedChatModel의 실제 model.calls로 호출 수를 확인합니다. 마감 알림의 철회 fixture는 정본 revocation_epoch를 한 번 증가시킵니다.

## 실제 결과

| 실행 | 결과 |
|---|---|
| UUID 수정 후 focused PG,session64017 |4 failed·11 passed·42.87초·exit1. actor 문맥의 다음 결함을 확인 |
| actor 문맥·fixture 수정 후 focused PG,session16540 |4 failed·11 passed·43.49초·exit1. DB 원천 허용 목록 누락을 확인 |
|0191 포함 focused PG,session75240 |**15 passed·47.98초·exit0** |
| 관련 단위 |**40 passed·4.10초**,Ruff 통과 |
| 독립 코드 검토 | GPT-6.1 Sol,범위 내 blocking findings 없음. 실행 완료 판정을 대신하지 않음 |

집중 PG는 `test/integration/test_manager_confirmation_wakeup_pg.py`와 `test/integration/test_manager_agent_deadline_service_pg.py`입니다. 점주/본사/매니저의 실제 확인→새 run→완료,현재 부정 확인·역할 철회·중지·만료·위조 확인·원자 rollback을 검사합니다. 원본 로그는 W의 `tmp/plan71-confirmation-deadline-focus*.log`입니다. [마지막 출력 사본](c01-focus3-20261010.txt)을 보존했습니다. 실패 후보의 숫자와 통과 후보 숫자를 합산하지 않습니다.

**0191 성공 적용 hash:** `9780ABDC9513D28C14B34E2FEF78B308E4828C00DEE9F96B930E3962D1E8B386`. 앞으로0186~0191은 수정하지 않고 SQL 변경은 새 forward migration으로 작성합니다.

남은 일은 같은 후보의19개 PG 파일 재검증,브라우저 DB forward migration과 native6개 spec,verify:full,6.1~6.9 요구 감사입니다. 외부 모델·고객·실발송 검증으로 해석하지 않습니다.

