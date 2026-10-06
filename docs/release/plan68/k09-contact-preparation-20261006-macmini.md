# K09 실제 문의 준비와 제품 API — 2026-10-06T03:10:08.634355+00:00

이 기록은 로컬 WIP다. 현재 selected mgr01/F03 source→불변 APP 문의 준비→정상 제품 API/기본 source builder를 검증했다. 실행 연결·승인·재개·APP 게시·후속 카운터·부모 제어·최종 완료는 다음 구현이며 전체49/21/M3+·LOCAL/PILOT/EXPAND·외부holds를 승격하지 않는다. clean literal full은 contact 계약 묶음 종료 때 남는다.

`PostgresManagerContactPreparations`는 현재 사람 권한을 재결속하고 기존 `selected_in_transaction`으로 실제 현재 판단을 검증한다. Case/correlation을 먼저 잠그고 schedule cycle과 정확한 기존 직원 membership/employment/자격을 같은 app-role 트랜잭션에서 확인한다. available/partial/unavailable/withdrawal 기존 응답이 있으면 새 준비를 막는다. 문의는 transactional human APP·최초1·후속0/1·최대10명·2000자·명시 시간/기한이며 같은 명령의 인원·본문·시각 변경은 새 검토를 요구한다. 최초 source는 실제 intake/tick/사람 confirm이며 Case/decision을 만들어 넣거나 준비 중 Case를 승격하지 않았다.

0164의 불변 준비 표에는 공개 preview와 운용 식별자/해시, 정확한 효과 payload만 저장한다. 비공개 selected decision 필드의 복사를 DB CHECK로 막고, 재시도는 현재 원천과 전체 child payload/step/hash를 재구성해 대조한다. source deadline/Case stop/후보 권한 변경은 새 준비를 차단하며 최초 준비는 approval/outbox/notification/shift 및 Case를 변경하지 않는다. 새 표에는 기존 app의 동일 tenant-RLS SELECT/INSERT만 주고 새 사람/서비스 principal이나 기존 표의 권한은 넓히지 않았다.

정상 `POST /v1/vacancies/{vacancy_id}/contact-preparations`는 검증된 caller를 발신자로 묶는다. 직원 작성403, ambiguous/중복/발신자 조작422, 변경한 동일 키409, source 조립 부재503을 실제 HTTP로 확인했다. 기본 제품 builder 시험의 설치 artifact manifest와 모델은 합성 고정 fixture이며 내부 source/access/repository는 실제 소유자가 실행한다. API의 `unavailable`은 기록만 있다는 뜻이며 승인이 접수되거나 직원에게 전달됐다는 표시가 아니다. 생성 웹 OpenAPI 계약을 정상 도구로 동기화했다.

실제 owning RED15fail→15pass, 추가 경계 RED2fail2pass→source/time 포함40pass, API RED10fail→API+저장28pass 후 최신 관련 **104pass/0skip131.86s**다. 이 수는 중첩되므로 합산하지 않는다. 실제 native pg_blocking_pids로 준비 선점이 Case stop/직원 권한 쓰기를 커밋까지 막고, 이후 새 준비가 거부됨을 확인했다. 반대 순서의 미커밋 직원 권한 변경은 NOWAIT로 거부한다. 원 응답 제외시험의 prior reply는 합성 저장 fixture이며 그 자체로 직원 응답 API 전체 흐름을 인수한 것은 아니다.

최초 RED1의0163 DuplicateFunction15 setup errors는 owning RED로 세지 않는다. CREATE OR REPLACE로 함수 검사를 유지하며 재적용을 고쳤다. 첫 public shape 확장 GREEN2의 JSON 연산자 우선순위40 setup errors도 원문·수정 전 SQL을 보존하고 괄호로 수리했다. static1972files/mypy749 및 전체harness735pass2skip, 최신 wholeweb/type/OpenAPI는 각각 실제 명령 결과를 따른다. Python3.14 pool 종료 deallocator 출력은 실제 exit0와 구분해 원문에 남겼다. 센서·assertion·budget 제한을 완화하지 않았다.

[실제 명령·SHA·정확한 한계](evidence/contact-preparation-20261006/qualification.json), [원문/소스 무손실 보존](evidence/contact-preparation-20261006/retention-map.json). 다음은 immutable runtime link와 default queue/resolver/stager의 Case-first source guard이며, generic contact marker의 승인/dispatch는 계속 닫는다. 이어서 owner approval/nonce resume→APP 본인 화면→응답/최종 근무/명시적 확인과 K10 부모 barrier, legacy 호환, 후속 M4~M6를 계속한다.
