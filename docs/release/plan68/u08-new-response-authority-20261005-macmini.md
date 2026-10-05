# U08 새 직원 응답의 커밋 권한 경합

기준f9073c52의 신규 `candidate_response`는 artifact를 stage한 뒤 현재 직원 권한을 마지막으로 확인하지 않았다. 실제 membership/employment UPDATE 행을 잡은 상대 writer가 아직 커밋하지 않았는데201 receipt가 저장됐고, 반대 순서에서도 상대 권한 변경이 직원 접수 commit을 기다리지 않았다. [RED](evidence/response-authority-20261005/red.txt) **18 failed**: 3response ×2authority행 ×2순서 actualPG12, 같은 트랜잭션 staged revoke/hold DBfree6. 모두 baseline 실패 원인을 확인했다.

기존 `_self_access(...hold_authority_until_commit=True)`를 **새 응답 insert 뒤 같은 transaction**에 적용했다. 기존 membership/employment 양성 행 잠금·native55P03→409 정책을 재사용했다. row-holder-first는 receipt/Case/effects rollback0변경, command-first는 실제 `pg_blocking_pids`에서 권한 UPDATE가 receiptcommit 뒤에 진행함을 확인했다. 신규 역할·권한·테이블·보안 grant0. 과거 정확 receipt replay의 원 command/hash/current authority 계약은 그대로다.

[GREEN](evidence/response-authority-20261005/green.txt) **209 passed/0 skipped**,88.10s, 실제 postgres app-role. 관련 staff self API/withdrawal/objection/current authority/source-after-wait/review/replay/subject scope 센서를 포함한다. [source SHA](evidence/response-authority-20261005/source-manifest.json). [정적 게이트](evidence/response-authority-20261005/static.txt) exit0/1939formatted/mypy742. Starlette deprecation 경고1 보존. 최초정적검사 import정렬 실패는 코드/기대 약화 없이 정렬하고 다시 통과했다.

단일 runner와 기존55468테스트 profile 재사용. browser/API 실제 직원응답 경로는 다음 근무 확정 수직 인수에서 다시 확인할 대상이며 현재 이 결과를 browser/실 로그인/운영 검증으로 바꾸지 않는다. 이전 [통합실패](u08-full-failure-repairs-20261005-macmini.md)는 수정 후 전체재실행 전 상태다. U08 전체/M3/49작업/21요구·LOCAL/PILOT/EXPAND gate 미승격. 근무확정→실제 직원 read/receipt 복구, 일부 가능 시간 조정/당사자 확인 및 이후PLAN68 요구를 계속 구현한다.
