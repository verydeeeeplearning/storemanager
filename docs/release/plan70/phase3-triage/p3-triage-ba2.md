# Phase 3 3.1 분류 확정: 바(제품 판단 뒤 코드 수정) 2조 (D-23/D-35, D-28, D-37, D-42, D-44, D-49)

> 상태: 6개 항목 모두 작성 완료. 읽기 전용 조사이며 시험은 실행하지 않았습니다. 기준 커밋은 `fbb25dc7`입니다.

## 요약 표

| 번호 | 초기 분류 | 확정 분류 | 현재 상태(한 줄) | 처리안(한 줄) |
|---|---|---|---|---|
| D-23 | 바 | 바 (유지) | 운영 점검 판정은 사진을 볼 수 없고, AI 사진 판독 사슬(`build_vision_gateway`, `VisionDriver`, `evaluate_manual_check`, `rendered_result_store`)은 운영 호출자가 0건입니다 | 사용자가 정한 뒤 사슬을 삭제(권고)하거나 연결합니다. PLAN_61 체크 문구 정정은 결정 없이 먼저 합니다 |
| D-35 | 마 | 마 (유지. 사진 부분은 D-23과 같은 건) | `build_okf_openai_vision`은 스모크 스크립트만 부르고 운영 인입은 `build_okf_ingest_vision`을 씁니다. PLAN_61 9.4와 9.4a는 완료로 체크된 채 운영 조립이 없습니다 | `PLAN_32A:144`와 `PLAN_61:1787-1801`의 문구를 정정합니다(결정 없이 가능) |
| D-28 | 바 | 가 (변경: 서버로 가는 내용이 같아 제품 판단이 필요 없음) | `exportBody`는 시험에서만 호출되고, 컴포넌트는 같은 세 필드를 인라인으로 만듭니다 | 컴포넌트가 `exportBody`를 호출하게 연결합니다(약 6줄) |
| D-37 | 바 | 바 (유지. 켜는 값을 GitHub 변수에 등록하는 것은 사람 조치) | `ASSISTANT_CONVERSATION`은 운영 목록 17개에 없고 이력상 한 번도 없었으며, 화면의 질문 버튼은 조건 없이 올라갑니다 | 운영 목록에 추가해 켭니다(권고. 비용과 개인정보 확인이 조건). 늦어지면 닫고 버튼을 숨깁니다 |
| D-42 | 바 | 바 (유지) | 승급 승인이 쓰는 `autonomy_state`를 읽는 코드가 없고, `PolicySnapshot`에 `autonomy_level` 필드 자체가 없어 판정 자율도는 언제나 L3입니다 | 화면·설명을 사실대로 고치고 읽기 연결은 Phase 5 설계 때 정합니다 |
| D-44 | 바 | 바 (유지. 운영자 역할 신설 여부는 운영 담당 결정) | `delegation_policy_revocations`는 운영자 전용 긴급 정지 표이고 읽는 2곳은 실제 발송 경로이며, 쓰는 도구와 절차만 없습니다 | 운영자 긴급 정지 도구와 runbook 절차를 만듭니다. 불변식 센서는 먼저 둡니다 |
| D-49 | 바 | 가 (변경: 개발 하네스 도구라 제품 판단이 필요 없음) | 홈 사본은 레포 사본에 61줄(Write 회수 기능)을 더한 상위 집합입니다 | 레포 사본을 홈 사본과 맞추고 시험 3건을 추가합니다 |

## 사용자 결정 요약 표

| 항목 | 원문 행 | 사용자 질문(한 줄) | 권고안 | 작업 크기 | 상태 |
|---|---|---|---|---|---|
| D-23/D-35 | 678, 690 | 점검 사진을 AI가 읽고 판정을 제안하는 기능을 제품에 넣을지, 점주가 직접 판정하는 현재 방식으로 확정할지 | 선택지 1 삭제 (AI 사진 판독 사슬 전체와 `rendered_results` 표를 지움). 문서 정정은 결정 없이 먼저 가능 | 큼 (선택지 2는 중간, 문서 정정만은 작음) | 완료 |
| D-28 | 683 | 없음 ('가'로 재분류 권고. 서버로 가는 내용이 같아 사용자 결정이 필요 없음) | 선택지 1 연결 (`OrderProposalActions.tsx`가 `exportBody`를 호출) | 작음 (약 6줄과 특성 시험 1개) | 완료 |
| D-37 | 692 | 운영 첫 배포부터 모든 화면의 '무엇이든 물어보기' 질문 버튼을 켤지, 매니저 대화(G68-PILOT)가 열릴 때까지 닫고 버튼도 숨길지 | 선택지 1 운영에서 켠다 (비용 상한과 개인정보 확인을 조건으로). 확인이 늦어지면 선택지 2를 먼저 | 작음 (선택지 2는 중간, 3은 큼). 이름 사전 대조 센서는 결정 없이 먼저 작성 가능 | 완료 |
| D-42 | 697 | 승급 화면에서 점주가 승인하면 에이전트가 사람 확인 없이 판단하는 범위가 실제로 넓어지게 만들지, 지금은 승인 기록만 남기고 화면 문구를 사실대로 고칠지 | 선택지 2 사실대로 고치고 보류 (읽기 연결은 Phase 5 설계 때 '매니저가 레벨을 참조하는가'로 다시 정함) | 작음 (선택지 1은 중간~큼, 3은 큼). 현재 사실을 고정하는 센서는 먼저 가능 | 완료 |
| D-44 | 699 | 사고 때 운영자가 한 회사(또는 특정 기능)의 '승인은 났지만 아직 나가지 않은 발송'을 즉시 막는 긴급 정지 도구를 지금 만들지, SQL 절차 문서만 둘지 | 선택지 1 도구와 절차를 만든다 (절차 문서는 지금 바로 시작, 전용 DB 역할 여부는 운영 담당이 결정). 철회 기능은 점주용이 아니라 운영자용 | 중간 (선택지 2는 작음, 3은 큼). 불변식 센서와 권한 시험은 먼저 가능 | 완료 |
| D-49 | 704 | 보고서 회수 도구의 정본을 레포 사본으로 두고, 더 새로운 홈 사본의 기능을 레포 사본에 옮겨 맞춰도 되는지 ('가'로 재분류 권고. 제품 판단 아님) | 선택지 1 레포 사본을 홈 사본과 맞춘다 (홈 사본은 레포 사본의 순수 상위 집합, 61줄 추가) | 작음 (시험 3건 추가 포함) | 완료 |

## D-23/D-35 사진 판정

**분류.** D-23은 '바'를 유지합니다. AI 사진 판독을 제품에 넣을지는 제품 판단이기 때문입니다. D-35는 '마'를 유지합니다. 다만 D-35의 사진(`build_vision_gateway`) 부분은 D-23과 같은 건이라 같이 결정하고, `PLAN_32A` 부분(`build_okf_openai_vision`)은 문서 정정으로 먼저 닫을 수 있습니다.

**사용자에게 물을 질문.** 점검 사진을 AI가 읽고 통과·미이행 판정을 제안하는 기능을 제품에 넣으시겠습니까, 아니면 지금처럼 직원이 올린 사진을 점주가 직접 보고 판정하는 방식으로 확정하시겠습니까?

**현재 상태 (HEAD `fbb25dc7`, 확인).**
- 직원이 사진을 올리고 점주가 직접 판정하는 경로는 운영에 있습니다. 올리는 쪽은 `src/infrastructure/api/operations.py:1435` `submit_manual_check`, 판정하는 쪽은 `:1502` `judge_manual_check`이고, 화면은 `web/components/ManualCheckSubmit.tsx`, `web/components/ManualCheckJudge.tsx`입니다. 이 판정은 사람이 누르는 버튼입니다.
- 운영 점검 판정 `standard_check_judge`(`src/infrastructure/agents/work_engine_judges.py:61`, 조립 `src/infrastructure/composition/runtime.py:2463`)는 사진을 볼 수 없습니다. 입력인 `Observation`(`src/domain/interfaces/ports/sense.py:25`)에 요약 참조, 신호, 사실 목록만 있고 사진 참조나 이미지 필드가 없기 때문입니다. `work_engine.py`, `judge_against_standard.py`, `standard_judge.py`에서 photo, image, vision을 검색했을 때 0건이었습니다.
- AI 사진 판독 사슬은 운영에서 부르는 곳이 0건입니다. 사슬은 `build_vision_gateway`(`src/infrastructure/composition/parts.py:3079`), `VisionDriver`(`src/infrastructure/drivers/vision.py:41`), `evaluate_manual_check`(`src/application/use_cases/evaluate_manual_check.py:33`), `PostgresRenderedResultStore`(`src/infrastructure/persistence/rendered_result_store.py:49`) 순서로 이어집니다. `VisionDriver(`는 시험에서만 만들어지고, `evaluate_manual_check`와 `manual_check_judge`(`work_engine_judges.py:34`)의 `src` 호출자는 없습니다.
- 두 부분의 관계는 다음과 같습니다. `build_vision_gateway`는 사진을 읽는 모델 연결을 만들고, `VisionDriver`가 그 연결로 판독하며, `evaluate_manual_check`가 판독 결과를 `rendered_result_store`로 저장합니다. 따라서 `rendered_result_store`와 `rendered_results` 표는 이 사슬의 저장 쪽입니다. Phase 2가 이 저장소와 표를 남긴 이유는 두 곳에 적혀 있습니다. `src/infrastructure/persistence/migrations/0177_plan70_drop_unused_db_objects.sql:14`는 '보류한 사진 판정(B6f)과 묶여 있다'고, `docs/release/plan70/phase2-manifests/p2-manifest-a2.md:413`은 '소비자 쪽이라 같은 시기에 결정하도록 순서를 맨 뒤에 두었다'고 적습니다. 표에 접근하는 코드가 저장소 파일 하나뿐이라, 사슬을 어떻게 할지 정하기 전에는 표만 지울 수 없습니다.
- D-35의 `PLAN_32A` 부분은 별개입니다. 운영 문서 인입은 `build_okf_ingest_vision`(`parts.py:1666`, 호출 `runtime.py:3989`)을 쓰고, 계획서가 '실배선'으로 적은 `build_okf_openai_vision`(`parts.py:1752`)은 `deploy/local/ingest-worker/smoke_vision.py:44`만 부릅니다. 이쪽은 제품 판단이 필요 없는 문서 정정입니다.
- PLAN_61 문서는 낡았습니다. `docs/plans/PLAN_61_workflow_engine.md:1787`(9.4)과 `:1801`(9.4a)은 완료로 체크되어 있지만, 같은 문서 `:2356`은 'VisionDriver production 조립 0건', `:2417`은 '아직 아무도 이 게이트웨이를 부르지 않는다'고 적습니다.
- 제품 요구 쪽 근거는 다음과 같습니다. `docs/plans/PLAN_57_checklist_write_path.md:77-80`은 '사진 자동 판독(vision)은 별개 workstream'이라고 범위 밖으로 적었습니다. `docs/design/autonomous-manager-agent-design-20261007.md`에는 사진, 비전, 판독 언급이 0건입니다.

**선택지.**

- **선택지 1. 삭제: 점검 사진은 사람이 판정하는 방식으로 확정하고 AI 판독 사슬을 지웁니다.**
  - (가) 범위: `src/infrastructure/drivers/vision.py` 전체(263줄), `parts.py:3079-3137`과 `composition/__init__.py:101,323`(`build_vision_gateway`), `src/infrastructure/model/deepseek_provider.py`의 `make_deepseek_vision_provider`·`_sanitized_image_payload`·`DEFAULT_VISION_MODEL`, `evaluate_manual_check.py` 전체(105줄), `work_engine_judges.py:30-58`(`manual_check_judge`), `rendered_result_store.py` 전체(79줄), 포트 `RenderedResultStore`(`src/domain/interfaces/ports/state_runtime.py:186`)와 `VisionEvaluator`(`tool_execution.py:126`), `.env.example:215`의 `DEEPSEEK_VISION_MODEL`, 새 migration으로 `rendered_results` 표 삭제(0009가 만든 표), 시험 약 15개 파일(`test/integration/test_vision_eval.py`, `test_vision_gateway.py`, `test_manual_eval.py`, `test_exe01_real_repo.py`, `test_rendered_result_state.py`, `test/security/test_vision_cannot_reach_a_text_model.py`, `test/unit/model/test_vision_gateway_build.py`, `test_deepseek_vision_provider.py`, `test/unit/drivers/test_vision_driver_carries_the_image.py`, `test/e2e/test_work_engine_manual_judge.py` 등). OKF 인입 vision(`parts.py:1666`)과 `gateway.py`의 `vision_capable`은 다른 용도라 남깁니다.
  - (나) 영향: 점주와 직원 화면은 달라지지 않습니다. 지금도 AI가 사진을 읽지 않기 때문입니다. 직원 사진이 외부 모델 사업자로 나갈 길이 코드에서 사라집니다.
  - (다) 크기: 큼. `src` 파일 약 8개, 시험 약 15개, migration 1개, 보안 시험 기준선(현재 228파일/956함수) 재고정 1회가 듭니다.
  - (라) 충돌: Phase 2의 보류 묶음 B6f와 합쳐 처리해야 합니다. `parts.py:3092`의 'vision_capable=True 선언은 두 자리 중 하나' 문구와, 선언 수를 세는 `test/security/test_vision_cannot_reach_a_text_model.py`를 OKF 인입 한 자리 기준으로 고쳐야 합니다. `PLAN_57:77-80`의 '별개 workstream' 문장을 '제품에서 제외'로 고쳐야 합니다. 운영 DB의 `rendered_results` 행 수는 확인하지 못했습니다(쓰는 코드가 시험뿐이라 0행으로 추정). 0177과 같은 '행이 있으면 중단' 보호 구문을 넣어야 합니다.

- **선택지 2. 부분 삭제: 옛 `Manual` 모양인 부분만 지우고, 사진을 읽는 부분은 남깁니다.**
  - (가) 범위: `evaluate_manual_check.py`, `work_engine_judges.py:30-58`, `rendered_result_store.py`, 포트 `RenderedResultStore`, `rendered_results` 표(새 migration)와 해당 시험 약 8개를 지웁니다. `VisionDriver`, `build_vision_gateway`, `make_deepseek_vision_provider`, 정화기 연결은 남깁니다.
  - (나) 영향: 점주와 직원 화면은 달라지지 않습니다. 나중에 AI 판독을 켜기로 하면 사진을 읽는 부분과 사진 정화 코드를 다시 쓰지 않아도 됩니다. 반면 켜는 쪽 연결(`standard_check_judge` 입력 확장 등)은 그때 새로 설계해야 합니다.
  - (다) 크기: 중간.
  - (라) 충돌: 남은 사슬 조각이 계속 '호출자 0건'으로 보이므로 쓸모없는 코드 목록이 줄지 않습니다. `-exp` 모델명(`.env.example:215`)이 은퇴할 수 있는 위험이 남습니다. `test_work_plan_supersedes_manual.py`가 옛 `Manual` 경로 은퇴를 이미 예고하므로 지우는 부분 자체는 계획과 맞습니다.

- **선택지 3. 연결: AI가 사진을 읽고 판정을 '제안'하도록 제품 경로에 연결합니다.**
  - (가) 범위: `Observation`(`ports/sense.py:25`)이나 판정 입력에 사진 참조를 추가, `standard_check_judge`(`work_engine_judges.py:61`)와 `runtime.py:2393-2473`에 비전 게이트웨이 주입, `VisionDriver` 조립(사진 저장소와 정화기), 점주 화면의 판독 제안 표시, `deploy/gcp/production.env.example`의 `DEEPSEEK_VISION_MODEL`·`DEEPSEEK_ALLOWED_MODELS` 정렬(어긋나면 사진 항목이 모두 사람 검토로 가는 증상만 보임, `.env.example:215`), `rendered_results` 쓰기 연결.
  - (나) 영향: 점주 화면에 AI 판독 제안이 생기고, 사진을 올릴 때마다 모델 비용이 듭니다. 직원 사진이 외부 모델 사업자로 전송되므로 사진 증빙 동의(`web/app/api/consents/route.ts:18`의 `photo_evidence`) 문구와 개인정보 고지를 확인해야 합니다. 모델명이 `-exp`(실험)라 공급자가 없애면 판독이 멈춥니다.
  - (다) 크기: 큼. 설계 1개와 구현 Phase 1개, 라이브 시험이 필요합니다.
  - (라) 충돌: Phase 5~7의 자율형 매니저가 같은 판정·도구 경로를 바꾸므로 같은 시기에 하면 서로 영향을 줍니다. 자율형 매니저 설계에는 사진 도구가 없습니다. 보안 시험 기준선이 늘어납니다.

**권고안: 선택지 1(삭제).** 근거는 네 가지입니다. 첫째, 제품 문서가 AI 판독을 별개 작업으로 밀어 두었고(`PLAN_57:77-80`) 자율형 매니저 설계에도 없어서, 이 기능을 쓰기로 잡힌 작업이 어디에도 없습니다. 둘째, 옛 사슬은 PLAN_61이 은퇴시키려는 `Manual` 경로에 맞춰져 있어서, 나중에 켜더라도 `standard_check_judge` 쪽에 새로 연결해야 하므로 지금 남겨 두는 이득이 작습니다. 셋째, 이 사슬은 직원 사진(개인정보)을 외부 모델로 보내도록 만들어진 코드이므로(`VisionDriver`가 `pii_categories=("staff_photo",)`를 선언함) 쓰지 않는 동안 남겨 두는 편이 위험합니다. 넷째, 삭제는 git 기록으로 복구할 수 있습니다(삭제 커밋 해시를 계획서에 적어 두면 됩니다). 점주가 'AI 사진 판독을 가까운 시기에 넣고 싶다'고 답하면 선택지 3을 별도 Phase로 세우고, 답하기 어려우면 선택지 2를 먼저 하고 나중에 선택지 1로 이어갑니다(선택지 2는 선택지 1의 부분집합입니다).

**결정 없이도 먼저 할 수 있는 일.**
- 문서 정정(분류 '마'): `docs/plans/PLAN_61_workflow_engine.md:1787-1801`의 9.4, 9.4a 체크 문구를 '능력만 있고 운영 조립 없음'으로 고칩니다. `docs/plans/PLAN_32A_ingest_quality_agnostic.md:144`의 '실배선' 함수 이름을 `build_okf_ingest_vision`으로 고칩니다. D-35는 이것만으로 닫을 수 있습니다.
- 현재 사실을 고정하는 시험: `src` 안에서 `VisionDriver(`와 `evaluate_manual_check(` 호출이 0건임을 AST로 세는 센서를 `test/harness/`에 등재합니다. 연결하는 날 센서가 먼저 빨개지게 하려는 것이며, 결정 후에도 선택지 1이면 지우고 선택지 3이면 반대로 바꿉니다.

**확인과 추정.** 확인: 위 `파일:줄`과 `src` 호출자 0건(git grep), 판정 입력에 사진 필드 없음. 추정: 운영 DB `rendered_results` 행 수 0(쓰는 코드가 시험뿐이라는 근거), `ManualCheckEvalResult`와 `VisionJudgment` 엔티티를 선택지 1에서 함께 지울 수 있는지(다른 소비자를 이번에 끝까지 확인하지 않음), 시험 약 15개라는 개수(파일명 검색 결과 18개 중 사슬 전용 여부를 파일별로 읽지는 않음).

## D-28 exportBody

**분류.** '바'에서 '가'(판단 없이 고칠 코드 결함)로 변경합니다. 서버로 가는 내용이 한 글자도 달라지지 않아 제품 판단이 끼어들 자리가 없기 때문입니다.

**사용자에게 물을 질문.** 없습니다. 굳이 확인 문장을 붙인다면 '발주서 만들기 버튼의 동작은 바꾸지 않고, 버튼이 보내는 내용을 만드는 코드를 한 곳으로 모아도 되겠습니까?'입니다. 점주와 직원 화면, 서버로 가는 내용이 모두 그대로이기 때문에 이 질문은 형식적입니다.

**현재 상태 (HEAD `fbb25dc7`, 확인).**
- `exportBody`(`web/lib/order-actions.ts:112-118`)는 `{ proposalVersion: context.proposalVersion ?? 0, format, idempotencyKey }`를 돌려줍니다. 호출자는 시험 한 곳(`web/lib/bff-seam.test.ts:80` import, `:344`, `:538`)뿐입니다.
- 제품 컴포넌트 `web/components/OrderProposalActions.tsx:113-121`은 같은 세 필드를 인라인으로 만듭니다(`proposalVersion: order.proposalVersion ?? 0`, `format: format.value`, `idempotencyKey`에 `order-export-` 뒤에 `crypto.randomUUID()` 값을 붙인 문자열). 필드 이름, 순서, 기본값 규칙이 `exportBody`와 같습니다.
- 같은 컴포넌트의 나머지 세 문(수량 수정, 주문 기록, 도착 기록)은 이미 `order-actions.ts`의 `versionBody`(`OrderProposalActions.tsx:227`), `attestationBody`(`:301`), `arrivalBody`(`:401`)를 씁니다. 따라서 `exportBody`만 연결이 빠진 상태이고, 의도적으로 인라인으로 둔 것이 아니라 단순한 누락으로 보입니다.
- 서버 쪽 검증은 `web/lib/manager-bff.ts:868`의 `order-export` 모양(`proposalVersion` 정수, `format`은 csv 또는 text, `idempotencyKey`)입니다. `bff-seam.test.ts`는 이 검증기에 `exportBody`가 만든 본문을 먹입니다.
- 컴포넌트 시험 `web/components/OrderProposalActions.test.tsx:70-78`은 실제 호출의 `format`과 `proposalVersion`을 확인합니다. 그러나 `idempotencyKey`는 검증기에 통과시켜 보지 않습니다. 이 점에서 D-28의 서술(제품이 만드는 본문이 시험 대상이 아님)은 조금 과장입니다. 정확히는 '제품 본문 전체가 BFF 검증기 시험을 거치지 않는다'입니다.

**선택지.**

- **선택지 1. 연결: 컴포넌트가 `exportBody`를 쓰게 합니다.**
  - (가) 범위: `web/components/OrderProposalActions.tsx:8-22`의 import에 `exportBody`를 추가하고, `:113-121`의 인라인 객체를 `exportBody(order, format.value, 'order-export-' + crypto.randomUUID())` 형태의 호출로 바꿉니다. 약 6줄입니다. 바꾸기 전에 `OrderProposalActions.test.tsx:70-78`에 '실제 호출 본문을 `featureMutation('order-export', body)`에 먹여 통과해야 한다'는 단언을 먼저 추가합니다(현재 코드에서도 통과하는 특성 시험이므로 실패 시험은 아닙니다).
  - (나) 영향: 없습니다. 서버로 가는 JSON이 같습니다.
  - (다) 크기: 작음.
  - (라) 충돌: 없습니다. 웹 묶음(Phase 2 W)은 이 파일을 건드리지 않았고, `exportBody`는 `p2-manifest-web.md:186`에서 이 결정 때문에 남겨 두었을 뿐입니다.

- **선택지 2. 삭제: `exportBody`를 지우고 시험이 제품 코드를 직접 거치게 바꿉니다.**
  - (가) 범위: `web/lib/order-actions.ts:112-118` 삭제, `web/lib/bff-seam.test.ts:80,344,538`을 '컴포넌트를 렌더링해 나간 본문을 가로채기' 방식으로 변경(`web/components/OrderProposalActions.test.tsx`의 `stubFetch` 방식 재사용).
  - (나) 영향: 없습니다.
  - (다) 크기: 중간. 이음매 시험이 컴포넌트 렌더링에 의존하게 되고, 나머지 세 문은 함수를 쓰는데 이 한 문만 다른 방식이 되어 일관성이 깨집니다.
  - (라) 충돌: 없습니다.

**권고안: 선택지 1(연결)과 '가'로 재분류.** 근거는 두 가지입니다. 첫째, 서버로 가는 내용이 한 글자도 달라지지 않으므로 점주나 운영에 영향이 없고, 정책 판단이 끼어들 자리가 없습니다. 둘째, 같은 컴포넌트의 다른 세 문이 이미 이 방식을 쓰고 있어서 연결이 기존 패턴과 일치합니다.

**결정 없이도 먼저 할 수 있는 일.** 모두 지금 가능합니다. (1) `OrderProposalActions.test.tsx:70-78`에 `featureMutation('order-export', calls[0].body)`가 null이 아니어야 한다는 단언을 추가합니다. (2) 컴포넌트에서 인라인 객체를 `exportBody` 호출로 바꿉니다. (3) `pnpm vitest run web/components/OrderProposalActions.test.tsx web/lib/bff-seam.test.ts`로 두 시험을 확인합니다(이번 조사에서는 시험을 실행하지 않았습니다).

**확인과 추정.** 확인: 두 본문의 필드 이름·순서·기본값 규칙이 같다는 것(두 파일을 직접 읽음), 호출자와 컴포넌트 시험 위치. 추정: 연결 후 `crypto.randomUUID()` 호출 위치가 같아 동작이 같다는 것(코드를 고치지 않았고 시험도 돌리지 않음).

## D-37 ASSISTANT_CONVERSATION 운영 플래그 누락

**분류.** '바'를 유지합니다. 운영 첫날 점주에게 대화 입구를 열지 말지는 제품 판단입니다. 코드 변경(목록에 1줄 추가)은 작고, 그 값을 GitHub `production` 환경 변수로 등록하는 일은 레포 밖의 사람 조치('사' 성격)입니다.

**사용자에게 물을 질문.** 운영 첫 배포부터 모든 화면 우하단의 '무엇이든 물어보기' 질문 버튼을 켜시겠습니까, 아니면 매니저 대화(G68-PILOT)가 열릴 때까지 닫아 두고 버튼도 숨기시겠습니까?

**현재 상태 (HEAD `fbb25dc7`, 확인).**
- 운영에서 켤 기능 목록 `PLAN40_ENABLED_FEATURE_FLAGS`(`deploy/gcp/production.env.example:25`)에는 17개가 있고, 기능 이름 사전 `src/infrastructure/api/feature_flags.py`의 19개 중 `ASSISTANT_CONVERSATION`(`:20`)과 `AGENT_MANAGER_CONVERSATION`(`:22`)만 빠져 있습니다. 뒤의 것은 이유가 적혀 있습니다(`.env.example:17-19`, `feature_flags.py:21`의 'G68-PILOT 전까지 넣지 않는다'). 앞의 것은 이유를 적은 곳이 없습니다.
- 앞의 것은 단순 누락일 가능성이 높습니다(추정). 근거는 git 기록입니다. 이 목록의 기능 추가는 2026-08-19(커밋 `7fa16c4f`, 지식 업로드 운영 개방)이 마지막이고, `ASSISTANT_CONVERSATION`을 사전에 넣은 커밋 `ace30bc6`은 2026-08-26입니다. `git log -S"ASSISTANT_CONVERSATION" -- deploy/gcp/production.env.example`은 결과가 0건이라, 이 이름이 운영 목록에 들어갔다가 빠진 적도 없습니다. 이후 아무도 목록을 다시 보지 않았다는 뜻입니다.
- 꺼진 채 배포되면 다음과 같이 됩니다. 이 기능 이름의 경로 `/v1/assistant`(`feature_flags.py:97`)는 인증보다 먼저 503으로 막힙니다. 그런데 화면 쪽 `AssistantPanel`은 `web/components/AppShell.tsx:186`에서 조건 없이 모든 화면에 올라가므로, 점주에게 질문 버튼은 보입니다. 질문을 입력해 보내야 '준비 중, 아직 열리지 않았습니다'가 나옵니다(`web/components/assistant/AssistantPanel.tsx:133-136`, 시험 `AssistantPanel.test.tsx:139`). 웹은 기능 켜짐 여부를 미리 알 수 있는 경로가 없습니다(`web/lib/feature-flags.ts`는 이름과 라벨만 가지고, 상태는 503 본문으로만 받습니다).
- 이 패널의 정체는 다음과 같습니다. PLAN_55에서 만든 한 번 묻고 한 번 답하는 읽기 전용 질의 표면이며(`web/components/assistant/AssistantPanel.tsx:1-37`), 서버는 `POST /v1/assistant/conversations`(`src/infrastructure/api/assistant.py:233`)입니다. 답은 4가지(답변, 승인 대기 생성, 답하지 않음, 확인 불가)이고, 승인 대기 생성은 실행이 아니라 승인 요청 행을 만드는 것입니다. 사용자가 2026-08-26에 입구 위치를 우하단으로 옮기기로 정했습니다(`AppShell.tsx` 주석, PLAN_58 A1).
- PLAN_70 Phase 5(매니저 대화 경로)와의 관계는 다음과 같습니다. 두 대화는 서로 다른 경로입니다. 매니저 대화는 `/v1/manager/conversations`와 `AGENT_MANAGER_CONVERSATION`(PLAN_68)을 쓰고 `AgentOwnerShell`을 입구로 삼으며, 이 셸은 `/manager`, `/manager/context`, `/manager/work` 3개 화면(`web/app/manager/`)에서만 쓰입니다. `AgentOwnerShell.tsx:8-9`는 '대화 패널을 다시 올리지 않는다. 매니저 대화가 곧 대화 입구이므로 같은 화면에 버튼이 2개 생긴다'고 적습니다. 따라서 두 입구는 한 화면에 함께 나오지 않고, 나머지 화면(AppShell)은 `AssistantPanel`을 씁니다. PLAN_68 `:80`은 이 패널이 '클라이언트 로컬 대화와 단발 호출'이라 서버 대화 ID가 필요하다고 적고, 기존 endpoint는 그대로 두고 새 계약을 추가하기로 했습니다. PLAN_70 Phase 5는 5.7(`PLAN_70:305`)에서 '대화 패널을 옮길 때 호출이 사라지지 않는지 확인'만 하고, 이 패널을 켜거나 없앨지는 정하지 않습니다. 따라서 이 결정은 Phase 5가 대신 해 주지 않습니다.
- 목록의 위치 정보는 현재와 일부 다릅니다. 옛 목록은 `feature_flags.py:18,107-108`을 적었지만 HEAD에서는 `:20`(사전)과 `:97`(경로 연결)입니다.

**선택지.**

- **선택지 1. 운영에서 켠다.**
  - (가) 범위: `deploy/gcp/production.env.example:25`의 목록에 `ASSISTANT_CONVERSATION` 1개 추가, GitHub `production` 환경 변수 `PLAN40_ENABLED_FEATURE_FLAGS` 값 등록(사람 조치, `.github/workflows/backend-deploy.yml:135`, 값을 만드는 곳은 `scripts/ops/emit_github_variables.py:95`), `.env.example:15-16` 주석에 운영 개방 사실 추가. 켜기 전 확인할 것은 운영 모델 키와 예산 상한, 질문 문장이 모델 사업자로 나가는 것에 대한 개인정보 검토입니다.
  - (나) 영향: 모든 일반 화면의 질문 버튼이 실제로 답합니다. 점주가 매장 숫자를 물으면 서버가 조회한 값으로 문장을 조립해 답하고, 필요하면 승인 대기를 만듭니다. 모델 호출 비용이 생깁니다.
  - (다) 크기: 작음 (코드 1줄과 사람 조치 1개).
  - (라) 충돌: 운영 목록은 '사람 검토를 마친 기능만 올린다'는 규칙이 있습니다(`test/unit/deploy/test_plan40_flag_deploy_wiring.py:93-117`). 따라서 검토 기록이 먼저 있어야 합니다. 매니저 대화가 G68-PILOT에서 열리면 `/manager` 화면과 나머지 화면의 입구가 다른 상태가 되므로, Phase 8 이후 하나로 합칠지 따로 정해야 합니다.

- **선택지 2. 의도적으로 닫고, 입구를 숨긴다 (G68-PILOT 때 다시 정함).**
  - (가) 범위: `.env.example:15-16`과 `deploy/gcp/production.env.example` 주석에 닫아 둔 이유와 재검토 시점 기록, 새 센서 추가(`test/unit/deploy/test_plan40_flag_deploy_wiring.py`: 이름 사전의 모든 기능은 켜진 목록 또는 '의도적으로 닫음' 등록 중 하나에 있어야 함), 웹에서 닫힘 상태일 때 `AppShell.tsx:186`의 패널을 올리지 않거나 첫 화면부터 '준비 중'을 보이는 변경(이를 위해 웹이 기능 켜짐 여부를 읽는 경로가 필요하며, 지금은 없음).
  - (나) 영향: 운영 첫날 점주 화면에서 질문 버튼이 사라집니다. 지금처럼 '버튼은 있는데 눌러 보면 안 되는' 상태가 없어집니다.
  - (다) 크기: 중간 (웹이 기능 켜짐 여부를 읽는 경로를 새로 만드는 일이 포함됨, 추정).
  - (라) 충돌: `web/lib/assistant-surfaces.test.ts`가 '패널은 AppShell이 소유한다'를 고정하므로 조건부 마운트와 맞게 고쳐야 합니다. Phase 5.7(패널을 옮길 때 호출 유지)과 같은 파일을 건드립니다.

- **선택지 3. 닫고, 매니저 대화로 흡수한다 (Phase 8에서 이 패널과 `/v1/assistant/*`를 지움).**
  - (가) 범위: 선택지 2의 문서·센서 변경에 더해, Phase 8에서 `src/infrastructure/api/assistant.py`, `web/components/assistant/` 전체, `web/app/api/assistant/conversation/route.ts`, `AppShell.tsx:17,186`, 이름 사전 항목을 지우고 질의 기능을 매니저 에이전트의 도구(`PLAN_70:301`의 '답변 작성')로 옮깁니다.
  - (나) 영향: 운영 첫날은 선택지 2와 같고, 이후 질문 입구가 매니저 대화 하나로 정리됩니다.
  - (다) 크기: 큼 (질의 기능의 이전 설계가 포함됨).
  - (라) 충돌: 자율형 매니저 설계에는 이 패널의 기능을 어느 도구로 옮길지가 아직 없습니다. 이 방향은 설계 보완이 먼저 필요합니다.

**권고안: 선택지 1(운영에서 켠다).** 근거는 세 가지입니다. 첫째, 매니저 대화는 G68-PILOT 전까지 닫혀 있으므로 이 패널이 운영 첫날 점주가 쓸 수 있는 유일한 대화 입구입니다. 둘째, 지금 상태(버튼은 보이는데 눌러 보면 '준비 중')는 선택지 1과 2 어느 쪽보다 나쁘고, 운영 목록의 마지막 개정(2026-08-19)이 이 플래그 신설(2026-08-26)보다 앞서므로 단순 누락일 가능성이 높습니다. 셋째, 이 기능은 읽기 전용 조회이고 응답 중 승인 대기 생성도 실행이 아니라 승인 요청이라서, 한 번 묻고 한 번 답하는 기능으로는 위험이 작습니다. 다만 운영 목록의 검토 원칙에 따라, 켜기 전에 모델 비용 상한과 질문 문장의 개인정보 처리를 한 번 확인하는 것을 조건으로 답니다. 이 확인에 시간이 걸리면 선택지 2로 먼저 가고 선택지 1은 나중에 하면 됩니다.

**결정 없이도 먼저 할 수 있는 일.**
- 이름 사전의 모든 기능이 '켜진 목록'이나 '의도적으로 닫음(이유 포함)'에 있어야 한다는 센서를 `test/unit/deploy/test_plan40_flag_deploy_wiring.py`에 먼저 씁니다. 이 센서를 지금 쓰면 `ASSISTANT_CONVERSATION` 하나가 '어느 쪽에도 없음'으로 실패할 것이고(이번 조사에서는 시험을 실행하지 않았습니다), `AGENT_MANAGER_CONVERSATION`은 이미 이유가 있으므로 닫음 등록에 넣으면 통과할 것입니다. 선택지가 정해지면 해당 이름을 한 쪽으로 옮기는 것으로 초록이 됩니다. 이 센서가 없는 것이 이 결함의 원인입니다. 사전에 새 이름이 생겨도 운영 목록은 아무도 보지 않았습니다. 이 센서는 결정과 같은 커밋에 넣어야 합니다(그전에는 빨간 상태가 되기 때문입니다).

**확인과 추정.** 확인: 운영 목록 17개, 사전 19개, 빠진 2개, git 기록의 날짜와 `-S` 검색 결과 0건, `AppShell.tsx:186`의 조건 없는 마운트, `AgentOwnerShell.tsx:8-9`, 매니저 화면 3개. 추정: 단순 누락이라는 판단(이유를 적은 문서를 찾지 못했을 뿐), 선택지 2의 '웹이 켜짐 여부를 읽는 경로가 없다'는 점은 `web/lib/feature-flags.ts`와 `assistant-transport.ts`를 읽고 판단한 것으로 다른 경로를 모두 뒤지지는 않았음, 운영 모델 키와 예산의 현재 상태는 읽지 않았음.

## D-42 autonomy_state

**분류.** '바'를 유지합니다. 승급 승인이 판단 범위를 실제로 바꾸게 할지는 위임 범위를 정하는 제품 판단입니다. 단 목록의 서술보다 상태가 나쁩니다(읽는 코드가 없을 뿐 아니라, 레벨을 담는 필드 자체가 정책 스냅샷에 없습니다).

**사용자에게 물을 질문.** '에이전트에게 맡기기' 화면에서 점주가 승급을 승인하면 에이전트가 사람 확인 없이 판단하는 범위가 실제로 넓어지게 만드시겠습니까, 아니면 지금은 승인 기록만 남기고 판단 방식은 그대로 둔 채 화면 문구를 사실대로 고치시겠습니까?

**현재 상태 (HEAD `fbb25dc7`, 확인).** 옛 목록의 설명보다 상태가 한 단계 더 나쁩니다.
- 쓰는 곳은 `src/infrastructure/api/eval_promotion.py:1662`(전체 승급 승인)와 `:1714`(롤백 때 이전 레벨로 되돌림) 두 곳의 UPSERT뿐입니다. 읽는 코드는 `src` 어디에도 없습니다(`git grep -w autonomy_state`는 쓰기 2곳, 마이그레이션, 허용 표 목록 `supabase_repo.py:32` 외에 읽기 질의가 없음).
- 판정 쪽 자율도는 `parts._autonomy_for`(`src/infrastructure/composition/parts.py:2788-2798`)가 정하고, 호출은 `src/infrastructure/composition/runtime.py:2466`입니다. 이 함수는 `getattr(ctx.policy, "autonomy_level", None)`을 읽는데, `PolicySnapshot`에는 `autonomy_level`이라는 필드가 아예 없습니다(`src/domain/interfaces/ports/policy.py:40-87`에는 숫자 한도인 `autonomy_limits`만 있고, 레벨과는 다른 값입니다). 따라서 지금 이 함수는 언제나 기본값 L3를 돌려줍니다. 옛 목록은 '정책 스냅샷에서 오는 값'이라고 적었지만 그 값을 채우는 곳도 없습니다.
- 기본값 L3는 사람 확인이 빠지는 경계 값 그 자체입니다(`src/application/use_cases/judge_against_standard.py`의 `_MIN_AUTONOMY = L3`. 확신이 높은 판정이라도 `autonomy_level < _MIN_AUTONOMY`이면 `escalated`, 곧 '사람에게 올림' 표시가 붙습니다). 따라서 승급을 한 번도 받지 않은 테넌트도 처음부터 '스스로 판단' 쪽으로 취급됩니다. `_autonomy_for` 의 설명(`'정책이 말해 주지 않으면 올리지 않는다'`)과 반대로 동작합니다.
- 다만 그 결과가 점주에게 보이는 곳은 지금 없습니다. 판정의 `escalated` 값은 `work_engine_judges.py:120`에서 투사(projection)에 담기기만 하고, `src`와 `web`에 이 값을 읽는 곳이 없습니다. 판정 뒤 동작도 FAIL·INVALID를 점주에게 앱 안 알림(`notify_in_app`, R2)으로 보내는 것이 전부입니다(`runtime.py:2476-2482`). 즉 레벨이 달라도 지금은 눈에 보이는 차이가 없습니다.
- 화면은 반대로 말합니다. 점주가 보는 `/promotions`('에이전트에게 맡기기', 링크는 `web/lib/ops-areas.ts:69`)는 '매번 확인할지, 맡길지 정합니다'(`web/app/promotions/page.tsx`)라고 하고, `web/lib/promotions.ts`는 'L3부터 확신이 높으면 스스로 판단한다'고, `web/lib/manager-bff.ts:518-520` 주석은 '승인 하나가 레벨을 올리고 L3을 넘으면 사람 확인이 빠진다'고 적습니다. 이 문장들은 지금 사실이 아닙니다. `test/harness/test_promotion_surface_is_ungated.py:84-87`은 '승급이 `autonomy_state`를 쓰지 않으면 화면 문장이 거짓이 된다'고 적었지만, 쓰기만 확인하고 읽기는 확인하지 않아서 이 상태를 잡지 못했습니다.
- 자율형 매니저 설계(`docs/design/autonomous-manager-agent-design-20261007.md`)는 자율도 레벨, 승급, `autonomy_state`를 한 번도 언급하지 않습니다(검색 0건). 그 설계의 원칙은 '사람이 승인하던 것은 계속 사람이 승인한다'(원칙 2, `:36`)이고, 승인이 필요한 곳(업무 접수, 반복 책임 접수, 직원 연락, 기억 변경)은 레벨이 아니라 도구가 고정합니다(`:94-104`). 따라서 새 매니저는 이 레벨을 입력으로 쓰지 않습니다.
- 표는 `0001_init.sql:83`(키: 테넌트와 capability, 값: 정수 레벨)에 있고 PLAN_70 Phase 2가 `0177` 주석(`:18`)에서 이 결정 때문에 남겼습니다.

**선택지.**

- **선택지 1. 읽는 쪽을 만든다 (승급이 판정에 반영되게 함).**
  - (가) 범위: `parts.py:2788-2798`을 테넌트·capability로 `autonomy_state`를 조회하는 읽기로 교체하고 `runtime.py:2466` 호출을 연결합니다. 행이 없을 때의 기본값을 L3에서 L2(사람 확인)로 바꾸는 결정이 필요합니다. `escalated`(`work_engine_judges.py:120`)를 점주 확인 요청으로 바꾸는 하류 처리를 새로 만들어야 합니다(지금은 소비자가 없음). PG 시험(승급 승인 뒤 같은 capability의 판정 자율도가 승인한 값인지)과 `test/harness/` 센서를 추가합니다.
  - (나) 영향: 승급 승인이 실제로 에이전트가 혼자 판단하는 범위를 바꿉니다. 승급 전 테넌트는 기본값 L2에서 확인 요청이 먼저 나가므로 지금보다 점주에게 확인 알림이 늘 수 있습니다. 승인된 승급이 이미 있다면 읽기를 붙이는 순간 한꺼번에 효력이 생기므로, 붙이기 전에 기존 승인 행을 비우거나 다시 승인받는 절차가 필요합니다.
  - (다) 크기: 중간에서 큼.
  - (라) 충돌: 매니저 설계는 레벨을 쓰지 않으므로, 매니저 도구가 레벨을 참조하려면 설계 개정이 먼저 필요합니다. Phase 4~5의 '실행 확인' middleware(`PLAN_70:285,302`)가 같은 지점을 다룹니다. 이 구조는 PLAN_61 P8의 `escalated` 계약과 맞닿아 있습니다.

- **선택지 2. 지금은 읽는 쪽을 만들지 않고 화면과 설명을 사실대로 고친다 (읽기 연결은 Phase 5 설계 때 다시 정함).**
  - (가) 범위: `web/lib/promotions.ts` 머리 설명과 `SELF_JUDGING_FROM`(:26)와 `:73-77`의 경계 문구, `web/components/PromotionReview.tsx`와 `web/app/promotions/page.tsx`의 문구('승인은 기록되며 현재 판단 방식은 바뀌지 않습니다' 등) 정정 또는 `web/lib/ops-areas.ts:69` 링크 제거, `web/lib/manager-bff.ts:518-520`과 `web/app/api/promotions/[proposalId]/decision/route.ts:8`의 주석 정정, `parts.py:2788`에 '필드가 없어 항상 기본값'을 명시, 센서 추가(`autonomy_state`를 읽는 코드가 0건임을 등재해 읽기가 생기는 날 알림이 오게 함). 화면 문구를 단언하는 시험(e2e의 promotions spec 등)은 같이 고칩니다(추정).
  - (나) 영향: 점주는 승급 화면이 기록만 남기고 판단 방식은 바꾸지 않는다는 사실을 보게 됩니다(링크를 지우면 화면 진입 자체가 사라짐). 에이전트의 실제 판단은 달라지지 않습니다.
  - (다) 크기: 작음.
  - (라) 충돌: PLAN_61 Exit S7('판정 정확도를 재고 자율도를 조절한다')은 충족되지 않은 상태로 남으므로 계획서 상태 표를 사실대로 고쳐야 합니다. 읽기 연결을 나중에 하면 선택지 1의 '기존 승인 행 처리'를 그때 해야 합니다.

- **선택지 3. 기능을 뺀다 (승급 승인이 레벨을 쓰지 않게 하고 표를 지움).**
  - (가) 범위: `eval_promotion.py:1662,1714`의 UPSERT 2곳 삭제(`model_versions` 전환만 남김), 새 migration으로 `autonomy_state` 삭제, `supabase_repo.py:32`, `test/conftest.py:311`, `test/integration/test_eval_promotion_api_pg.py`(1260, 1353, 1558, 1922행 근처), `test/harness/test_promotion_surface_is_ungated.py:84`, 웹 화면 4파일.
  - (나) 영향: '에이전트에게 맡기기' 화면은 없어지거나 모델 버전 전환 승인 화면으로 바뀝니다. 단계적으로 위임하는 장치가 제품에서 사라집니다.
  - (다) 크기: 큼.
  - (라) 충돌: PLAN_61 Exit S7과 정면으로 부딪힙니다. 단계적 위임은 자율형 에이전트 방향과 어울리는 장치인데 지금 지우면 나중에 다시 설계해야 합니다. 'DB 객체는 남긴다'는 결정 6의 정신과도 어긋납니다.

**권고안: 선택지 2(사실대로 고치고 보류).** 근거는 네 가지입니다. 첫째, 지금 실제로 해로운 것은 읽는 코드가 없다는 사실 자체보다, 점주가 보는 화면이 '승인하면 사람 확인이 빠진다'고 말하는 것입니다. 이 문장만 고쳐도 신뢰 문제는 닫힙니다. 둘째, 새 매니저 설계는 레벨을 입력으로 쓰지 않고 승인 요건을 도구에 고정하므로, 지금 읽기를 연결해도 매니저에는 영향이 없고 판정 경로의 알림 하나가 달라질 뿐입니다. 셋째, 읽기를 연결하려면 기본값(L3를 L2로)과 `escalated`를 소비하는 하류 처리까지 정해야 해서 설계 결정이 둘 이상 딸려 옵니다. 넷째, 선택지 3은 되돌리기 어렵고, 향후 위임 장치를 다시 설계해야 합니다. 대신 선택지 1을 Phase 5 설계 확인(`PLAN_70:301-304`의 도구·middleware 설계) 때 '매니저가 레벨을 참조할 것인가'라는 질문으로 올리고, 답이 '예'이면 그때 선택지 1을 진행합니다. 선택지 1로 가기 전에 반드시 기존 `autonomy_state` 행을 비우거나 재승인을 받는 조건을 답니다.

**결정 없이도 먼저 할 수 있는 일.**
- 현재 사실을 고정하는 시험: `PolicySnapshot`에 레벨 필드가 없으므로 `_autonomy_for`가 어떤 스냅샷에도 L3를 돌려준다는 특성 시험, `src`에서 `autonomy_state`를 읽는 코드가 0건이라는 AST·문자열 센서(읽기가 생기는 날 빨개짐)를 `test/harness/`에 추가합니다. 둘 다 지금 통과하는 시험이며 선택지 1·2 어느 쪽이든 쓸모가 있습니다.
- 선택지 1의 인수 시험을 `xfail(strict=True)`로 미리 둘 수 있습니다: '승급 승인 뒤 같은 capability의 판정에 승인한 레벨이 쓰인다'. 선택지 1을 고르면 xfail을 빼고, 2를 고르면 지웁니다.
- 옛 목록 설명의 정정: `dead-code-inventory-20261007.md:697`의 '정책 스냅샷에서 온다'를 '필드가 없어 항상 기본값 L3'로 고칩니다(문서 정정).

**확인과 추정.** 확인: `PolicySnapshot`에 `autonomy_level` 필드 없음(정의 전체를 읽음), `src`에서 `autonomy_level` 속성을 채우는 코드 없음(`git grep`), `escalated`를 읽는 곳 없음(`src`, `web` 검색), 표 정의와 쓰기 2곳. 추정: 운영 DB에 승급 승인 행이 실제로 있는지는 확인하지 못했습니다(운영은 한 번도 부팅하지 않았다는 D-40 기록으로 0건일 가능성이 높음). e2e promotions spec이 화면 문구를 단언하는지는 읽지 않았습니다.

## D-44 delegation_policy_revocations

**분류.** '바'를 유지합니다. 운영자 긴급 정지 도구를 만들지, 전용 DB 역할을 둘지는 운영 정책 판단입니다. 목록의 '철회 기능이 제품에 필요한가'는 '점주용'이 아니라 '운영자용'으로 읽어야 합니다.

**사용자에게 물을 질문.** 사고가 났을 때 서비스 운영자가 한 회사 전체(또는 특정 기능)의 '승인은 났지만 아직 나가지 않은 발송'을 즉시 막는 긴급 정지 도구를 지금 만들겠습니까, 아니면 SQL 절차를 문서로만 두겠습니까?

**먼저 바로잡을 점.** 이 항목의 '철회 기능'은 점주가 쓰는 기능이 아니라 운영자 전용 긴급 정지 장치입니다. 표 설명(COMMENT, `src/infrastructure/persistence/migrations/0064_delegation_policy_versions.sql:193`)이 'Operator-controlled immediate deny overlay; never written by product or soft memory'라고 직접 적습니다. 따라서 '쓰는 코드가 없다'는 누락이 아니라 설계입니다. 실제로 빠진 것은 운영자가 그 행을 안전하게 넣는 도구와 절차입니다.

**현재 상태 (HEAD `fbb25dc7`, 확인).**
- 표와 규칙은 `0064_delegation_policy_versions.sql:65`에 있습니다. 행은 테넌트별로 `revocation_epoch`가 1씩 늘어야 하고(함수 `:115`, 트리거 `delegation_revocation_insert_cas` `:153`), 수정과 삭제는 트리거가 막습니다. 앱 역할(`app`)에는 SELECT만 주었고(`:181`의 GRANT), 시험이 INSERT를 주지 않았다는 문장을 확인합니다(`test/unit/deploy/test_delegation_policy_migration.py:20-21`).
- 읽는 곳은 두 곳이고 모두 실제 경로입니다. 첫째, 새 정책 스냅샷을 만들 때 가장 최근 행을 불러 금지 목록에 합칩니다(`src/infrastructure/persistence/delegation_policy_repository.py:255`). 둘째, 승인된 발송을 시작할 때 스냅샷에 얼려 둔 epoch와 현재 epoch가 다르면 `aggregate_safety_revocation_drift`로, 금지 목록에 해당 도구나 capability가 있으면 `aggregate_action_revoked`로 막습니다(`src/infrastructure/outbox/aggregate_dispatch.py:334-380`).
- 이 발송 검사는 직원 연락 승인 경로의 마지막 방어선입니다. 같은 모양의 긴급 정지로 `tenant_policies.effect_kill_switch`(`0065_aggregate_effect_kill_switch.sql`, 검사는 `aggregate_dispatch.py:307`)가 있고 이것도 쓰는 코드가 없습니다. 자율형 매니저 설계의 직원 연락은 승인 기록 뒤 outbox로 나가므로(설계 §4.6, 결정 3), Phase 7부터 이 방어선이 새 매니저의 발송을 지키게 됩니다.
- 이 정지 동작은 보안 시험이 보증합니다. `test/security/test_dispatch_revoked_membership.py:209-235`(함수 `:210`)는 `safety_epoch`(행 삽입)와 `kill_switch`(UPDATE) 상황에서 발송 효과가 0건인지 확인합니다. 시험은 관리자 연결로 행을 직접 넣습니다(`test/integration/test_delegation_policy_pg.py:295` 등).
- 운영 절차는 비어 있습니다. `docs/runbooks/security-incident.md` 1단계는 'Freeze the affected tenant or capability kill switch' 한 줄뿐이고 방법이 없습니다. `scripts/ops/`에는 이 행을 넣는 스크립트가 없습니다(목록 확인). 레포에 있는 DB 역할은 `app`(`scripts/db/migrate_storeos.py:70`, `0002_rls.sql:19`)과 관리자(service_role) 둘이며 전용 운영자 역할은 보이지 않습니다. 운영 환경은 한 번도 부팅하지 않았으므로(D-40) 지금이 절차를 정할 가장 싼 시점입니다.
- 점주가 직접 할 수 있는 정지는 이미 있습니다. 업무 단위의 중지·인계가 `MANAGER_CASE_CONTROLS` 경로에 있습니다(`src/infrastructure/api/feature_flags.py:40-43`의 `_CASE_CONTROL_RE`에 `stop`, `takeover` 등, 적용은 `:79`). 이것은 한 업무를 멈추는 기능이고, 이 항목의 운영자 정지는 회사 전체 또는 특정 도구를 한꺼번에 막는 기능이라 다릅니다.
- 목록의 `파일:줄`은 HEAD에서도 그대로입니다(`delegation_policy_repository.py:255`, `aggregate_dispatch.py:352`). 다만 `aggregate_dispatch.py`의 검사는 `:336`의 함수 `_validate_safety_overlay` 안(`:342-380`)입니다.

**선택지.**

- **선택지 1. 운영자 긴급 정지 도구와 절차를 만든다.**
  - (가) 범위: `scripts/ops/`에 새 스크립트(예: 다음 epoch 행을 넣고 선택적으로 `effect_kill_switch`를 켬)를 추가합니다. 기본은 영향 범위만 출력하는 점검 실행이고, 실제 쓰기는 명시 옵션과 사유(`reason_ref`)를 요구합니다. 연결 정보는 환경 변수로만 받습니다. `docs/runbooks/security-incident.md`에 절차(누가 승인하고, 어떤 명령을 쓰고, 어떻게 확인하는지)를 추가합니다. PG 보안 시험을 추가합니다(스크립트로 넣은 뒤 발송이 막힘, 같은 epoch 중복 거부, 앱 역할은 INSERT 불가). 전용 DB 역할을 만들지, 기존 관리자 연결을 쓸지는 정해야 합니다(전용 역할이면 새 migration에서 해당 역할에만 INSERT를 줍니다. `app`에는 주지 않습니다).
  - (나) 영향: 평소 점주에게 보이는 변화는 없습니다. 사고 때 운영자가 오입력 위험이 적은 방법으로 회사 단위 발송을 멈출 수 있습니다. 멈춘 발송이 점주 화면에서 어떻게 보이는지는 이번에 확인하지 못했으므로, 도구를 만들 때 함께 확인해야 합니다.
  - (다) 크기: 중간.
  - (라) 충돌: `test_delegation_policy_migration.py:21`('app에 INSERT를 주지 않는다')를 깨면 안 되므로 `app` 역할로 쓰는 방식은 불가합니다. 보안 시험 기준선(228파일/956함수)이 늘어납니다. Phase 7(직원 연락)의 전제로 두는 것이 자연스럽습니다.

- **선택지 2. 도구는 만들지 않고 절차만 문서화한다.**
  - (가) 범위: `docs/runbooks/security-incident.md`에 정확한 SQL(다음 epoch 계산 질의, INSERT 예, 정지 후 확인 질의), 승인자 2명 규칙, 되돌리는 방법(표는 수정·삭제 불가이므로 해제는 새 epoch로 금지 목록을 비우는 행)을 적습니다. `test/harness/`에 'src에서 이 표에 쓰는 코드는 없어야 한다'는 센서를 둡니다.
  - (나) 영향: 평소 없음. 사고 때는 운영자가 SQL을 직접 쳐야 하므로 실수 가능성이 남습니다. epoch가 어긋나면 트리거가 거부하므로 위험한 오입력은 막히지만, 금지 목록에 `*` 대신 도구 이름을 잘못 적으면 정지가 조용히 약해집니다.
  - (다) 크기: 작음.
  - (라) 충돌: 없습니다.

- **선택지 3. 장치를 지운다.**
  - (가) 범위: 표, 함수 2개, 트리거 2개(`0064`)를 새 migration으로 삭제하고, 읽는 2곳(`delegation_policy_repository.py:255`, `aggregate_dispatch.py:342-380`)과 `revocation_epoch` 계열(`src/domain/interfaces/ports/policy.py`, `async_handoff.py`, `run_state_store.py`, `manager_repository_access.py` 등 수십 곳), 보안 시험 `test_current_safety_revocation_has_zero_effect`의 한 갈래를 고칩니다.
  - (나) 영향: 운영자가 이미 승인된 발송을 즉시 막을 수단이 하나 줄어듭니다.
  - (다) 크기: 큼.
  - (라) 충돌: 자율형 매니저 설계의 보장 P1(현재 권한 재확인), P4(외부 효과는 검토한 그대로만), P7(중지 뒤 미래 행동 없음)과 반대 방향입니다. 직원 연락이 늘어나는 Phase 7 전에 방어선을 줄이게 됩니다.

**권고안: 선택지 1(도구와 절차를 만든다). 단 선택지 2의 절차 문서는 지금 바로 시작합니다.** 근거는 세 가지입니다. 첫째, 읽는 쪽은 실제 발송 경로이고 보안 시험이 지키고 있어서 지울 이유가 없으며, 자율형 매니저가 직원에게 연락을 보내기 시작하면 중요도가 오릅니다. 둘째, 지금 비어 있는 것은 장치가 아니라 운영자가 사고 중에 안전하게 쓸 방법입니다. 운영 환경이 아직 한 번도 뜨지 않았으므로 지금 정하면 비용이 가장 작습니다. 셋째, 도구는 기본이 '점검 실행'이라 오입력 위험을 줄입니다. 다만 전용 DB 역할을 둘지(권한 분리) 기존 관리자 연결로 충분한지는 운영 담당(사용자)이 정해야 하는 항목입니다.

**결정 없이도 먼저 할 수 있는 일.**
- 불변식 센서: `src` 안에 `delegation_policy_revocations`에 INSERT 또는 UPDATE하는 코드가 0건이어야 한다는 센서를 `test/harness/`에 추가합니다. 표 설명의 'never written by product'를 산문에서 시험으로 올리는 일이며, 지금 통과하고 선택지 1·2 어느 쪽에서도 유효합니다(스크립트는 `src` 밖이므로 센서와 충돌하지 않음).
- PG 권한 시험: `app` 역할이 이 표에 INSERT·UPDATE·DELETE를 못 한다는 것을 실제 권한 조회로 확인하는 시험을 추가합니다(지금은 SQL 문장만 문자열로 확인함).
- 절차 초안: 선택지 2의 runbook 내용(SQL과 확인 질의)을 먼저 씁니다. 도구를 만들면 같은 절차의 명령만 바뀝니다.

**확인과 추정.** 확인: 표·트리거·GRANT, 읽는 2곳, 보안 시험의 `safety_epoch`·`kill_switch` 갈래, `scripts/ops/` 목록에 스크립트 없음, `src`에 INSERT 없음(검색 결과), 설계 §4.6. 추정: 운영 DB에 별도 운영자 역할이 있는지(레포에서 못 찾았을 뿐 클라우드 쪽 설정은 읽지 않음). 미확인: 정지된 발송이 점주 화면과 outbox 상태에서 어떻게 보이는지(보안 시험은 효과 0건만 단언함).

## D-49 read_subagent_report.py 사본 차이

**분류.** '바'에서 '가'(판단 없이 고칠 코드 결함)로 변경합니다. 점주와 직원에게 보이는 기능이 아니라 개발 하네스 도구이고, 정본을 어느 쪽에 둘지만 한 번 정하면 되기 때문입니다.

**사용자에게 물을 질문.** 서브에이전트 보고서 회수 도구의 정본을 버전 관리되는 레포 사본으로 두고, 지금 더 새로운 홈 사본의 기능을 레포 사본에 옮겨 맞추어도 되겠습니까?

**두 파일의 실제 차이 (직접 비교, 확인).** 레포 사본은 `scripts/tools/read_subagent_report.py`(143줄, 줄바꿈 LF, SHA-256 `92e61631…`)이고 홈 사본은 `C:\Users\aquap\.claude\tools\read_subagent_report.py`(204줄, 줄바꿈 CRLF 204개, SHA-256 `b518dc97…`, 수정일 2026-09-26)입니다. 줄바꿈 차이를 제거하고 `diff`를 낸 결과, 홈 사본은 레포 사본에 아래 5가지를 더한 상위 집합입니다. 사용법 3줄을 바꾼 것을 빼면 기존 줄을 지우거나 바꾸지 않았고, 전체로는 61줄이 늘었습니다.

| 번호 | 홈 사본에만 있는 것 | 위치(홈 사본) | 내용 |
|---|---|---|---|
| 1 | 사용법 머리말 | `:22-31` | 레포 사본은 `uv run python scripts/tools/read_subagent_report.py` 3줄입니다. 홈 사본은 `python scripts/read_subagent_report.py`로 쓴 5줄입니다(이 상대 경로는 어디에도 없어 홈 사본의 사용법은 틀렸음). 출처 문단 4줄도 추가했습니다. |
| 2 | 표준 오류 인코딩 | `:42` | `sys.stderr.reconfigure(encoding="utf-8")` 1줄 |
| 3 | `write_calls` 함수 | `:91-127` | 서브에이전트가 호출한 Write 도구의 (경로, 내용)을 순서대로 뽑는 37줄 |
| 4 | `--writes`, `--write-content` 옵션 | `:150-151` | 기존 `--best`, `--index`와 같은 상호 배타 그룹에 추가 |
| 5 | `main`의 Write 분기 | `:166-179` | `--writes`는 'Write 호출 N개'와 번호, 글자 수, 경로를 출력합니다. `--write-content <경로 일부>`는 일치하는 마지막 Write의 내용을 출력하고, 일치가 없으면 종료 코드 5입니다. 보고서를 채팅으로만 내거나 파일 저장이 실패했을 때의 두 번째 회수 경로입니다. |

- 레포 시험 5건(`test/unit/test_read_subagent_report.py`)은 `assistant_texts`, `best_index`, `main`만 부릅니다(`:61-135`). 이 세 함수의 본문과 시그니처는 홈 사본에서 바뀌지 않았으므로 홈 사본을 그대로 옮겨도 5건은 통과할 것으로 봅니다(추정: 이번 조사에서 시험을 실행하지 않았습니다). 새 기능 3가지(`--writes`, `--write-content`, 종료 코드 5)는 시험이 없습니다.
- 어느 쪽을 쓰는지의 근거: 전역 CLAUDE.md와 `docs/release/plan68/HANDOFF_next_agent_20261005.md:253`은 홈 사본 경로를 가리킵니다. 레포 사본을 가리키는 곳은 자기 시험, `scripts/README.md:112`, `docs/plans/PLAN_49_mypaiso_frontend.md:783,1507`뿐입니다. 홈 사본의 머리말 자신이 '원본: 내 가게 매니저/scripts/tools/read_subagent_report.py (2026-08-17)'이라고 적어, 레포 사본에서 갈라져 나간 파생본임을 밝힙니다.
- 레포 사본을 바꿔도 깨지는 시험은 없습니다. `docs/release/plan68/evidence/` 아래 여러 manifest가 옛 레포 사본의 해시 `92e61631…`를 적고 있지만, `test/`와 `scripts/`에서 이 manifest들을 읽어 현재 파일과 대조하는 코드는 찾지 못했습니다(`source-manifest`, `qualification`, `freeze` 이름으로 `test/`와 `scripts/`를 검색했을 때 걸린 것은 `test/harness/test_security_gate_scope.py:98`의 주석 한 줄이고, 그 주석이 가리키는 파일은 다른 JSON입니다). 그 manifest들은 당시 상태의 기록이므로 고치지 않습니다.
- `.gitattributes` 속성으로 이 파일은 `eol: lf`입니다(`git check-attr`). 홈 사본을 옮길 때 CRLF를 LF로 바꿔야 합니다.
- 목록의 `파일:줄`(`scripts/README.md:114`)은 HEAD에서 `:112`로 바뀌었습니다.

**선택지.**

- **선택지 1. 레포 사본을 홈 사본과 맞춘다 (정본은 레포).**
  - (가) 범위: `scripts/tools/read_subagent_report.py`에 위 1~5를 옮깁니다(사용법은 `uv run python scripts/tools/read_subagent_report.py …`로 통일, 줄바꿈 LF). `test/unit/test_read_subagent_report.py`에 시험 3건을 추가합니다(`--writes` 목록, `--write-content`가 마지막 일치를 고름, 일치 없음일 때 종료 코드 5). `scripts/README.md:112`의 설명에 '보고서 회수(Write 내용 포함)'를 반영합니다. 홈 사본 쪽은 그대로 둡니다. 둘이 다시 갈라지지 않도록 레포 사본 머리말에 '홈 사본은 이 파일의 복사본'이라고 적습니다.
  - (나) 영향: 점주·운영에 영향이 없습니다. 레포만 클론한 사람도 같은 회수 기능을 씁니다.
  - (다) 크기: 작음.
  - (라) 충돌: 없습니다. plan68 evidence의 옛 해시는 역사 기록으로 남습니다.

- **선택지 2. 레포 사본과 그 시험을 지운다 (정본은 홈 사본).**
  - (가) 범위: 스크립트 143줄, 시험 135줄(5건), `scripts/README.md:112`, `PLAN_49` 두 곳의 문장 정정.
  - (나) 영향: 점주·운영에는 없습니다. 이 레포를 다른 기계에서 클론한 사람은 회수 도구를 잃습니다. 레포 문서(`HANDOFF…:253`)가 홈 경로만 가리키므로 그 사람은 따라 할 수 없습니다.
  - (다) 크기: 작음.
  - (라) 충돌: 서브에이전트 규칙의 3번째 항목(회수 도구)이 홈 사본 한 곳에만 의존하게 되어, 홈 사본이 사라지면 복구 수단이 없습니다. 버전 관리 밖의 파일이 유일한 정본이 되는 것이 위험입니다.

- **선택지 3. 동기화하지 않고 머리말에 '홈 사본이 최신'이라고만 적는다.**
  - (가) 범위: 레포 사본 머리말 1~2줄.
  - (나) 영향: 없습니다.
  - (다) 크기: 작음.
  - (라) 충돌: 두 사본이 계속 갈라지는 구조가 그대로 남습니다.

**권고안: 선택지 1(맞추기).** 근거는 세 가지입니다. 첫째, 홈 사본은 레포 사본의 순수한 상위 집합이라 옮기는 데 호환성 위험이 없습니다. 둘째, 레포 사본은 버전 관리와 시험 아래 있는 유일한 사본이고, 홈 사본은 버전 관리 밖입니다. 셋째, 삭제(선택지 2)는 이 레포를 다른 기계에서 쓰는 사람에게서 회수 수단을 없애는데 얻는 것은 약 280줄 감소뿐입니다. 이 선택은 제품 판단이 아니므로 사용자 확인 질문은 '정본을 레포로 둔다'는 한 줄이면 충분합니다.

**결정 없이도 먼저 할 수 있는 일.** 선택지 1은 지금 바로 TDD로 진행할 수 있습니다. (1) 새 기능 3건의 실패 시험을 `test/unit/test_read_subagent_report.py`에 먼저 씁니다(현재 레포 사본에는 옵션이 없어 argparse가 종료 코드 2로 거부하므로 빨갛게 실패함). (2) 홈 사본의 `write_calls`와 분기를 옮겨 초록으로 만듭니다. (3) 기존 5건과 새 3건을 함께 실행합니다(`uv run pytest test/unit/test_read_subagent_report.py`, 이번 조사에서는 실행하지 않았습니다).

**확인과 추정.** 확인: 두 파일의 `diff`(줄바꿈 제거 뒤 5개 덩어리), 줄 수, 해시, `.gitattributes` 속성, 시험이 부르는 함수 이름, 참조 위치(`git grep`). 추정: 홈 사본을 옮긴 뒤 기존 시험 5건이 통과한다는 것(실행하지 않음), `sys.stderr.reconfigure`가 pytest 캡처 아래에서도 동작한다는 것(`sys.stdout.reconfigure`가 이미 같은 방식으로 있어 같을 것으로 봄).
