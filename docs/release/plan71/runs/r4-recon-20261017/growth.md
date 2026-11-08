# R4 성장 묶음 정찰 보고서 (F039~F042)

작업 트리: C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저 (브랜치 codex/plan71-handoff-20261017). 읽기 전용 정찰이며 소스를 수정하지 않았다.
상태: 작성 완료(F039~F042, 권장 구현 순서, 충돌 지점, 외부 효과 경계). 시험·서버·DB는 실행하지 않았고 모든 근거는 정적 확인이다.

요약: F039~F042 모두 작업표를 만족하지 못한다. 공통 원인은 세 가지이다. 첫째, 클라이언트가 승인 상태를 정한다(`templateApproved`, 발송안 `status`, 예약의 `consentRef`·`accountId`). 둘째, 게시 계약(`ChannelPublishing`)과 목표 관측·판정(`record_observation`, `evaluate`)이 운영 경로에 연결되어 있지 않다. 셋째, 입지 자료의 출처 검증이 없고 서로 다른 출처의 같은 지표를 합산한다. 권장 순서는 공통 불변식 봉합, F042, F040, F039, F041이다.

## 1. P71-F039 · SNS 콘텐츠·브랜드 톤·예약 게시

- 현재 구현:
  - `POST /v1/growth/social-posts/drafts`는 요청 본문의 `tone`, `signature`를 그대로 이어 붙여 캡션을 만든다. 캡션은 `f"{voice.tone} {subject} 소식을 전합니다. {voice.signature}"`이며 생성 모델도 브랜드 근거 저장소도 없다(src/domain/entities/phase2_growth.py:188-203, src/infrastructure/api/growth.py:877-925).
  - `POST .../{post_id}/schedule`은 `social_posts.status`를 'scheduled'로 바꾸고 `scheduled_at`, `account_ref`, `consent_ref`를 메타데이터에 적는 내부 예약이다(growth.py:927-981). 응답은 `external_effect:false`, `execution_performed:false`를 상수로 고정한다(growth.py:2434-2450).
  - 게시 계약은 별도 모듈로 이미 있다. `ChannelPublishing`(approve, publish, release_due, cancel, resolve_unknown)과 대역 어댑터가 있고, 본문 번호·해시 승인, 멱등, 결과불명 needs_check, internal_scheduled와 provider_scheduled와 published 구분이 시험 167건으로 고정되어 있다(src/application/use_cases/channel_publishing.py, docs/release/plan71/stream-reports/stream-l5social-20261010.md 요약 §2). 그러나 라우트, 영속 저장소, 작업 실행기에 연결되지 않았고 `test_declared_surface_has_a_runtime_path.py:66`에 '공급자 승인 대기'로 등재되어 있다.
  - 웹 BFF는 `social-posts` GET만 있다(web/app/api/growth/social-posts/route.ts:4). 초안 생성, 예약 POST 경로와 편집 화면이 없다.
- 작업표 대비 공백:
  1. 브랜드 근거가 저장되지 않는다. 톤과 서명이 요청마다 클라이언트에서 오고, 매장 브랜드 사실(메뉴, 영업 정보, 금지어)을 저장하거나 검증하는 곳이 없다. 증거: `BrandVoice(identity.tenant_id, body.tone, body.signature)`(growth.py:2842 부근 라우터), 저장소 grep에서 brand 테이블 없음(src 안 brand_voice 사용처는 phase2_growth, customer_case 계열뿐).
  2. 편집과 버전이 없다. `social_posts`는 본문 한 칸(`body`)과 `content_metadata`뿐이고 revision 표, 편집 API, 본문 해시, 버전 번호가 없다. 증거: migrations/0015_phase2_platform.sql:209-222, 0020:8-12. l5social 보고서가 '초안 버전화(`social_post_versions`, 편집 API)는 F039 후속'이라고 남겼다.
  3. 승인 기록이 없다. 'draft'에서 'scheduled'로 가는 전이에 점주의 정확한 본문 승인이 필요하지 않고, 승인 대기열과 outbox에 연결되지 않았다. 같은 글을 `status in {draft, scheduled}`에서 다시 예약하면 예약 시각과 계정이 덮어쓰인다(growth.py:949-953, 974-978).
  4. 클라이언트가 권한 필드를 정한다. `accountId`와 `consentRef`는 본문 문자열이고, 서버는 비어 있지 않은지만 본다(growth.py:214-219, domain schedule_instagram 178-179 행). 반면 고객 동의는 `current_consent_records`로 검증한다(growth.py:1111-1128). 존재하지 않는 계정이나 동의 ID를 넣어도 예약된다.
  5. 읽는 곳만 있고 쓰는 곳이 없다. `published_at`, `media_refs`를 목록 API가 읽지만 기록하는 경로가 없고, `social_posts.status`에 CHECK 제약이 없어 다른 작성자가 'published'를 직접 쓸 수 있다(0015:216 `status text NOT NULL`, 트리거 없음).
  6. 내부 예약과 게시 결과를 구분하는 상태 값이 `social_posts`에 없다. 'scheduled' 하나가 내부 예약만 뜻하지만 화면은 '예약' 지표를 `tone:'good'`으로 보인다(web/lib/live-feature-types.ts:188-189). 경고 문구가 따로 붙어 있어 오해를 줄이지만, 상태 값 자체는 internal_scheduled와 provider_scheduled를 나누지 못한다.
  7. 게시 receipt, 취소, 결과불명 대사의 쓰는 곳이 `social_posts`에 없다. `channel_publishing`의 `PublicationLedgerPort` 저장소가 메모리 구현뿐이다.
  8. 채널 연결이 없다. Meta 연결 종류가 없고(`ConnectorKind`는 pos, review), 구글 리뷰 연결이 active여도 답글 쓰기 권한은 아니다. 증거: l5social 보고서 '미완료·위험' 5번.
  9. 시험이 닿지 않는 시나리오: 편집 후 재승인, 승인본과 다른 본문의 게시 거절, 브랜드 이탈(금지어, 사실과 다른 정보) 검출, 결과불명이 게시 성공으로 표시되지 않음. 현재 시험은 초안, 예약, 404인 publish 경로까지만 본다(test/integration/test_growth_api_pg.py:95-154, 280-289).
- 첫 반례 시험 후보:
  1. `test_schedule_requires_verified_publish_consent_and_account`: 존재하지 않는 `consentRef`, 다른 매장의 `accountId`로 예약하면 거절되어야 한다. 현재는 임의 문자열을 받아 200이다. 픽스처: 매장 A의 social_posts 초안, 채널 계정 연결 행(없는 상태), consent 행 없음.
  2. `test_edit_after_schedule_invalidates_the_approved_version`: 승인한 본문 번호와 해시로 예약된 글을 편집하면 예약이 막히거나 재승인이 요구되어야 한다. 현재 편집 경로가 없어 시험을 쓸 수 없다. 픽스처: 두 번호의 draft revision, 승인 기록.
  3. `test_scheduled_post_is_not_reported_published_without_receipt`: status를 'published'로 직접 UPDATE하려는 시도가 DB에서 막혀야 하고, 영수증 없이는 목록이 게시로 표시하지 않아야 한다. 현재 CHECK와 트리거가 없어 통과하지 못한다. 픽스처: app 역할로 UPDATE 시도(pg_admin 아님).
- 구현 크기: L. 근거: 브랜드 사실 저장소, draft revision 표와 편집 API, 승인-게시 영속 저장소(승인 표, 게시 표, receipt 표), `ChannelPublishing`을 라우트와 승인 대기열/outbox에 연결, 새 migration 3개 이상과 생성 타입, BFF POST, 화면이 함께 필요하다.
- 사용자 결정이 필요한가: 예. 질문: 실제 게시 대상을 Instagram, Facebook, 자체 채널 중 어디로 먼저 열고, 공급자 승인 전까지 점주 직접 게시 보조(복사, 알림)를 완료 기준에 넣어도 되는가?

## 2. P71-F040 · 한산 시간 광고·캠페인·지역 유입

- 현재 구현:
  - 기회 판정은 결정적이다. `GET /v1/growth/campaign-opportunities`가 예측, 재고, 직접원가 마진, 동의 대상, 불만과 수신거부율로 `recommend_campaign`, `observe_only`, `do_not_campaign`, `insufficient_data` 중 하나를 저장하고 근거 신선도를 함께 낸다(growth.py:1256-1668). '안함' 결과가 존재한다.
  - 발송안 `CampaignPlanBody`는 정확한 혜택 사실, 조용한 시간, 예산 상한, 마진 하한, 재고 상한을 검증하고 대상을 동결(immutable audience snapshot)한다. 멱등 재요청에서 철회·수신거부를 다시 본다(growth.py:345-382, 1810-1971, 1794-1808).
  - 결과는 수기 증명(`manual_campaign_result_attestations`)과 관찰 표로 받으며, 인과 주장은 DB CHECK로 막힌다. 네 표는 append-only 트리거와 UPDATE/DELETE 회수가 있다(migrations/0061_f10_campaign_opportunities.sql).
  - 실제 발송 함수는 PLAN_70 Phase 2에서 지워졌다(phase2_growth.py 머리말). 모든 응답이 `PROPOSAL_ONLY`, `external_effect_count=0`이다.
- 작업표 대비 공백:
  1. 클라이언트가 권한을 정한다. `CampaignBody.template_approved`는 요청 본문 불리언이고 그 값이 발송안 `template_approved`와 해시에 그대로 들어간다(growth.py:259, 1221-1228, 1924, 1954). 승인 대기열이나 승인 기록을 보지 않는다. 시험도 `plan_json["template_approved"] is True`를 기대한다(test_campaign_opportunity_api_pg.py:268).
  2. 발송안 `status`('preview', 'adopted', 'held')를 클라이언트가 INSERT 시점에 정한다(growth.py:355, 1961). 표가 append-only라 'preview'에서 'adopted'로 갈 전이 경로도 없다. 즉 '채택' 승인이 존재하지 않고 클라이언트가 처음부터 'adopted'를 보낼 수 있다. 증거: 0061의 CHECK는 허용 값만 제한한다.
  3. 예산 공급자가 없다. 기회 판정의 `budget_available`은 상수 True다(growth.py:123, 1464). `test_campaign_inputs_have_suppliers.py`가 이 공백을 사유와 함께 등재해 두었다. 월 예산, 누적 집행액, 광고 채널별 상한을 읽는 곳이 없다. `expected_cost_krw`와 `budget_cap_krw`는 모두 클라이언트 값이다(growth.py:316, 354).
  4. 현장 여건 입력이 대리값이다. 용량은 '예측 최대 수량'을 대리값으로 쓴다(`capacity_basis: forecast_peak_units_proxy`, growth.py:1493). 한산 시간의 인력 배치, 주방 처리 능력, 근무 계획을 읽는 곳이 없다. 후보 시간대도 상수 '14:00-17:00'이며 DB CHECK로 고정되어 있다(0061:15-16). 수요 곡선에서 한산 구간을 찾지 않는다.
  5. 수익성 측정이 비어 있다. 관찰 표에 실제 집행 비용, 쿠폰 사용 원가, 증분 매출 비교 열이 없다(`observed_sales_krw`, `redemptions`뿐). 적자 여부를 사후에 판정할 입력이 없다. 증거: 0061의 campaign_observations 열 목록.
  6. 중단이 없다. 진행 중 캠페인을 멈추는 API, 상태, 트리거(수신거부 급증, 불만, 예산 초과)가 없다. `grep stop|halt|pause`가 growth.py에서 0건이다. 관찰이 발송 직전 재검사나 중단 결정에 연결되지 않는다.
  7. 수기 증명이 계획 상태를 보지 않는다. 'held'나 'preview' 계획에도 결과를 붙일 수 있고(growth.py:2163-2177), `sends`가 동결된 대상 수 이하인지, `performed_at`이 미래가 아닌지, 계획의 쿠폰 상한 대비 `redemptions`가 넘지 않는지 서버가 보지 않는다.
  8. 실제 광고·메시지 집행이 없다. 카카오 친구톡 발송 함수와 지역 광고 채널(네이버, 당근 등)은 코드에 없고, 캠페인 채널은 'kakao_friendtalk' 한 가지로 고정이다(growth.py:1234). '지역 유입'은 어떤 입력도 없다.
  9. 단위가 다른 재고 확인과 동의 재검사는 이미 시험이 있다(test_campaign_opportunity_api_pg.py:202-330, 711-777). 반대로 닿지 않는 것은 '적자 시나리오가 계획 생성 단계에서 거절되는가'(마진 하한 검사는 클라이언트가 보낸 `margin_floor_rate`와 서버가 계산한 직접원가 마진을 비교하므로 일부 있음)와 '용량 초과 시 거절'이다. 용량은 판정에만 쓰이고 발송안에는 쿠폰 상한과 용량의 비교가 없다.
- 첫 반례 시험 후보:
  1. `test_client_cannot_self_approve_template_or_adopt_plan`: `templateApproved=true`로 캠페인을 만들고 `status:'adopted'` 발송안을 보내도, 승인 기록이 없으면 거절되거나 'preview'로 강제되어야 한다. 현재는 201과 `template_approved:true`다. 픽스처: 승인 대기열이 비어 있는 매장 A, 기회 recommend_campaign.
  2. `test_plan_exceeding_monthly_budget_or_capacity_is_refused`: 월 예산 행(새로 필요)을 10만 원으로 두고 이미 8만 원을 쓴 상태에서 5만 원 계획을 만들면 거절되어야 한다. 현재는 예산 공급자가 없어 통과한다. 픽스처: 예산 한도와 집행 장부 행.
  3. `test_attestation_requires_adopted_plan_and_bounded_counts`: 'held' 계획 또는 동결된 대상 수보다 큰 `sends`로 결과를 붙이면 거절되어야 한다. 현재는 201이다. 픽스처: 대상 1명인 계획과 sends=5 본문.
- 구현 크기: L. 근거: 예산 장부(월 한도, 집행 기록)와 캠페인 승인 전이, 중단 상태와 트리거, 관찰 표 확장(실비용, 비교 기준), 인력 입력(R3-A 근무 정본과 연결) 중 한 가지만 해도 새 migration과 API가 필요하고, 실제 집행은 공급자 계정이 필요하다.
- 사용자 결정이 필요한가: 예. 질문: 캠페인 예산의 정본은 점주가 월 한도를 직접 입력하는 값으로 시작해도 되는가, 아니면 광고 채널 계정의 청구 자료가 있을 때만 예산 판정을 켜야 하는가?

## 3. P71-F041 · 성장 목표·선택지·실행계획 재검토

- 현재 구현:
  - 목표를 접수하는 경로는 있다. `AutonomousIntentDeclaration`과 `ManagerGoalProposal`이 목표 묶음과 완료 조건을 검토 초안으로 받고, `PostgresManagerAcceptedGoals.read`는 점주가 접수한 목표의 업무 요약 문장 하나를 읽어 온다(src/domain/entities/autonomous_manager_intents.py:26-117, src/infrastructure/persistence/manager_accepted_goal_projection.py:21-76).
  - 목표의 성공 기준 계약이 이미 있다. 주 지표, 방어 지표, 보조 지표와 관찰 기간, 지표 약화 거절, 실제 관측이 없으면 달성이 아니라는 규칙이 있다(src/domain/entities/manager_goal_criteria.py:1-120, migrations/0310_p71_goal_outcome_criteria.sql).
  - 계획 수정(단계 추가와 취소, 무관한 단계 유지)도 있다(src/domain/entities/manager_plan_revision.py, src/infrastructure/persistence/manager_goal_plan.py). 그러나 이 모두가 재고, 인력, 마진, 지원사업 업무만 다룬다.
  - 가설, 선택지, 비용, 제약을 저장하는 구조는 없다. `src` 전체에서 hypothesis와 가설 검색이 0건이다.
- 작업표 대비 공백:
  1. 성장 업무를 목표에 묶을 수 없다. 선언의 `feature_id`는 `MANAGER_WORKLOAD_ROUTES`의 F03, F05, F06, F07로 제한되고(manager_workload_catalog.py:15-24, autonomous_manager_intents.py:38-41), 계획 도구의 `feature_id`도 같은 4개 Literal이다(src/infrastructure/agents/tools/manager_plan.py:91). F039~F042의 업무를 계획 단계로 더하면 거절된다.
  2. 읽는 곳만 있고 쓰는 곳이 없다. 목표 관측의 쓰기 함수 `record_observation`과 판정 함수 `evaluate`는 운영 경로에서 호출하는 곳이 없다. 호출은 시험 도우미 한 곳뿐이다(test/integration/test_manager_goal_criteria_pg.py:479). 반면 목표 진척 화면은 `manager_goal_outcome_evaluations`를 읽는다(manager_goal_progress.py:96-103). 따라서 성장 목표뿐 아니라 모든 목표의 판정이 운영에서 한 번도 나오지 않을 수 있고, 성장 목표는 항상 '관측 없음'에 머문다. 이 공백은 R2 공통 결함이며 F041이 의존한다.
  3. 지표의 측정이 서술에 그친다. `OutcomeMetric.definition`은 200자 이하 문장이고, 그 지표를 어느 정본(매출, 방문 수, 리뷰 평점, 캠페인 관찰)에서 계산하는지 서버가 결속하지 않는다(manager_goal_criteria.py:93-120). 그래서 '성장'이라는 말만 있고 숫자를 만드는 원천이 없다.
  4. 원천 변화에 따른 재검토에 성장 원천이 없다. 영수증 원천은 finance.menu_costs, finance.sales, schedule.vacancy_replies, grant.deadline_alerts, manager.completion_confirmations 5종이다(src/domain/entities/source_event_receipt.py:25-35). 리뷰, SNS 게시 결과, 캠페인 관찰, 입지 자료는 사건을 만들지 않고, 사건 대상도 F03과 F05 업무로 한정된다(src/domain/services/manager_event_mapping.py:38-52). 즉 '관련 계획만 재검토'의 관련성 판정이 성장 업무에는 정의되어 있지 않다.
  5. 선택지와 비용 비교가 저장되지 않는다. `manager_evaluate_decision`은 호출마다 구성하는 참고 자료이며 승인, 예산, 완료 판정을 바꾸지 못하고 결과를 저장된 선택지로 남기지 않는다(src/infrastructure/agents/tools/manager_evaluate_decision.py:1-15). 따라서 '안 함을 포함한 선택지와 비용·제약·관찰 기준'을 나중에 다시 열어 비교할 정본이 없다.
  6. 근거 없는 성장 약속을 막는 규칙이 성장 목표에는 적용되지 않는다. 기준값은 점주가 말했거나 현재 수치에서 가져온 값이어야 한다는 문장만 있고(manager_set_goal_outcome.py:80-86), 현재 수치와의 대조는 서버가 하지 않는다.
  7. 화면과 BFF가 없다. 성장 목표, 선택지, 재검토 이력을 보이는 표면이 없고, 기존 `web/app/api/growth/*`는 F039~F042의 초안과 조회뿐이다.
- 첫 반례 시험 후보:
  1. `test_growth_task_can_be_a_step_of_an_owner_goal`: 점주가 '한산 시간 매출 10% 개선' 목표를 접수하고 매니저가 F040 캠페인 검토 단계를 계획에 더한다. 현재는 `feature_id` 검증과 Literal에서 거절된다. 픽스처: 접수된 목표 1개, 기준 버전 1, 매장 A의 F10 기회.
  2. `test_goal_stays_not_observed_until_a_real_growth_source_writes_an_observation`: 캠페인 관찰 1건과 finance.sales 변경 뒤 판정을 호출해도 관측이 없으면 `not_observed`여야 하고, 관측 쓰기 경로가 있으면 `achieved`가 아니라 근거 있는 verdict여야 한다. 현재는 쓰기 호출자가 없어 시험을 쓸 수 없다. 픽스처: 주 지표 1개와 방어 지표 1개, 관찰 기간 7일.
  3. `test_unrelated_source_change_does_not_reopen_the_growth_plan`: 입지 자료 갱신이 캠페인 계획 단계를 다시 열지 않아야 한다. 현재는 성장 원천이 사건 대상이 아니어서 두 방향 모두 시험할 수 없다. 픽스처: 계획 단계 2개(캠페인, 입지)와 입지 원천 영수증.
- 구현 크기: L. 근거: 성장 기능 식별자를 업무 경로 4곳(선언, 계획 도구, 사건 매핑, 영수증 원천)에 더하고, 가설과 선택지 저장 표와 읽기 모델을 새로 만들며, 관측 쓰기와 판정 호출 경로를 운영에 연결해야 한다. 단일 파일 변경이 아니라 R2 공통 계약을 건드리므로 R3-B의 같은 파일 변경과 충돌하기 쉽다.
- 사용자 결정이 필요한가: 예. 질문: 성장 목표의 성공 지표로 허용할 측정 항목(매출, 방문 수, 리뷰 평점, 재방문률)과 각 항목의 정본 출처를 어디까지로 정하는가?

## 4. P71-F042 · 상권·입지 분석·매출 시뮬레이션

- 현재 구현:
  - `POST /v1/growth/location-briefs`는 요청자가 보낸 자료 행(주소, 경쟁점 수, 유동인구, 세대 수, 임대료, 출처 이름, 기준일)을 브리프 하나로 합쳐 저장하고, 기준일에서 신선도를 계산한다(growth.py:2268-2297, src/domain/entities/phase2_growth.py:479-597). 기준일이 없으면 오래됐는지 `None`(알 수 없음)으로 표시하고 요청 시각으로 대신 채우지 않는다.
  - `POST .../scenarios`는 전환율, 객단가, 영업일, 변동비율 4개 가정으로 월 매출 하나와 영업이익 하나를 계산하고 `estimate_basis='assumption_estimate'`를 붙인다(phase2_growth.py:617-644, growth.py:2316-2380).
  - 공식 원천 어댑터는 따로 있다. 소진공 상가정보와 국토부 상업업무용 실거래가 드라이버, 응답 DTO, 시험이 있으나 `growth.py`나 어떤 라우트에서도 호출하지 않는다(src/infrastructure/drivers/semas_stores.py, molit_trade.py). 구성 코드도 K-Startup만 조립한다(src/infrastructure/composition/open_data.py:96-123).
- 작업표 대비 공백:
  1. 출처가 검증되지 않는다. `source`는 1~300자 자유 문자열이고 시험은 'supplied:semas' 같은 이름을 쓴다(growth.py:568-579, test/integration/test_growth_api_pg.py:228-243). 공식 원천인지, 어느 데이터셋과 버전인지, 조회 시각과 URL이 무엇인지 저장하지 않는다. 즉 '공식 자료'와 점주가 지어 쓴 숫자를 구별할 수 없다.
  2. 서로 다른 출처의 같은 지표를 더한다. `make_location_brief`는 경쟁점 수, 유동인구, 세대 수를 출처별로 합산하고 임대료만 평균한다(phase2_growth.py:579-597). 시험이 이 합산을 정답으로 고정한다(유동인구 400과 200이 600, test_growth_api_pg.py:248). 같은 주소를 두 기관이 각각 센 값이면 이중 계산이다. 이는 AR-F042-E가 금지한 '다른 자료를 하나의 확정 전망으로 합침'에 해당한다.
  3. 범위·기간·단위 일치를 보지 않는다. 자료 행에는 좌표나 상권 범위, 조사 기간, 단위 열이 없고, 같은 문자열 주소만 같으면 합친다(phase2_growth.py:582-584). 반경이 다른 자료와 월간 자료와 일간 자료를 구별하지 못한다.
  4. 불확실성과 민감도가 없다. 시나리오는 점추정 하나이며 낮음, 기준, 높음 범위나 변수별 민감도를 계산하지 않는다(phase2_growth.py:617-644). 또한 영업이익은 변동비와 임대료만 빼므로 인건비, 공과금, 감가상각 같은 고정비가 빠져 이익이 크게 보인다. 시나리오 payload에는 '추정이며 보장이 아님' 문구도 없고(그 문구는 브리프의 `limitation`뿐이다, growth.py:2726-2736), 성공 보장 방지는 화면 쪽 경고에 의존한다.
  5. 오래된 자료가 계산을 막지 않는다. 신선도 한계 365일은 '제품 결정 대기' 상수이고(phase2_growth.py:483-484), 오래됐다는 표시는 읽기 때 붙지만 오래된 브리프로 시나리오를 만드는 것을 막거나 시나리오에 경고를 고정하지 않는다(growth.py:2316-2380).
  6. 추정과 실제 관측의 대조가 없다. 같은 매장의 실제 매출이나 전환율과 시나리오를 비교하는 읽기 경로가 없어, 가정이 현실과 얼마나 떨어졌는지 알 수 없다.
  7. 쓰는 곳은 있고 읽는 곳이 약하다. 웹 BFF에는 `location-briefs` GET만 있고 브리프 생성, 시나리오 생성과 시나리오 목록 경로가 없다(web/app/api/growth/location-briefs/route.ts:4, find 결과 growth 하위 route 6개). 즉 API는 되는데 화면이 시나리오를 보여 주지 못한다.
  8. 불변식이 없다. `location_scenarios`는 UPDATE와 DELETE가 app 역할에 허용되어 저장 뒤 payload를 다른 작성자가 바꿀 수 있다(migrations/0020_growth_draft_read_models.sql:76-85, 118). 같은 이유로 근거로 쓴 시나리오를 나중에 인용할 때 재현성이 보장되지 않는다.
- 첫 반례 시험 후보:
  1. `test_two_sources_for_the_same_metric_are_not_summed`: 경쟁점 수 8(소진공)과 4(다른 출처)를 넣으면 합 12가 아니라 출처별 값과 불일치 표시로 남아야 한다. 현재는 12로 합친다. 픽스처: 같은 주소, 서로 다른 출처 2건.
  2. `test_scenario_returns_a_range_and_refuses_a_stale_brief`: 기준일이 400일 전인 브리프로 시나리오를 만들면 거절되거나 경고와 범위(낮음, 기준, 높음)가 응답에 고정되어야 한다. 현재는 점추정과 정상 201이다. 픽스처: 기준일 `2025-09-01`의 브리프(서비스 시계 2026-10-17).
  3. `test_source_must_name_an_allowed_official_dataset`: `source='아무 말'`인 자료는 '출처 미확인'으로 분류되어 시나리오 입력에서 제외되어야 한다. 현재는 저장되고 계산에 들어간다. 픽스처: 허용 데이터셋 목록(소진공, 국토부)과 임의 문자열 자료 행.
- 구현 크기: M. 근거: 출처 모델과 합산 규칙 수정, 범위 계산, 시나리오 표 불변 트리거는 모두 저장소 안의 작업이고 새 외부 효과가 없다. 공식 원천 수집을 라우트에 잇는 부분은 API 키가 있어야 완결되므로 분리해서 계산하면 키 없이도 M에서 끝난다. 다만 표 제약과 BFF 경로와 화면까지 포함하면 2일에 가깝다.
- 사용자 결정이 필요한가: 예. 질문: 신선도 한계 365일과 허용 공식 원천 목록(소진공, 국토부 외 추가 여부)을 제품 결정으로 확정해도 되는가?

## 5. 권장 구현 순서와 충돌 지점

### 5.1 권장 구현 순서

0. 공통 불변식 봉합(S, 반나절~1일). 클라이언트가 권한을 정하는 필드를 먼저 닫는다. 대상은 `campaigns.template_approved`(요청 본문 불리언), `campaign_plan_versions.status`('adopted'를 INSERT 시점에 선택), `social_posts.status`(CHECK와 전이 트리거 없음)이다. 이 세 가지가 열려 있으면 이후 모든 시험이 '클라이언트가 이미 승인했다'는 전제 위에서 통과한다. 이 단계는 새 기능이 아니라 기존 쓰기 경로의 서버 소유화이므로 한 번에 처리하고, 그 결과를 F038(고객 묶음)과 맞춘다.
1. F042(M). 외부 효과가 없고 다른 기능이 입지 근거를 소비한다(F043). 합산 규칙, 출처 모델, 범위 일치, 범위형 시나리오, 불변 트리거, BFF 시나리오 경로를 먼저 끝낸다. 공식 원천 수집 연결은 API 키가 준비된 뒤로 미루되, 어댑터 입력을 기록된 응답 픽스처로 시험한다.
2. F040(L). 이미 기회 판정, 발송안, 수기 결과, append-only 표가 있어 가장 적게 새로 만든다. 예산 장부(월 한도, 예약, 정산), 발송안 승인 전이, 중단과 조정, 관찰 열 확장(실비용, 비교 기간, 쿠폰 사용), 용량과 근무 입력 연결을 더한다. 여기서 만든 관찰이 F041의 첫 성장 관측 원천이 된다.
3. F039(L). 브랜드 사실 저장, revision과 편집 API, 본문 해시 승인, PG 승인·게시·receipt 표, `ChannelPublishing`의 라우트·승인 대기열·outbox·주기 작업 연결을 더한다. 공급자 승인 전에는 시험 어댑터만 쓰고, 운영에서 'published'가 도달할 수 없다는 사실을 화면에 그대로 둔다. F040과 병렬로 시작해도 되지만 같은 `growth.py`를 건드리므로 모듈 분리가 먼저다.
4. F041(L). F039와 F040이 쓰는 원천(게시 결과, 캠페인 관찰, 매출)이 생긴 뒤 연결한다. 성장 기능 식별자를 업무 경로 4곳에 더하고, 목표 관측 쓰기와 판정 호출을 운영에 연결하며, 가설과 선택지 표를 만든다. SEAM-07의 수용 기준(게시 성공이나 매출 변화만으로 목표 성공을 선언하지 않음)은 이 단계의 반례 시험으로 고정한다.

### 5.2 같은 파일을 건드리는 충돌 지점

- `src/infrastructure/api/growth.py`(3076줄): F039, F040, F042가 모두 서비스 메서드, DTO, 라우터를 더한다. 같은 파일에 계속 더하지 말고 `growth_social.py`, `growth_campaign.py`, `growth_location.py`로 먼저 분리하면 병합 충돌이 줄어든다. 분리는 별도 선행 작업으로 두고 동작을 바꾸지 않는다.
- `src/domain/entities/phase2_growth.py`: F039의 `render_sns_draft`와 F042의 `make_location_brief`와 `make_location_scenario`가 한 파일이며, F038의 `consented_segment`도 같은 파일이다. 고객 묶음(F038)과 같은 시기에 고치면 충돌한다.
- `test/integration/test_growth_api_pg.py`: F039와 F042의 시험이 한 함수(`test_growth_drafts_are_durable_and_never_publish_or_send`)에 이어져 있다. 반례를 더할 때 함수 하나를 늘리지 말고 기능별로 쪼갠다.
- `test/integration/test_campaign_opportunity_api_pg.py`: F040과 F038이 같은 픽스처(`_CAMPAIGN`, `_CONSENT_2`)를 쓴다.
- migration 번호: 이 트리의 마지막은 0344이고, R3-B의 0343 재이동이 아직 인수 전이다. 새 번호는 R3-B와 R4 다른 묶음(고객, 인력재무, 지원사업, 문서)과 겹치지 않게 배정받아야 한다. 이 보고서는 번호를 정하지 않는다.
- 4개 등록부: 새 라우트는 `web/lib/api/generated.ts`, `web/lib/manager-bff.ts`, `web/lib/operation-routes.ts`, 경로 등록 시험에 모두 들어가야 한다. 세 파일은 이미 R3-B 변경으로 수정 중(git status M)이므로 R4 성장 작업은 그 변경이 인수된 뒤 시작해야 한다.
- `test/harness/test_declared_surface_has_a_runtime_path.py`: F039가 `channel_publishing`을 배선하면 `_UNWIRED_USE_CASES`의 해당 항목을 지워야 하고, 센서가 이를 강제한다.
- `test/conftest.py`의 `_DB_TABLES`: F039, F040, F041의 새 표를 모두 등재해야 한다. 한 사람이 한 번에 갱신하지 않으면 병합 충돌이 난다.
- `src/domain/services/manager_workload_catalog.py`, `manager_plan.py`의 Literal, `source_event_receipt.py`의 `SUPPORTED_RECEIPT_SOURCES`, `manager_event_mapping.py`: F041이 고치는 R2 공통 파일이다. R3-B와 R4 다른 묶음이 같은 목록에 항목을 더하면 의미 충돌이 날 수 있다.
- `web/lib/live-feature-types.ts`, `web/components/ConnectionsBoard.tsx`, `web/lib/publishing-channels.ts`: F039와 F042의 화면 변경이 겹친다. `publishing-channels.ts` 머리말이 승인 뒤 서버 값으로 바꾸라고 적고 있으므로 F039의 연결 상태 서버화가 이 파일을 지운다.

## 6. 외부 효과 경계: 구현 가능 범위와 승인·외부 계정 필요 범위

원칙: 이 저장소 안에서 실제로 구현하고 시험할 수 있는 부분은 승인 기록, 예산 장부, 내부 예약, 상태 전이, 대사, 시험 어댑터까지이다. 실제 게시와 광고 집행은 그 위에 얹는 공급자 어댑터이며, 승인 전에는 시험 어댑터가 '게시됨'을 기록하는 길이 열리면 안 된다. `ExternalEffect.SPEND`는 현재 쓰는 도구가 없으므로(src/domain/interfaces/ports/tool_execution.py:23) 예산 집행 도구를 만들 때 외부 효과 등록부에 SPEND로 먼저 등록해야 한다.

| 기능 | 저장소 안에서 구현·검증 가능 | 사용자 승인이 필요한 행위 | 외부 계정·계약이 필요한 부분 |
|---|---|---|---|
| F039 SNS 게시 | 브랜드 사실 저장, 본문 revision과 편집, 본문 번호와 해시 승인, PG 승인·게시·receipt 표, `ChannelPublishing` 배선, 내부 예약 방출 전 재검사, 결과불명 needs_check 대사, 점주가 직접 올린 뒤 게시 URL과 시각을 적는 수동 확인(owner_attested로 표시), 시험 어댑터로 외부 효과 차단 | 콘텐츠 버전마다 본문 해시, 계정, 시각을 묶은 게시 승인. 계정 연결 동의. 미디어 사용 권리 확인 | Meta 앱 등록과 App Review, 인스타그램 비즈니스 계정과 페이스북 페이지 연결, OAuth 토큰 발급과 `cred://` 보관. 이 계정과 심사가 없으면 'published'는 운영에서 도달할 수 없는 상태이다 |
| F040 광고·캠페인 | 월 예산 한도와 예약·정산 장부, 발송안 승인 전이, 중단과 조정, 관찰 열 확장(실비용, 비교 기간, 쿠폰 사용), 수기 결과 증명, 용량과 근무 입력 연결, 시험 어댑터로 SPEND 차단 | 월 예산 한도 설정. 캠페인안(대상, 문안, 예산, 기간) 승인. 중단 정책. 결제수단은 AI가 입력하지 않고 사용자가 직접 연결 | 카카오 비즈니스 채널과 발신 프로필, 메시지 대행사 계약, 템플릿 심사. 광고 플랫폼 계정(네이버 검색광고, 당근, Meta Ads)과 결제수단. 쿠폰 사용 계측을 위한 POS 연동. 광고성 정보 수신 동의는 F038의 동의 원장을 따른다 |
| F041 성장 목표 | 모든 부분(가설, 선택지, 관찰 기준, 목표 관측 쓰기, 판정 호출, 계획 재검토). 읽기와 계산만 하고 외부 효과가 없다 | 목표와 성공 지표는 점주가 정한다. 선택한 실행 업무의 승인은 F039와 F040의 경로를 따른다 | 없음. 단 지표 정본(매출, 리뷰, 방문)을 만드는 원천 연결이 선행이다 |
| F042 상권·입지 | 출처 모델, 합산 규칙, 범위 일치, 범위형 시나리오, 신선도 차단, 불변 트리거, BFF와 브리프 표시, 기록된 응답 픽스처 시험 | 외부 효과가 없으므로 실행 승인은 없다. 허용 원천 목록과 신선도 한계는 제품 결정이다 | data.go.kr 계정과 데이터셋별 활용신청 승인(소진공 상가정보, 국토부 상업업무용 실거래가), `DATA_GO_KR_API_KEY`(환경 변수로만), 추정으로 남은 요청 파라미터를 확정하는 라이브 시험 |

구현 가능 범위의 한계는 다음과 같이 정리한다.

1. 어디까지 구현하는가. F039는 '승인한 정확한 본문이 시험 어댑터를 통해 한 번만 나가고, 내부 예약과 공급자 예약과 게시가 서로 다른 상태로 남으며, 결과불명이 자동 재게시되지 않는' 단계까지 로컬 시험으로 완료할 수 있다. F040은 '예산 한도 안에서만 계획이 승인되고, 집행 전 재검사와 중단이 동작하며, 관찰이 인과로 과장되지 않는' 단계까지 같은 방식으로 완료할 수 있다.
2. 어디부터 사용자나 외부 계정이 필요한가. 실제 Instagram 또는 Facebook 게시, 카카오 친구톡 발송, 광고 구매, 결제는 전부 외부 계정, 승인 심사, 결제수단이 필요하고 AI가 대신할 수 없다. 이 부분은 R4 성장 단계의 로컬 인수와 분리해 'D단계(외부 인수)'로 남기고, 로컬 인수에서는 '공급자 승인 대기'로 명시한다. 이 구분을 지키지 않으면 F039의 'scheduled'를 게시 성공으로 읽는 사고가 다시 생긴다.
3. 승인 기록의 정본. l5social 보고서가 지적했듯 `ChannelPublishing`의 승인은 자체 원장이며 AGENTS.md의 승인 대기열과 outbox에 아직 연결되지 않았다(stream-l5social-20261010.md '미완료·위험' 3번). 실제 연결할 때 이 승인을 승인 대기열과 outbox 분배에 매핑하고, 외부 효과 등록부에 publish로 등록해야 한다. 이 매핑이 R4 성장 단계에서 가장 먼저 필요한 설계 결정이다.
4. 사용자 결정 요약. (a) 게시 대상 채널의 우선순위와 공급자 승인 전 '점주 직접 게시 보조'를 완료 기준에 넣을지, (b) 월 광고 예산의 정본을 점주 입력으로 시작할지, (c) 성장 목표의 허용 지표와 정본 출처, (d) 입지 자료의 신선도 한계와 허용 원천 목록이다.
