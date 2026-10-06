# 직원 근무 요청의 DB 개인정보 경계 — 2026-10-06T06:27:08.091645+00:00

직원 세션의 원시 DB 조회에서 전체 후보 목록·순위·비공개 검토 사유를 숨겼다. 현재 소속·매장·재직을 확인한 직원은 본인의 응답·철회·검토 요청만 읽고 저장한다. 후보 여부/응답 가능 여부와 본인 검토 결과는 별도의 최소 필드 조회로 제공한다. 기존0063과 저장 원본은 그대로 보존하며0167의 restrictive 정책을 기존 permissive 정책과 AND한다. 조회 함수를 호출할 때도 현재 소속을 확인하고 원문·순위·다른 직원·검토자·검토 사유를 반환하지 않는다. 기존 backend app의 내부 tenant-only 작업 세션은 기존 계약을 유지한다.

실제 PG owning12건은 app/authenticated 직원의 비공개 SELECT 차단, 정상 본인 후보/검토 결과, 소속 철회·퇴사·역할/매장 변경, permissive 정책 추가, private snapshot INSERT 위조, 임시 테이블 shadow를 확인한다. 권한 경합·Case 대기 시험의 관찰 범위를 직원에게 실제 허용된 행으로 맞췄으며 별도 관리자 관찰의 비공개 원본 전체 불변 검사와 실제 잠금 대기·55P03·원자 rollback 검증은 유지했다. [정확한 gate·실패·원 소스](evidence/artifact-privacy-20261006/qualification.json)와 [보존 지도](evidence/artifact-privacy-20261006/retention-map.json)를 따른다. 동일 source digest는 `3dc7dba4a2627c94db327261072cccfd9895e66932a8c9492a5ecd90bdc9b3ed`이다.

실제 브라우저에서는 기존 직원 달력·승인된 APP 원문·응답을 유지한 채 직원 검토 요청201→점주 검토 저장201→직원 새로고침 후 본인 결과를 확인했다. 다른 직원은403/404이고 직접 app/staff SQL에서도 비공개 행0이다.320/375/390 화면을 보존했다. 기존 확정v8/명시 ACK/전체 graph_runs/근무/APP receipt·본문은 불변이다. 신규 모델·문의 발행은 없고 원시 개인정보를 모델에 보내지 않았다.

최종 정적1983/mypy753 및 관련·harness의 실제 수치는 qualification의 실행 결과를 따른다. 웹/E2E/직원 prototype882파일은 이전 wholeweb3319pass6skip 시점과 동일하며 현재 wholeweb를 새로 실행했다고 표시하지 않는다. native/경합/관련 수는 중첩이므로 합산하지 않는다. 초기 fixture·repeat migration·시험 관찰 범위 오류를 실제 제품 RED와 구분해 모두 보존했다.

이 변경은 F03 artifact 직원 경계의 국소 인수다. K15 전체 대화·근거·checkpoint·trace의 inventory/retention/purge, 나머지 preexisting raw staff table privacy, 부모 책임/K07, legacy/접수 reload UX, 최신 literal full과49작업·21요구·M3+/전체 gate는 계속 미완료다. [PostgreSQL16 RLS 공식 계약](https://www.postgresql.org/docs/16/ddl-rowsecurity.html)에 맞춘 restrictive 정책이며 추가 실제 사용자 보안 권한·운영 데이터·외부 서비스 없이 승인된 합성 DB만 사용했다. 전체 구현을 계속한다.
