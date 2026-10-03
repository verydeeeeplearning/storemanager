# PLAN68 현재 권한·사건 저장 구현 — 2026-10-03

후속 책임 초안/중지 요청 구현과 현재 미완 목록은 [최신 책임 저장 기록](responsibility-storage-implementation-20261003.md)을 따른다. 아래 내용은 사건 저장 증가분 당시의 검증·다음 작업이다.

2026-10-03 10:11 UTC 기준. 전체 목표는 [실행 대장](implementation-status.json)의 48개 기반 작업·20개 요구, [확장 대장](expanded-acceptance-matrix.json)의 SMB/PLUS·Seamless 인수 전체다. 이번 기록은 현재 권한을 검증하는 metadata 접근 경계와 사건 저장의 추가 진행이며 전체 완료가 아니다.

## 이번 구현

- [현재 권한 경계](../../../src/infrastructure/persistence/manager_repository_access.py): 정확한 app DB role을 요구하고, 사람은 실제 active membership row·현재 역할·매장 범위를, 서비스는 기존 proactive credential·epoch·audit chain을 매 호출마다 다시 검증한다. canonical human/store helper와 proactive service resolver를 재사용한다.
- Human `authorization_ref`는 `membership:<row UUID>`·epoch0, service는 `proactive-credential:<operator version>`·현재 service epoch로 서버에서 생성한다. 이 값은 비밀 인증토큰이 아니며 event origin actor·모델 출력·오래된 참조가 호출자를 대신하지 않는다.
- [사건 저장소](../../../src/infrastructure/persistence/manager_event_repository.py): 동일 source delivery를 직렬화하고 원본을 반환한다. transport event ID/관측 시각 외의 변경은 충돌로 거절한다. 독립 app-role 저장소에서 재조회된다.
- [migration0141](../../../src/infrastructure/persistence/migrations/0141_manager_events.sql): actor-bound current scope RLS, store/tenant FK, immutable metadata와 source unique key. origin actor와 실제 recorded_by를 분리하고 raw body를 저장하지 않는다. app/PUBLIC/일반 authenticated에 UPDATE·DELETE 권한을 주지 않는다.
- 보존 정책과 기간은 명시 설정을 요구한다. 만료 metadata는 app 조회에서 제외하고 동일 source 재전달로 만료를 늘리지 않는다. 1년 상한은 기술적 한도이며 법적 보존기간의 확정이 아니다. 실제 반환/파기·minimum audit/tombstone은 K15와 후속 연결 인수다.
- [원천 식별자](../../../src/domain/entities/manager_events.py)의 `manager_source_event_id`: tenant·store·source·영업일·원천 행·버전·사건 종류를 결속한다. 같은 자연 행 ID를 쓰는 두 매장이 서로 다른 사건으로 저장되는 실 PG 회귀를 추가했다. 영업일은 원천 자료에서 명시적으로 받으며 UTC 전송 시각에서 추정하지 않는다.
- Composition에 `build_manager_event_repository`와 public export를 연결했다. 현재 conversation 또는 message-processing 설정 아래 저장 부품을 구성하며 source consumer를 시작하지 않는다. intake off / processing on의 저장소 구성도 검증했다.

## 검증과 독립 리뷰

| 검사 | 결과 | 근거 |
|---|---|---|
| 최종 event/source identity·private intake/processing/API/RLS·domain/composition/pool/architecture | 195 passed, 0 skipped | [최종 XML](evidence/manager-events-final.xml) |
| 영향받는 Python ruff/check·format | 10개 파일 통과 | source·composition·새 테스트·conftest |
| 전체 mypy | 652 source files 통과 | 최종 후보 기준 |
| 포트 도달 센서 | 1 failed: Decision·Responsibility 두 adapter 없음 | [센서 XML](evidence/manager-events-port-reachability.xml) |
| `pnpm run verify:full` | 기존 문서/tmp generator lint182건에서 exit1 | [전체 명령 로그](evidence/manager-events-full-gate.log) |
| 두 독립 리뷰 | code-reviewer APPROVE + architect CLEAR, local increment | [리뷰 기록](evidence/manager-events-independent-review.md) |

실 PG는 기존 전용 `127.0.0.1:55468/storeos_plan68_intake`와 app role을 사용했다. `STOREOS_REQUIRE_PG=1`·세 test DSN과 conftest advisory lock을 유지했다. migration과 원천 식별자 변경 후 최종 묶음을 다시 실행했다. session12168·63953·94562·57401은 모두 terminal이며 이 작업의 running test handle은 없다.

리뷰의 최초 source-ID 충돌 우려를 식별자 factory와 다매장 회귀로 보완했다. 두 lane의 최종 판단은 이 로컬 저장 구현에만 적용되며, 전체 merge/출시 readiness나 원천 producer 인수로 확장하지 않는다. 기존 전체 gate의 실패를 lint 대상 축소·미완 포트 면제·테스트 변경으로 가리지 않았다.

## 다음 구현과 유지할 인수 조건

1. Responsibility·Decision 실제 저장 어댑터를 연결한다. 정책·사용자 접수·예약·중지·완료·현재 basis/admission의 참조는 해당 canonical owner에서 검증해야 한다. 불명확한 ref를 새 권위 레지스트리에 등록해 검증을 대신하지 않는다.
2. 장기 책임·판단이 event ID에 의존하기 전에 metadata 만료 이후 minimum-audit/tombstone·재조회 의미를 구체화한다. 만료된 이벤트를 계속 읽거나 조용히 재생성하지 않는다.
3. mgr01 catalog/instruction/tool/artifact/sensor와 실제 message/intent worker·복구를 연결한다. 저장 부품의 조립만으로 기존 intake readiness를 올리지 않는다.
4. 첫 K07 실제 writer/normalizer는 canonical source-ID factory를 사용하고 자료 commit과 사건 전달의 원자성/복구를 입증한다. source admission과 message intake는 별도 수명으로 제어한다.
5. 이후 매니저 UI와 M2~M6, SMB/PLUS의 각 실제 자료·연동·실행·성과·기능 간 인수를 계속한다.

현재 명시적 미완: Responsibility·Decision adapters, actual source publication/inbox consumption, model/intent consumer와 Case/책임 접수, UI, 실제 재개·선제 보고·개선·음성·운영 및 확장 전체. K07/K08과 전체 요구·LOCAL/PILOT/EXPAND를 이번 metadata 구현으로 완료 처리하지 않았다.

작업 상태는 **완료2 / 진행6 / 검증중1 / 미착수39**다. 이전 [메시지 처리 기록](message-processing-implementation-20261003.md)의 검증·남은 범위를 유지한다. GCP·Kakao·LAB·시크릿 관련 기존 보류와 다른 사용자 변경을 보존한다.
