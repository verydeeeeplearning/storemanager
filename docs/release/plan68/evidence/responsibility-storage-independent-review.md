# 책임 초안 저장 독립 리뷰 — 2026-10-03

사용한 [oh-my-codex:code-review SKILL.md](C:/Users/aquap/.codex/plugins/cache/oh-my-codex-local/oh-my-codex/0.18.6/skills/code-review/SKILL.md)의 두 독립 lane을 재사용했다. 동일 작업에 대해 code-reviewer가 계약·보안·품질을, architect가 경계·확장·트레이드오프를 검토했다. 두 lane 모두 공유 파일을 변경하지 않았고 PG 시험은 primary가 실행했다.

## 범위와 최종 판단

7개 파일: 책임 저장소, migration0142, composition parts/public export, 책임 PG·composition 시험, conftest의 table inventory. 기존 변경의 전체 PR 리뷰가 아니다.

- code-reviewer: **APPROVE**, 최종 잔여 finding 0.
- architect: **CLEAR**, 책임 초안 create/get/replay와 PROPOSED→STOP_REQUESTED CAS의 로컬 증가분에 한정.
- 종합: **로컬 증가분 APPROVE**. 전체 lifecycle·Decision adapter·K02·worker·UI·PLAN68 또는 merge/출시 readiness에 대한 승인으로 확장하지 않는다.

## 발견한 문제와 조치

1. HIGH: raw app-role UPDATE가 command/audit 없이 중지 상태를 쓸 수 있었다. INSERT/UPDATE에 deferred constraint를 추가해 COMMIT 시 exact command snapshot·event scope/version/type/occurred_at/policy/payload_ref와 실제 caller가 결속되도록 했다. raw app SQL INSERT/UPDATE의 실패·원본 보존을 실제 PG로 검증했다.
2. HIGH: matching responsibility/command/event triplet을 직접 써도 오래된 정책이나 잘못된 hash를 사용할 수 있었다. 기존 delegation writer의 stream lock과 canonical policy row를 사용하는 `app.require_current_manager_policy`를 앱·DB가 함께 호출한다. 신규 INSERT에는 현재 policy를 요구하고 기존 초안의 중지는 이후 정책 변경과 독립적으로 허용한다. raw stale-version/wrong-hash triplet의 전체 rollback을 실제 PG로 검증했다.
3. LOW: 새 composition 시험의 줄 길이. 포맷을 수정하고 관련 Ruff를 통과했다.

두 reviewer가 각각 최종 delta를 다시 검토했다. primary의 최종 [회귀 XML](responsibility-storage-final.xml)은 227 passed/0 skipped다. 독립 lane의 정적 점검은 이 PG 결과를 대신하지 않는다.

## 후속 구현에서 유지할 경계

Broad Responsibility 포트의 참조가 있다는 사실은 전체 lifecycle 인수가 아니다. ACTIVE·PAUSED·STOPPED·COMPLETED를 DB allowlist에 추가하려면 typed canonical acceptance/wakeup/control/completion owners와 실제 caller를 함께 연결해야 한다. 단순 CHECK 완화나 임의 ref 등록은 허용 근거가 아니다.

현재 보존은 유한한 proposed metadata의 수명이다. 활성 업무의 lifetime·최소 감사·tombstone·legal hold·파기는 별도로 정의해야 한다. 현재 draft builder의 대화/메시지 flag를 독립 소비자 admission으로 해석하지 않는다. feature policy binding과 proposed event 명칭은 실제 producer를 연결하기 전에 검토한다.

전체 gate는 [verify:full 로그](responsibility-storage-full-gate.log)의 기존 lint182건에서 중단됐다. [포트 센서](responsibility-storage-port-reachability.xml)도 Decision adapter 부재로 실패한다. 이를 면제·대상 축소·완료 선언으로 가리지 않았다.
