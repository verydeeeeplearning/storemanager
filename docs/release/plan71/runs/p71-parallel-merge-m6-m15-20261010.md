# PLAN71 병렬 흐름 통합 기록 (m6, m9, m15, m19)

**날짜**: 2026-10-10
**작업 위치**: W `C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저` (미커밋)
**통합 담당**: Claude. 병렬 흐름은 각자 W 후보의 복사본 작업 트리와 전용 PG DB에서 구현했고, 통합 담당이 3-way 병합으로 W에 합쳤습니다.

## 1. 기준 후보

| 후보 | manifest | 파일 수 | digest | 검증 |
|---|---|---|---|---|
| m6 | `tmp/p71-base-m6-manifest.json` | 328 | `c216bb4c540634b56b7492c3450956a8649a3677bf270e7444e79d41453992b1` | 4절 |
| m9 | `tmp/p71-base-m9-manifest.json` | 397 | `25c93db30c615f5b2c22ba62d9fb1931d11404fc3b0ac2ff53bc0d0814492906` | 4절 |
| m15 | `tmp/p71-base-m15-manifest.json` | 448 | `5b174b1ba7858f039d012ac462c9c25193da76ba0cfa4500e178aa517e3db23e` | 4절 |

서로 다른 후보의 통과 수를 합산하지 않습니다. 각 후보의 수치는 그 후보에서 실행한 결과입니다.

## 2. 병합한 흐름

| 단계 | 흐름 | 기능 | 기준 | 새 migration |
|---|---|---|---|---|
| m6 | p7e | PLAN70 7.9 목표 진척(P71-F002 일부) | cand4 | 없음 |
| m6 | f030 | P71-F030 후보 1: 요건 정보가 없으면 '확인 필요' | fmerged | 0200 |
| m6 | customer | P71-F035 후보 1: 고객 사건 재오픈 신호 검증 | fmerged | 없음 |
| m6 | platform | P71-F052 매장 등록 업종 전송, P71-F049 연결 목록 읽기 모델 | fmerged | 없음 |
| m6 | ops | P71-F034·F032 수기 주문·입고 기록 검증, P71-F044 기간 고정 지점 비교 | fmerged | 0206, 0207 |
| m6 | field | P71-F016 사진 원본 열람·재확인 사유, P71-F020 '기록 없음' 후보 | fmerged | 없음 |
| m9 | p7a | PLAN70 7.1~7.3·7.6·7.7 반복 책임 부모·회차·조회·중지·웹 | cand4 | 0192, 0193 |
| m9 | gov | P71-F060·F061 매니저 자료의 반환·파기 종류 | p7emerged | 0211 |
| m9 | p7c | PLAN70 7.4·7.5 직원 연락 준비·결속 v3·야간 보류 | cand4 | 0196~0198 |
| m15 | billing | P71-F056 유료 기능 서버 가드(F07·F08·F10), P71-F057 카드 교체 뒤 청구 NOT_SENT 결함 수리·매장 확정 opened 이벤트 | m6 | 없음 |
| m15 | f030b | P71-F030 후보 2: 공고 개정 반영(제자리 개정과 이력 표), 지원분야 오분류 수리 | m6 | 0216, 0217 |
| m15 | fixops | 수기 점검 판정이 점주 예외·에이전트 사실·도구에 반영되지 않던 결함, 브리핑·대시보드 지표 기간 혼합 | m9 | 없음 |
| m15 | f007l | P71-F007 활동 화면 승인 링크(`/inbox`) 결함, 활동 링크 전체 라우트 대조 시험 | m9 | 없음 |
| m15 | f025 | P71-F025 마진 원인 설명 근거 검증기를 `manager_answer` 경로에 연결 | m9 | 없음 |
| m15 | f019w | P71-F019 네이티브 직원 연락 회신이 매니저를 깨우지 않던 결함 | m9 | 0224 |
| m19 | p7h | PLAN70 7.8·7.10 기본 아침 점검(플래그 기본 꺼짐), 회차 결과의 목표 진척 연결 | m9 | 0218~0220 |
| m19 | f040 | P71-F040 후보 1: 캠페인 기회의 재고 단위 합산 결함(단위가 섞이면 총량을 비우고 계획 생성 거절) | m15 | 없음 |
| m19 | f038 | P71-F038 후보 1: 수신거부 반영(계획 시 수신거부율 재계산, 철회 고객이 있는 멱등 재생 거절, 동기화가 수신거부를 해제하지 않음) | m15 | 0226 |
| m19 | f017 | P71-F017 후보 2: 사고 화면의 사실 추가·직접 인수 버튼, 화면과 백엔드 역할 판정 통일 | m15 | 없음 |

병합 뒤마다 `web/lib/api/generated.ts`를 다시 만들고 `--check`로 current를 확인했습니다. 폰트 서브셋 `--check`도 일치했습니다.

## 3. 통합 중 고친 결함

1. `src/infrastructure/evaluation/manager_admission_scenario.py`의 격리 연결 래퍼가 커넥션 팩토리 결과를 `with` 밖에서 붙잡았습니다(`test_connection_factory_contract` 실패). 래퍼를 `@contextmanager`로 바꾸고 `with app_factory() as conn:` 안에서 loopback·DB 이름을 확인합니다. 단위 시험의 가짜 연결도 psycopg 연결처럼 `with` 종료 시 닫히도록 맞췄고, 거절 시 연결이 닫힌다는 단언은 유지했습니다.
2. `test/integration/test_member_role_change_pg.py`가 control plane에서 제거된 `list_stores`를 호출해 4건이 실패했습니다(커밋 ab7a4287 이후 기존 결함). 매장 목록은 `PostgresProductApprovalService`로 읽습니다.
3. field 흐름 CSS의 `2px` 간격 원시값 2개로 간격 원시값 상한(160)을 넘었습니다(162). 상한을 올리지 않고 `var(--s-1)`로 바꿨습니다.
4. platform 흐름의 `PROVIDER_LABEL`이 라벨 센서 밖에 있었습니다(28 > 27). 백엔드 `PosProvider`와 대조하는 쌍을 등재했고, 그 결과 `pos_partner`가 원문으로 보이는 결함을 찾아 'POS 제휴사' 라벨을 추가했습니다. 'CODEF'는 한글이 없어 '코드에프(CODEF)'로 바꿨습니다.
5. P7A의 새 표 2개와 P7C의 직원 연락 표 4개를 `MANAGER_TABLE_DISPOSITION`에 분류했습니다. P7A 부모 표는 옛 반복 책임과 같이 반환하고 파기는 보류합니다. 이를 위해 반환 원천과 파기 열거에 추가했고, 실제 수락 경로로 만든 부모가 반환 파일에 DB와 같은 개수로 담기는지 PG 시험을 RED→GREEN으로 추가했습니다. 직원 연락 표는 결원 연락 선례대로 승인·발송 경계 소유로 제외했습니다.
6. billing 흐름이 지적한 QA 시드 순서: 고객 문의(F08)가 유료 기능이 되어, 결제 준비 전에 API 시드를 하면 403이 됩니다. `seed_qa_screens.py`의 `main()`이 결제 준비를 먼저 하도록 고쳤고 순서 시험을 RED→GREEN으로 추가했습니다.
7. f007l이 활동 문장 표를 `ACTIVITY_LABELS`로 export하면서 라벨 센서에 처음 잡혔습니다. 두 단계 표라 `Pair`로 읽지 못하므로, 백엔드 `ActivityEntry.label`을 종류·상태별로 만들어 웹 표와 비교하는 센서를 추가했습니다.
8. 병합 도구 결함: `git show HEAD:<경로>`가 `[[...operation]]`의 `...`를 범위 문법으로 해석했습니다. `git cat-file blob`으로 바꿨고, 이 결함이 닿은 platform 병합 파일은 원본과 같음을 diff로 확인했습니다.

## 4. W 검증 결과

| 후보 | PG(파일 수) | unit·harness | 평가 PG | 웹 vitest | typecheck·eslint |
|---|---|---|---|---|---|
| m6 | 535 passed, 1 error(PG 공유 잠금 부족, 같은 파일 재실행 9 passed) (52) | 8208 passed, 1 failed(라벨 표 28 > 27, 3절 4로 수리 뒤 harness 826 passed) | 3 passed | 3561 passed, 1 failed(간격 원시값, 3절 3으로 수리) | 통과 |
| m9 | 926 passed (92) | 8308 passed, 4 skipped, 1 xfailed | 3 passed | 3615 passed | 통과 |
| m15 | 999 passed (102) | 8392 passed, 4 skipped, 1 xfailed | 3 passed | 3620 passed | 통과 |

m6의 웹 재실행에서 `StaffSchedule.acknowledgement.test.tsx` 1건이 harness와 동시에 돌 때 버튼을 찾지 못했습니다. 단독 3회와 m9·m15 웹 전체 실행에서는 통과했습니다. 부하 의존 플레이크로 보지만 원인은 확인하지 않았습니다.

## 5. 남은 일

- 브라우저 시험과 `verify:full`은 아직 실행하지 않았습니다. Phase 7 품질 게이트에서 반복 책임 접수·조회·중지, 연락 승인, 목표 진척, 활동 링크, `/ops` 체크리스트(사진 보기·사유 입력칸), `/work`(내 점검 결과), `/ops/attendance`(기록 없음 후보), 연결 목록, 매장 등록 업종, 고객 사건 화면을 확인합니다.
- `MANAGER_NATIVE_ROUNDS_ENABLED`와 `MANAGER_MORNING_CHECK_ENABLED`는 기본 꺼짐이며, e2e 하네스에서 켜는 곳이 없습니다. 반복 책임 Playwright를 의미 있게 실행하려면 e2e 환경에서 켜야 합니다.
- 사용자 결정 항목은 별도 목록으로 모았습니다.

## 6. 근거 문서

- 흐름별 보고서(설계, RED·GREEN 명령과 결과, 사용자 결정 질문, 통합 시 주의): `docs/release/plan71/stream-reports/stream-<흐름>-20261010.md`. 로컬 시험 DSN의 비밀번호는 `<local-test>`로 가렸습니다.
- 기능별 A단계 조사(64개 기능, source·compute·prepare·act·verify·화면 대조): `docs/release/plan71/astage/astage-<영역>-20261010.md`.
- 사용자 결정이 필요한 항목 목록: `docs/release/plan71/pending-user-decisions-20261010.md`. 각 흐름은 결정 지점에서 보수적인 쪽(기본 꺼짐, 거절, 외부 효과 없음)으로 구현했습니다.
- m19(p7h, f040, f038, f017 병합)의 검증 결과는 이 문서의 7절에 추가합니다.
