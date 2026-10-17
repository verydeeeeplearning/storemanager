# A단계 조사: 재고·공급, 고객·성장·분석 (P71-F032 ~ F044)

상태: 13개 기능 절과 영역 요약 작성 완료(정적 확인, 시험·PG·브라우저 미실행).

## 담당 기능 목록
- [x] P71-F032
- [x] P71-F033
- [x] P71-F034
- [x] P71-F035
- [x] P71-F036
- [x] P71-F037
- [x] P71-F038
- [x] P71-F039
- [x] P71-F040
- [x] P71-F041
- [x] P71-F042
- [x] P71-F043
- [x] P71-F044

---

표기 규칙: 경로는 모두 W(`C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저`) 기준 상대 경로입니다. '정적 확인'은 코드와 시험 파일을 읽기만 했고 실행하지 않았다는 뜻입니다. 이 단계에서 시험·PG·브라우저를 실행하지 않았습니다. `internal_operations.py`는 `IO`, `phase2_operations.py`는 `P2O`로 줄여 씁니다.

## P71-F032 · 재고·입출고·품목·포장 단위 관리

사용자 결과: 점주가 품목별 재고, 포장 단위, 실제 입고·반품·정정을 기록하면 검증된 단위로만 재고가 반영되고, 확인되지 않은 단위는 환산하지 않고 막힙니다.

| 칸 | 현재 경로(파일:줄, API, 화면, 시험) | 분류 | 근거·비고 |
|---|---|---|---|
| source | 정책 `PUT /v1/inventory/policies/{sku}`(IO:2429, 서비스 IO:457). 스냅샷 `POST /v1/inventory/snapshots`(IO:2451, 서비스 IO:535). 표 `inventory_policies`(버전·unit·pack_size·min_order_qty), `inventory_snapshots`(lines jsonb), 둘 다 append-only+FORCE RLS(`migrations/0056_f07_inventory_proposals.sql:8-53,157-197`). 입력 원천은 `USER_INPUT`·`CSV`만 허용(0056:38). BFF `web/app/api/inventory/policies/[sku]/route.ts`, `snapshots/route.ts` | 있음·연결됨(정적 확인) | 정책 버전 충돌은 `expected_version`으로 막음(IO:495-498). 입고·출고·반품·정정 이벤트 원천(이동 원장)은 없음. `grep inventory_movement|stock_ledger|goods_receipt` 결과 0건 |
| compute | `recommend_order_with_policy`(P2O:68-124): 단위가 다르면 `InvalidValue`로 차단(P2O:82-83), pack/최소수량 올림(P2O:94-96). 호출처는 IO:655(상태 조회)와 IO:881(발주 추천) 두 곳뿐 | 있음·연결됨(정적 확인) / 결함 1건 | 결함: 두 호출처 모두 `confirmed_inbound`를 넘기지 않아 항상 0(Grep으로 `src` 전체 확인). 이미 주문해 이동 중인 수량이 필요량에서 빠지지 않음. 단위 환산 표는 없고 '같은 문자열이어야 한다'만 있음 |
| prepare | 재고 상태 조회 `GET /v1/inventory/status`(IO:2483, 서비스 IO:598): 정책 없음 또는 단위 불일치 품목을 `blocked`+`unit_conversion_unavailable`로 표시(IO:646-669), 신선도 초과는 `inventory_stale`(IO:672) | 있음·연결됨(정적 확인) | 최신 스냅샷 하나만 읽음(IO:604-609). 정정용 스냅샷은 `UNIQUE(tenant,store,source_watermark)`(0056:47) 때문에 새 watermark가 필요하고, '이 스냅샷이 앞 스냅샷을 정정한다'는 연결 필드는 없음. `observed_at`이 더 오래된 정정은 최신으로 인정되지 않음(ORDER BY observed_at DESC) |
| act | 재고 수량을 바꾸는 승인된 효과 없음. 입고·반품·정정은 어떤 표도 `inventory_items.on_hand`나 스냅샷에 반영하지 않음. 반대로 발주 추천 입력의 `on_hand_units`가 `inventory_items.on_hand`를 덮어씀(IO:929-947, `ON CONFLICT DO UPDATE`) | 신규(입출고 원장) / 결함 1건 | 결함: `inventory_items`는 append-only가 아니고, 추천 요청 본문의 수량이 출처·버전 없이 정본처럼 덮어써짐(0015:245-255). 이 값을 읽는 곳은 거버넌스 반출(`governance/return_artifact.py:74`, `governance/store.py:196`) |
| verify | 시험: `test_f07_inventory_proposal_api_pg.py::test_inventory_to_manual_arrival_loop_never_claims_supplier_execution`(:85), `test_f07_write_routes_enforce_role_and_store_scope`(:358). 단위: `test/unit/operations/test_inventory_policy.py::test_policy_blocks_unknown_unit_conversion_and_cross_tenant_input`(:62), `::test_policy_rounds_projected_need_to_pack_and_minimum`(:41). 보안: `test/security/test_f07_inventory_proposal_security*.py`. 웹: `web/lib/inventory-entry.test.ts`, `web/components/InventoryEntryForm.test.tsx`, `web/app/api/inventory/inventory-write-routes.test.ts` | 평가 공백 | 단위 불일치 차단은 단위 시험으로만 확인됨. 정책 단위가 바뀐 뒤(포장 변경) 옛 스냅샷이 어떻게 보이는지, 동시 정정, 반품 후 음수 재고 방지를 실제 DB 상태로 확인하는 시험은 없음 |
| 화면 | `/store/inventory`(`web/app/store/inventory/page.tsx:23`): `InventoryEntryForm`(재고 입력·발주 규칙), `InventoryBoundaryNote`, `OrderProposalSection`. `unit`은 자유 텍스트 입력(`web/lib/inventory-entry.ts:76`) | 있음·연결됨(정적 확인) | 입고·반품·정정을 기록하는 화면은 없음. 단위 입력이 자유 문자열이라 'kg'와 'KG' 같은 표기 차이가 곧 불일치 차단으로 이어질 가능성이 있음(추정, 대소문자 정규화 코드를 찾지 못함) |

평가 공백
- 정책 단위 변경(포장 변경) 뒤 같은 품목의 옛 스냅샷·새 스냅샷 혼재 시나리오의 실제 상태 시험 없음.
- 동시 정정(같은 품목을 두 사용자가 같은 시각에 정정)에 대한 시험 없음. 정책 쪽은 advisory lock+`expected_version`이 있으나 시험은 단일 흐름뿐입니다.
- 확인되지 않은 단위로 입고 이벤트가 오는 경우를 재고 합계에서 거절하는 경로 자체가 없어 시험도 없음.

외부 조건
- 없음. 이 기능은 공급자·외부 계정이 필요하지 않고, 로컬 PG 기반으로 전부 확인할 수 있습니다(CSV는 `source_mode`로 구분되나 파일 업로드 경로는 확인하지 못함).

다음 B단계 후보
1. 입출고 원장 신규: 입고·반품·정정을 append-only 이벤트로 기록하는 표와 API를 만들고, 이벤트가 같은 품목의 정책 단위와 다르면 422로 거절합니다. 변경 파일 후보: 새 마이그레이션(`src/infrastructure/persistence/migrations/` 다음 번호), `IO` 또는 새 서비스 파일, `P2O`. 하위 계약: 품목·단위·snapshot·입출고. 시험: 새 `test/integration/test_f07_stock_movement_api_pg.py`와 `test/unit/operations/test_inventory_policy.py`. 끝나면 확인할 상태: 이벤트 표 행, 재고 상태 조회의 수량·`blocked` 사유. 겹침: F034(입고 대사)가 같은 표를 사용하므로 순서를 맞춰야 합니다.
2. `confirmed_inbound` 배선: 승인·주문 기록이 있고 아직 입고되지 않은 수량을 IO:655, IO:881 호출에 전달해 중복 추천을 막습니다. 변경 파일: `IO`. 시험: `test_f07_inventory_proposal_api_pg.py`에 '주문 기록 후 재추천 시 필요량 감소' 추가. 끝나면 확인할 상태: 추천 응답의 `formula_inputs.confirmed_inbound` 값. F034와 겹칩니다.
3. 추천이 `inventory_items.on_hand`를 덮어쓰는 경로(IO:929-947)를 최신 스냅샷 읽기로 교체하거나 출처·버전 컬럼을 붙입니다. 변경 파일: `IO`, 새 마이그레이션. 시험: 같은 시험 파일. 거버넌스 반출 시험(`governance/return_artifact.py` 관련)과 겹칠 수 있습니다.

## P71-F033 · 수요·피크 인력·발주 시점 예측

사용자 결과: 점주가 판매 기록 기반의 하루 예상 판매, 피크 인력, 매장 전체 발주 수요를 보되, 자료가 적거나 오래됐으면 그 사실과 예측의 한계를 함께 봅니다.

| 칸 | 현재 경로(파일:줄, API, 화면, 시험) | 분류 | 근거·비고 |
|---|---|---|---|
| source | 예측 입력은 호출자가 `POST /v1/ops/demand-forecasts` 본문(`posSamples`·`userInputSamples`: slot, units, qualityScore)으로 직접 보냄(IO:117-129, 라우트 IO:2382-2418). 실제 판매 원천은 `sales` 표(POS 웹훅이 기록, `src/infrastructure/api/pos_webhooks.py:738-760`)가 있으나, 예측이 이 표를 읽는 코드는 없음(`DemandSample(` 생성처는 IO:2390,2400 두 곳뿐) | 미배선 | 판매 시계열 원천(`sales`)과 예측 입력이 연결되지 않음. `DemandSample`에 시각 필드가 없어(`src/domain/entities/phase2_growth.py:352-366`) 자료 신선도·계절을 판단할 근거가 입력에 없음 |
| compute | `calculate_demand_forecast`(`phase2_growth.py:384-436`): POS 평균 품질이 기준 이상이면 POS 표본, 아니면 user_input 표본(신뢰도 0.5 고정), 둘 다 없으면 `disabled`. expected=표본 평균 올림, peak=최댓값, 인력=ceil(peak/units_per_staff), order_units=ceil(expected×order_days), seasonal=ceil(expected×season_multiplier). 응용 진입점 `run_demand_forecast`(`src/application/use_cases/phase2_growth.py:206-230`) | 결함 | 결함 1: 표본 수가 1개여도 `confidence`가 표본 평균 `quality_score`로 나옴(`:406`). 이 값은 자료 품질이지 예측 불확실성이 아님. 결함 2: peak를 표본 최댓값 하나로 정해 외삽하므로 이상치 1건이 인력 수를 결정함(`:423,431`). 결함 3: `season_multiplier`는 호출자 입력이고 계절을 자료에서 추정하지 않음. 결함 4: `horizon`은 문자열로 저장만 되고 계산에 쓰이지 않음(IO:809-822) |
| prepare | 저장: `forecasts` 표(`0001_init.sql:175-183`+`0015_phase2_platform.sql:309-311`)에 value=expected_units, quality_score, data_source, payload(`_forecast_item`, IO:2228-2242). 읽기 `GET /v1/ops/demand-forecasts`(IO:2419) | 있음·연결됨(정적 확인) / 결함 1건 | 결함: 계산에 쓴 입력 표본을 저장하지 않아(`payload`는 결과 항목만) 같은 입력으로 재계산·backtest를 할 수 없음. 멱등 키도 없어 같은 요청을 반복하면 행이 계속 쌓임(IO:809-822) |
| act | 없음. 예측은 읽기·계산 전용(`external_effect: False`, `autonomy_level: L2`)이고 발주·인력 효과로 이어지지 않음 | 해당 없음(설계상 효과 없음) | 발주 수량은 별도 경로(F032·F034)이며 두 값을 서로 빼지 않는 것이 의도임(`web/lib/demand-forecast.ts` 머리 주석) |
| verify | 단위: `test/unit/phase2/test_growth.py::test_demand_forecast_uses_quality_pos_then_user_fallback_and_can_disable`(:125). PG: `test/integration/test_internal_operations_api_pg.py::test_internal_operations_persist_deterministic_read_models_and_proposals`(:87)의 forecast 구간(:118-146). 웹: `web/lib/demand-forecast.test.ts`, `web/lib/live-feature-forecast.test.ts` | 평가 공백 | backtest는 없음. `grep backtest`는 평가 인프라(`src/infrastructure/evaluation/`, `eval_automation`)에서만 나오고 수요 예측과 관련된 것은 0건. 희소 자료(표본 1~2개)·오래된 자료·피크 외삽 시나리오를 실제 상태로 확인하는 시험이 없음 |
| 화면 | `/store/inventory` 안의 `DemandForecastSection`(`web/components/DemandForecastSection.tsx:20-64`, 읽기 전용, 저하 사유 표시, `FORECAST_SCOPE_NOTE`). 별도 표면 `forecast`(`web/components/LiveFeatureSurface.tsx:28`, 남은 `[surface]` 8개 중 하나). BFF는 GET만 있음(`web/app/api/ops/demand-forecasts/route.ts:4`) | 있음·연결됨(정적 확인) / 미배선 | 미배선: 예측을 만드는 POST의 BFF·화면이 없어 제품 화면에서는 예측을 새로 만들 수 없음. 화면은 '아직 수요 예측이 없습니다. 판매 기록이 쌓이면…'이라 안내하지만 판매 기록에서 예측을 만드는 경로가 없음 |

평가 공백
- 희소 자료(표본 1개, 슬롯 2개)에서 신뢰도·피크 인력이 과신되는지 확인하는 시험.
- 자료 신선도(오래된 표본)와 시점 오류(휴일·계절)를 다루는 시험. 입력에 시각이 없어 시험을 쓸 수 없는 상태입니다.
- 예측값과 이후 실제 `sales` 값을 비교하는 backtest와 오차 기록.

외부 조건
- 없음. 로컬 PG에 `sales`가 있으면 계산·검증을 전부 로컬에서 할 수 있습니다. 실제 POS 공급자 연동은 이 기능의 필수 조건이 아닙니다(웹훅 경로는 이미 `sales`에 기록함).

다음 B단계 후보
1. 입력 신선도·표본 수를 계약에 추가: `DemandSample`에 `observed_on`(날짜)을 넣고, `calculate_demand_forecast`가 표본 수·가장 최근 날짜·최소 표본 수 미달 사유를 결과(`reason`, 신규 `sample_count`·`stale`)로 반환합니다. 변경 파일: `src/domain/entities/phase2_growth.py`, `src/application/use_cases/phase2_growth.py`, `IO`의 `DemandSampleBody`·`_forecast_item`. 시험: `test/unit/phase2/test_growth.py`에 희소·stale 시나리오 추가. 끝나면 확인할 상태: `forecasts.payload`의 새 필드와 `degraded`/`reason`. 겹침: 없음(F044의 `phase2_growth.py` 사용은 다른 함수).
2. 입력 표본과 backtest 기준 저장: 요청 표본을 `payload.inputs`로 저장하고, 같은 매장의 이후 `sales`로 오차를 계산하는 읽기 함수를 추가합니다. 변경 파일: `IO`(create_demand_forecast, list_demand_forecasts), 새 순수 함수. 시험: `test_internal_operations_api_pg.py`에 sales 행 삽입 후 오차 확인. 확인할 상태: `sales`와 `forecasts` 행 대조.
3. 신뢰도 이름 정정: pos 경로의 `confidence`가 자료 품질임을 `data_quality`로 분리하고 화면 문구(`web/lib/demand-forecast.ts` 신뢰도 표시, `web/lib/feature-vocab.ts`)를 맞춥니다. 변경 파일: 위 둘과 `web/lib/live-feature-types.ts`. 시험: `web/lib/demand-forecast.test.ts`. F040(수요 수치 계약 사용)과 겹칠 수 있으므로 필드 이름을 먼저 정해야 합니다.

## P71-F034 · 발주 추천·주문 승인·납기·입고·청구 대사

사용자 결과: 점주가 발주안을 확인해 정확히 승인한 범위만 주문하고, 주문 수락·실제 입고·청구를 각각 따로 확인하며, 같은 주문이 두 번 나가지 않습니다.

| 칸 | 현재 경로(파일:줄, API, 화면, 시험) | 분류 | 근거·비고 |
|---|---|---|---|
| source | 입력: 재고 정책·스냅샷(F032), 발주 추천 요청 `POST /v1/ops/order-recommendations`(본문 `onHandUnits`·`dailyUsageUnits`·`leadTimeDays` 등, IO:132-144, 라우트 IO:2491). 공급자 정보는 정책의 `supplier_id` 문자열뿐(0056:20) | 있음·연결됨(정적 확인) / 결함 | 추천이 최신 스냅샷을 읽지 않고 요청 본문 값을 씀. 증거 표시는 `inventory_watermark = input:{idempotency_key}`(IO:981)로, 스냅샷 id와 연결되지 않음. 공급자 계정·카탈로그·납기 약속 원천은 없음(`grep supplier`는 문자열 ID만 나옴) |
| compute | 추천 수량 `recommend_order_with_policy`(P2O:68-124). 정책이 없으면 `recommend_order`(P2O:36-65)를 쓰고 단위를 `"ea"`로 고정(IO:875) | 결함 3건 | 결함 1: 정책 없는 경로가 단위 `ea`를 가정한 발주안을 만들고 경고만 붙임(IO:875-877). 이후 `create_order_proposal_version`은 정책이 없거나 단위가 다르면 422로 막아(IO:1136-1139) 그 발주안은 새 버전을 만들 수 없음. 결함 2: 정책이 있을 때 저장되는 `proposal`의 `lead_time_days`·`target_cover_days`는 요청 값이고 실제 계산은 정책 값을 씀(IO:911-915 대 IO:881-895). 기록된 근거와 계산 근거가 다를 수 있음. 결함 3: `confirmed_inbound` 미전달(F032 참조)로 이동 중 수량을 빼지 않아 같은 품목 재추천이 중복 발주를 유도함 |
| prepare | 불변 준비본: `order_proposal_versions`(payload_hash, item_lines, policy_versions, append-only, 0056:54-88). 새 버전 `POST /v1/order-proposals/{id}/versions`(IO:1094-1216, 수량만 수정, 공급자 1개 묶음 유지 IO:1148-1149), 내보내기 `…/export`(IO:1218-1290, csv/text, `external_order_performed=false`) | 있음·연결됨(정적 확인) | 준비본은 있으나 '정확한 승인' 대상으로 묶는 승인 레코드가 없음. `internal_operations.py` 안에 `approval`·`outbox` 참조 0건(Grep). 승인 계약 006이 이 준비본의 `payload_hash`를 받는 연결은 없음 |
| act | 외부 주문 효과 없음. 대신 점주가 밖에서 주문한 뒤 `POST …/manual-order-attestations`(IO:1292-1374)로 주문 사실을 적고, 도착을 `POST …/arrival-events`(IO:1376-1470)로 적음. `provider_receipt`는 항상 false(0056:121,147). 보안 시험이 공급자 발송 경로 부재를 못 박음(`test/security/test_f07_inventory_proposal_security.py:37-46`) | 신규(공급자 주문 어댑터·승인 후 outbox) / 결함 3건 | 결함 1: 같은 준비본에 서로 다른 idempotency key로 주문 기록을 여러 번 넣을 수 있음(`manual_order_attestations`에 `(proposal_id, proposal_version)` 유일 제약 없음, 0056:110-131). 중복 주문 방지는 키 일치에만 의존함. 결함 2: 같은 키로 재시도하면 원래 결과를 돌려주지 않고 409를 줌(IO:1353-1354, 1437-1438). 응답 유실 후 점주가 영수 번호를 다시 받을 수 없음. 대조: 문의 쪽은 재생 응답이 있음(`_replayed_inquiry_event`, IO:2030). 결함 3: 도착 기록 서버 검증에 '주문 기록 존재'·'도착 시각이 주문 이후'·'수량 합계 대비 발주 수량' 검사가 없음(IO:1376-1470, `allowed_units`는 단위만 대조). 주문 기록 전 도착 차단은 화면에서만 함(`web/lib/order-actions.ts:47` 계열 시험) |
| verify | PG 통합 시험 `test_inventory_to_manual_arrival_loop_never_claims_supplier_execution`(`test_f07_inventory_proposal_api_pg.py:85`): 정책→스냅샷→추천→새 버전→export→수기 주문→부분 입고(8)→입고 완료(4)→케이스 `resolved`. 사례 동기화 시험 `…:272`. 보안 PG 시험 `test/security/test_f07_inventory_proposal_security_pg.py:17` | 평가 공백 / 결함 1건 | 결함: 전체 입고 이벤트(`event_type="received"`)가 오면 수량과 무관하게 케이스를 `resolved`로 전이함(IO:1448-1461). 위 통합 시험에서 12 중 8+4=12라 통과하지만, 합계 불일치를 거절하는 시험·코드가 없음. 평가 공백: 응답 유실 재시도, 부분 입고 누적, 동일 주문 중복 시도, 청구서 대사 시험은 없음 |
| 화면 | `/store/inventory`→`OrderProposalSection`, `/store/orders/[proposalId]`(`web/app/store/orders/[proposalId]/page.tsx:15-36`) 의 `OrderProposalActions`(`web/components/OrderProposalActions.tsx`): 새 판, 발주서 만들기, 주문 기록, 도착 기록. 시험 `web/components/OrderProposalActions.test.tsx`, `web/lib/order-actions.test.ts`, `web/lib/order-proposal.test.ts` | 있음·연결됨(정적 확인) | 청구·납기 약속·승인 화면은 없음. 화면 문구는 '공급사에 아무것도 가지 않음'을 명시함(`OrderProposalActions.test.tsx:71`) |

평가 공백
- 응답 유실 후 같은 키 재시도(현재 409), 서로 다른 키의 동일 준비본 중복 주문 기록, 부분 입고 누적, 입고 수량이 주문 수량을 넘는 경우에 대한 실제 상태 시험.
- 청구서·납기 약속 같은 외부 원천이 없어서 청구 대사 시험은 만들 수 없음.

외부 조건
- 실제 주문·수락·청구는 공급자 계정과 기능 범위 결정이 필요하고 작업표도 '공급자 기능·승인 계약·실 주문 범위 결정 뒤'로 보류했습니다. 이 보고서는 해당 조건을 해제하지 않습니다.
- 로컬에서 대역 없이 확인할 수 있는 범위: 수기 주문·도착 기록의 서버 검증(합계, 순서, 중복), 케이스 전이, 준비본 불변성. 공급자 수락/청구는 시험 adapter로만 가능합니다.

다음 B단계 후보
1. 수기 주문·도착 기록의 서버 검증 보강(외부 조건 없음): ① `manual_order_attestations`에 같은 준비본 중복 방지(유일 제약 또는 서비스 검사), ② 같은 키 재시도 시 원래 결과 반환, ③ 도착 기록 시 주문 기록 존재·시각 순서·누적 수량 합계를 검사하고 `received`는 합계가 발주 수량과 같을 때만 `resolved`로 전이. 변경 파일: `IO`(attest_manual_order, record_order_arrival), 새 마이그레이션. 시험: `test_f07_inventory_proposal_api_pg.py`에 중복·재시도·합계 불일치 시나리오 추가. 확인할 상태: `manual_order_attestations`/`order_arrival_events` 행 수와 `manager_cases.lifecycle`. F032 후보 1과 같은 파일이므로 순서를 맞춰야 합니다.
2. 추천 계산 일관성 수정: 정책 없는 경로의 `ea` 가정 제거(발주안 생성 거절 또는 `blocked`), 저장되는 `lead_time_days`·`target_cover_days`를 정책 값으로 기록, `confirmed_inbound`에 미입고 주문 수량을 연결. 변경 파일: `IO`(IO:845-1023), `P2O`. 시험: `test/unit/operations/test_inventory_policy.py`, 위 통합 시험. 겹침: F032 후보 2.
3. 승인 연결(공급자 범위 결정 뒤): 준비본 `payload_hash`를 정확한 승인 레코드와 outbox에 연결. 이 후보는 하위 계약 006(정확한 승인)과 공급자 결정이 선행되어야 하므로 B단계에서 하지 않고 D단계 후보로 둡니다.

## P71-F035 · 문의 분류·응답 준비·후속

사용자 결과: 점주가 고객 문의를 접수하면 필요한 사실을 직원에게 확인하고, 사실에 맞는 답변 초안을 만들어 직접 게시한 뒤, 고객의 재응답까지 같은 사건에서 이어서 봅니다. 문의 접수와 해결·후속이 한 사건에 남습니다.

`CC`는 `src/infrastructure/api/customer_cases.py`, `CCE`는 `src/domain/entities/customer_case.py`, `CCU`는 `src/application/use_cases/customer_cases.py`입니다.

| 칸 | 현재 경로(파일:줄, API, 화면, 시험) | 분류 | 근거·비고 |
|---|---|---|---|
| source | 수기 접수 `POST /v1/customer-cases`(CC:979-988, 서비스 CC:606-642, 본문 `ManualIntakeBody` CC:113-137). 원문은 `redacted:` 참조만 받고 원문 보관은 `quarantine:` 참조(CC:92-107,113-125). 같은 접수는 중복 제거(`deduplicated`) | 있음·연결됨(정적 확인) | 자동 인입 원천(메신저·리뷰 커넥터)은 없음. `web/lib/customer-intake.ts` 머리 주석이 '커넥터가 없다'를 명시. 리뷰 웹훅 `create_review_webhook_router`(`src/infrastructure/api/main.py:766`, 구현 `src/infrastructure/api/review_webhooks.py`)는 별도 경로로 `customer-cases`에 연결되지 않음(Grep: `review_webhooks.py`와 리뷰 persistence에 `customer_case` 참조 0건, 정적 확인) |
| compute | 분류: `case_type`(`inquiry`·`review_issue`), `severity`, `sensitivity`를 점주가 직접 고름(`CCE:18-26`, `web/lib/customer-intake.ts:29-46`). triage는 상태 전이만(`CCU:89-102`). 답변 초안 본문은 호출자가 만든 `body_ref`+`body_sha256`을 저장할 뿐 생성하지 않음(CC:139-150, CC:644-698) | 신규(자동 분류·답변 생성) / 결함 1건 | 결함: `factual_claim_refs`는 선택이고 저장된 사실 응답과 대조하지 않음(CC:660-690). 사실에 없는 주장도 초안으로 저장됨. 삭제 이력: `prepare_review_reply_draft` 등은 PLAN_70 Phase 2에서 지워짐(`CCU` 머리 주석) |
| prepare | 사실 요청 `…/fact-requests`(CC:700-734, 내부 질문 묶음, 고객에게 나가지 않음), 사실 응답(CC:736-829, staff 허용·멱등 키·재생 검사), 초안 `…/drafts`(CC:644-698) | 있음·연결됨(정적 확인) | 사실 응답은 요청별·멱등 키별 참조로 재생 응답을 돌려줌(CC:746-770). 초안은 `preview_hash`로 불변 판 번호(CC:660-675) |
| act | 수기 게시 진술 `…/manual-attestations`(CC:831-857): 저장된 초안 판 번호가 있어야 하고 외부 참조는 유일해야 함(`CCE:667-688`). 해결 `…/resolve`(CC:904-945): 답변류 사유는 게시 진술이 있어야 함(`CCE:755-790`). 재오픈 `…/reopen`(CC:859-902). 케이스 투영은 접수·재오픈·해결에서만 갱신(CC:628-637, 887-900, 935-945) | 있음·연결됨(정적 확인) / 미배선 3건 / 결함 1건 | 미배선: 도메인에는 `AWAITING_RESPONSE_APPROVAL`·`WAITING_CUSTOMER`·`NEEDS_SCOPED_SPECIALIST_OR_OWNER` 상태와 `record_provider_publish_receipt`(`CCE:690-723`)가 있으나 API에서 이 상태로 가는 라우트·호출이 없음(Grep: `src` 안 호출은 도메인 파일뿐). 그 결과 `NO_RESPONSE` 해결 사유는 `waiting_customer` 상태를 요구하는데(`CCE:778-782`) 그 상태에 도달할 수 없음. 결함: 재오픈이 '등록된 신호'인지 검사할 때 계약을 요청 본문의 `reopen_signal_ref` 하나로 만들어(CC:880-882) 검사가 항상 통과함. 어떤 문자열도 신호가 됨 |
| verify | PG 통합: `test_customer_case_api_pg.py::test_manual_customer_case_full_loop_is_durable_and_has_no_external_effect`(:82, 접수→중복→초안→409→게시→해결→재오픈), `::test_fact_request_is_durable_scoped_and_never_claims_delivery`(:237), `::test_staff_fact_response_is_scoped_idempotent_and_projects_request_lifecycle`(:291), `::test_customer_case_api_enforces_role_store_tenant_and_safe_body_contract`(:385). 웹: `CustomerCaseIntake.test.tsx`, `CustomerFactCheck.test.tsx`, `CustomerReplyForm.test.tsx` | 평가 공백 | 초안이 사실 응답과 어긋나는 경우, 민감도 `high` 사건의 처리, SLA 초과, 담당 변경은 시험이 없음. 허위 답변 방지는 현재 계약에 없는 동작이라 시험도 없음 |
| 화면 | `/store/inquiries`(`web/app/store/inquiries/page.tsx`, F08 목록+`CustomerCaseIntake`), 상세 `/store/inquiries/[caseId]`(`CaseDetailShell`+`CustomerFactCheck`+`CustomerReplyForm`). BFF `web/app/api/customer-cases/route.ts`, `[caseId]/[action]/route.ts` | 있음·연결됨(정적 확인) | 동명 화면이 있음: `/support`(`web/app/support/page.tsx`, `SupportInquiry`)는 `/v1/inquiries`(IO:2681-2790, 테이블 `inquiry_threads`)로 점주→본사·플랫폼 문의이고 고객 문의가 아님. `/api/inquiries`도 이 경로임(`web/app/api/inquiries/route.ts:48`). 두 경로가 서로 연결되지 않아 혼동 방지는 이름·주석에만 의존함 |

평가 공백
- 사실 응답에 없는 주장을 담은 초안이 저장되는지(허위 답변), 민감 사건에서 공개 답변 전 추가 확인이 강제되는지.
- SLA 초과 후 케이스 투영(`stale_after`) 변화, 담당자 변경(owner)·재배정.
- `/support` 문의와 고객 문의 사이의 오분류(실제 상태로 확인하는 시험 없음).

외부 조건
- 자동 접수(메신저·리뷰 플랫폼)와 공급자 게시 영수증은 외부 계정·채널이 필요합니다. 현재 수기 접수·수기 게시 진술은 로컬 PG만으로 확인할 수 있습니다.
- 보류 중인 외부 조건은 해제하지 않았습니다.

다음 B단계 후보
1. 재오픈 신호 검증 수정과 후속 상태 연결: 재오픈 계약을 요청 본문이 아니라 서버가 아는 신호(고객 인바운드 상호작용 id 등)로 구성하고, `waiting_customer`로 가는 라우트(예: 게시 진술 뒤 자동 전이)를 추가해 `no_response` 해결이 닿게 합니다. 변경 파일: `CC`(reopen, attest), `CCU`, 필요 시 `CCE`. 시험: `test_customer_case_api_pg.py`에 신호 위조·waiting_customer 도달 시나리오 추가. 확인할 상태: `customer_cases.state`, 케이스 투영 `lifecycle`. 겹침: F037(리뷰 답변·고객 확인)이 같은 상태를 사용합니다.
2. 초안의 사실 대조: `draft()`에서 `factual_claim_refs`가 해당 케이스의 저장된 사실 응답(`_fact_responses`, CC:378)에 있는지 검사하고, 없으면 `policy_warnings`에 강제 기록하거나 422로 거절합니다. 변경 파일: `CC`(draft). 시험: 같은 통합 시험 파일. 확인할 상태: `customer_cases` 초안 행의 경고. 하위 계약: 고객 Case·분류·facts.
3. 케이스 투영 보강: 초안·사실 요청·게시 진술에서도 `manager_cases`를 갱신해 접수와 후속이 같은 사건으로 보이게 합니다(현재 접수·재오픈·해결만). 변경 파일: `CC`, `src/infrastructure/persistence/manager_case_projector.py` 호출부. 시험: 위 통합 시험의 `manager_cases` 조회 단언 확장.

## P71-F036 · 예약·변경·취소·노쇼·재예약

사용자 결과: 점주가 예약의 후보·확정·변경·취소·노쇼·재예약 상태를 실제 원천 기준으로 구분해 보고, 취소된 예약에 옛 안내가 나가지 않으며 같은 시간대에 이중 확정되지 않습니다.

| 칸 | 현재 경로(파일:줄, API, 화면, 시험) | 분류 | 근거·비고 |
|---|---|---|---|
| source | 예약 원천 없음. 예약 표·상태·capacity·공급자 연동이 `src`, `migrations`, `web`에 없음(Grep `reservation|booking|no_show|예약` 결과에서 고객 예약과 관련된 항목은 아래 한 곳뿐이고, 나머지는 모델 예산 예약·교대 이중 배정·Instagram 내부 예약 등 다른 뜻) | 신규 | 유일한 접점은 고객 사건의 문자열 배열 `order_or_reservation_refs`(`migrations/0055_customer_cases.sql:13`, `CC:131-133`, `CCE:245`)이며 형식·상태·존재 검증이 없는 불투명 참조. 이 배열은 추가만 가능(0055:193) |
| compute | 없음. 예약 상태 전이(후보→확정→취소→재예약)·capacity 충돌·노쇼 판정 로직 없음 | 신규 | 비슷한 이름의 `DOUBLE_BOOKING`(`src/domain/entities/shift.py:29`, `labor_constraints.py:265-279`)은 직원 교대 중복이며 고객 예약과 무관함 |
| prepare | 없음. 예약 변경·취소 안내 문구 준비본 없음 | 신규 | 고객 안내 준비는 F035 답변 초안(`CC:644-698`) 구조를 재사용할 수 있으나 예약 상태와 연결된 불변 준비본은 없음 |
| act | 없음. 확정·취소·안내 발송 모두 외부 효과 경로 없음 | 신규 | 안내 발송은 정확한 승인·outbox·영수증이 선행이어야 하고 예약 공급자 연동은 F049(연결 설정)·F070(검토된 MCP·커스텀 연동)에 달려 있음 |
| verify | 시험 없음. 문자열 참조 보관 자체를 확인하는 시험도 접수 본문 구성(`web/lib/manager-bff.ts:904`) 외에는 찾지 못함 | 평가 공백(신규 기능이라 시험 대상 없음) | 이중 확정·취소 직전 안내·노쇼 추정을 실제 상태로 확인하는 시험은 계약이 생겨야 작성 가능 |
| 화면 | 없음. `/store/inquiries`의 접수 폼(`web/components/CustomerCaseIntake.tsx`, `web/lib/customer-intake.ts`)은 예약 참조 입력 칸이 없고 BFF 검증기만 `orderOrReservationRefs`를 허용함(`web/lib/manager-bff.ts:904`) | 신규 | 예약 목록·상세·상태 화면 없음 |

평가 공백
- 전부 신규라 현재 실패하는 시험은 없습니다. 먼저 계약을 정해야 합니다.

외부 조건
- 예약 원천이 어디인지(네이버 예약·캐치테이블 등 외부 서비스, POS 내장, 수기 입력)가 정해지지 않았습니다. 공급자 연동이면 외부 계정·승인된 연결(F049)이 필요하고 로컬에서는 시험 adapter로만 확인할 수 있습니다.
- 수기 입력 원장만으로 후보/확정/취소/재예약 구분, 이중 확정 방지, 취소 후 옛 안내 차단은 로컬 PG에서 대역 없이 확인할 수 있습니다. 노쇼는 사람이 기록한 사실로만 다루고 추정으로 확정하지 않는 규칙이 필요합니다.
- 보류 중인 외부 조건은 해제하지 않았습니다.

다음 B단계 후보
1. 수기 예약 원장 계약(외부 조건 없음): 새 마이그레이션에 `bookings`(상태 `candidate|confirmed|cancelled|no_show_recorded|rebooked`, `version`, 시간대 슬롯, 사용자 기록 근거)와 append-only 이벤트 표를 만들고, 같은 매장·슬롯의 이중 확정을 DB 제약+version CAS로 막습니다. 변경 파일: 새 마이그레이션, 새 `src/infrastructure/api/bookings.py`와 도메인 파일, `src/infrastructure/api/main.py`(라우터 등록과 OpenAPI 등재 시험). 하위 계약: 예약 typed 계약. 시험: 새 `test/integration/test_booking_api_pg.py`(후보→확정→취소 경합, 이중 확정 409). 확인할 상태: `bookings` 행 상태와 이벤트 순서. 겹침: 새 라우트는 등록부 네 곳을 지나야 하므로(메모리 '새 라우트는 등록부 넷을 지난다') 기존 센서와 함께 점검해야 합니다.
2. 취소 후 안내 차단: 고객 안내 초안(F035 `ResponseDraftVersion`)이 예약 상태가 `cancelled`면 게시 진술을 거절하도록 `record_manual_publish_attestation` 앞에 예약 상태 확인을 추가합니다. 변경 파일: `CC`(attest), 새 예약 조회. 시험: 후보 1의 시험 파일. 후보 1 이후에만 가능하며 F035 후보 2와 같은 함수 근처라 순서를 맞춰야 합니다.
3. 고객 사건과 예약의 연결: `order_or_reservation_refs`를 형식(`booking:<uuid>`)으로 검증하고 해당 매장 예약인지 확인합니다. 변경 파일: `CC`(intake). 시험: `test_customer_case_api_pg.py` 확장. 후보 1 이후.

## P71-F037 · 리뷰 답변·불만 회복·고객 확인

사용자 결과: 점주가 리뷰·불만을 받으면 사실을 확인하고, 승인한 답변(개인정보 제외)을 게시한 뒤, 보상·조치 결과와 고객 확인이 끝날 때까지 사건이 닫히지 않습니다.

`GR`은 `src/infrastructure/api/growth.py`입니다.

| 칸 | 현재 경로(파일:줄, API, 화면, 시험) | 분류 | 근거·비고 |
|---|---|---|---|
| source | 리뷰 수집 두 길: ① 수기·인증 호출 `POST /v1/growth/reviews`(GR:2258, 서비스 GR:672-720, 플랫폼 google·naver·kakao·baemin), ② 서명된 웹훅 `POST /v1/growth/reviews/webhooks/{tenant_id}/{connection_id}`(`src/infrastructure/api/review_webhooks.py:102`, 도메인 `ingest_review_webhook` `src/application/use_cases/phase2_growth.py:82-146`, main.py:766). 불만 사건은 별도로 `POST /v1/customer-cases`의 `review_issue` 유형(F035 CC:113) | 있음·연결됨(정적 확인) / 미배선 | 미배선: 수집된 `reviews` 행에서 고객 사건(`customer_cases`)이나 관리자 케이스를 만드는 연결이 없음(`review_webhooks.py`와 `GR`에 `customer_case`·`FeatureCaseProjection` F08 참조 0건. `GR`의 케이스 투영은 F10 한 곳뿐, GR:1426-1430). 결함 의심: 수기 수집은 같은 `source_row_id` 재전송 시 본문·별점을 덮어씀(GR:696-707, `DO UPDATE SET body=…`)이라 이전 본문이 남지 않음. 웹훅 쪽도 같은 제약(`review_webhooks.py:285-288`)을 씀 |
| compute | 답변 초안 `POST /v1/growth/reviews/{id}/draft-reply`(GR:2276, 서비스 GR:736-772) → `render_review_reply`(`src/domain/entities/phase2_growth.py:81-93`): 별점 4 이상·3·2 이하 세 고정 문장에 어조·서명을 붙임 | 결함 | 결함: 리뷰 본문(불만 내용)·확인된 사실·조치를 읽지 않고 별점만 봄. 불만 회복 답변이 아니라 상용구임. 초안에 사실 근거 필드도 없음(`review_replies` 열: draft, status, published_at, `GR:752-764`). 같은 리뷰에 호출할 때마다 새 초안 행이 생기고 멱등 키·판 번호가 없음 |
| prepare | 승인 가능한 불변 준비본 없음. 고객 사건 쪽 초안은 판 번호+`preview_hash`를 갖지만(F035 CC:644-698) 리뷰 초안(`review_replies`)과 연결되지 않음 | 미배선 | 두 초안 체계(`review_replies` 대 `customer_cases` 초안)가 병존함 |
| act | 게시 경로 없음: `POST …/reviews/{id}/publish`는 404로 확인됨(`test_growth_api_pg.py:280-283`). 구글 외 플랫폼은 공식 답글 API가 없어 게시는 사람이 함(`phase2_growth.py:104-106` 주석). 수기 게시 진술은 고객 사건 쪽에만 있음(F035 CC:831-857). 보상(환불·교체)은 해결 사유 코드로만 존재(`REFUNDED_MANUALLY`·`REPLACED_MANUALLY`, `CCE:59-65`) | 신규(승인 후 게시·영수증) / 미배선 | 미승인 보상 방지는 코드로 강제되지 않음: 해결 사유에 환불을 적어도 승인 레코드를 요구하지 않음(`resolve_customer_case`의 `approvals` 인자는 API에서 빈 값, CC:904-945) |
| verify | `test_growth_api_pg.py::test_growth_drafts_are_durable_and_never_publish_or_send`(:95), `::test_growth_enforces_active_membership_store_and_tenant_scope`(:299), `test_review_webhook_pg.py`(10개 시험: 서명·중복·동의·오래된 이벤트), `test/unit/phase2/test_growth.py::test_review_ingest_deduplicates_and_draft_uses_brand_voice`(:48), 고객 사건 시험(F035) | 평가 공백 | 개인정보가 공개 답변에 들어가지 않는지, 미승인 보상, 고객 확인 전 종결을 확인하는 시험이 없음. 고객 확인은 `waiting_customer` 상태가 도달 불가여서(F035) 모델 자체가 없음 |
| 화면 | 리뷰 전용 화면 없음. `reviews` 표면은 PLAN_70에서 제거됨(`web/components/LiveFeatureSurface.tsx:35-39` 주석). 리뷰 BFF(`web/app/api/growth/…`)는 campaigns·customer-segments·location-briefs·social-posts뿐이고 reviews 라우트가 없음. 불만 사건은 `/store/inquiries`(`web/app/store/inquiries/page.tsx`)에서 `review_issue`로 접수 | 미배선 | 리뷰 목록·초안 화면이 없어 수집된 리뷰와 초안을 점주가 볼 수 없음(`grep review-replies|draft-reply`는 `web/lib/api/contracts.test.ts`만). 절차 개선 연결은 F009 몫(작업표 '절차 변경은009') |

평가 공백
- 불만 리뷰 → 사실 확인 → 승인 답변 → 고객 확인 → 종결의 한 사건 추적, 공개 답변에서 개인정보 제외, 보상 승인 전 종결 차단.
- 같은 리뷰 수정 재수집 시 이전 본문 보존 여부.

외부 조건
- 실제 게시(구글 답글 API 등)와 리뷰 플랫폼 웹훅 실연동은 외부 계정과 승인된 연결이 필요합니다. 현재는 서명 웹훅(시험용 secret)과 수기 게시 진술로 로컬에서 확인할 수 있는 범위만 있고, 보류 중인 외부 조건은 해제하지 않았습니다.

다음 B단계 후보
1. 리뷰 → 고객 사건 연결: 별점 낮은 리뷰나 점주가 선택한 리뷰에서 `review_issue` 고객 사건을 `source_ref=review:<id>`로 열고(F035 intake 재사용), 같은 리뷰는 중복 사건을 만들지 않게 합니다. 변경 파일: `GR`(또는 새 호출 경로), `CC`의 intake 재사용, 필요 시 `web/app/api/growth/reviews/route.ts` 신규 BFF. 시험: `test_growth_api_pg.py`+`test_customer_case_api_pg.py`에 연결 시나리오 추가. 확인할 상태: `customer_cases.source_refs`와 `manager_cases` 행. 겹침: F035 후보 1·3.
2. 답변 초안의 사실 연결: 리뷰 초안 대신 고객 사건 초안(판 번호·불변)을 쓰고, 리뷰 상용구 초안은 사실 근거가 없다는 경고를 붙입니다. 변경 파일: `phase2_growth.py`(domain `render_review_reply` 경고 추가), `GR`. 시험: `test/unit/phase2/test_growth.py`. 확인할 상태: `review_replies.draft`와 경고 필드.
3. 미승인 보상 차단: `REFUNDED_MANUALLY`·`REPLACED_MANUALLY` 해결에 사람 승인 증거를 필요로 하도록 `resolve` 계약에 승인 참조를 추가합니다. 변경 파일: `CC`(resolve), `CCE`. 시험: `test_customer_case_api_pg.py`. 승인 계약 006과 겹치므로 승인 참조 형식을 먼저 확인해야 합니다.

## P71-F038 · 단골·재방문·갱신 캠페인

사용자 결과: 점주가 현재 동의한 단골 고객만 대상으로 캠페인을 준비하고, 정확한 대상·문안·혜택을 승인한 범위 그대로 유지하며, 수신거부·회신·결과를 같은 캠페인에서 추적합니다.

| 칸 | 현재 경로(파일:줄, API, 화면, 시험) | 분류 | 근거·비고 |
|---|---|---|---|
| source | 고객 프로필 `PUT /v1/growth/customers`(GR:2344, 서비스 GR:912-962): 방문 수·수신거부·기간 발송 횟수를 호출자가 직접 입력. 동의는 `current_consent_records`에서 purpose=`marketing`, channel=`kakao_friendtalk`, status=`granted`만 인정(GR:964-981, 조회 GR:623-660). 세그먼트 `POST /v1/growth/customer-segments`(GR:2360, 서비스 GR:983-1044), 캠페인 초안 `POST /v1/growth/campaigns`(GR:2375, 서비스 GR:1046-1107) | 있음·연결됨(정적 확인) / 결함 2건 | 결함 1: 동의 조회가 목적 `marketing`과 채널 `kakao_friendtalk` 하나로 고정돼 있어 정보성 안내와 광고를 구분하는 목적 분리가 없음. 세그먼트의 `purpose` 필드는 자유 문자열(기본 `marketing`)이고 동의 조회에 쓰이지 않음(GR:200-205 대 GR:964-981). 결함 2: `opted_out`과 `sends_in_period`가 사람이 입력하는 값이라 실제 발송·수신거부 이벤트가 이 값을 갱신하지 않음. `UPDATE customer_profiles` 또는 수신거부 반영 코드가 없음(Grep) |
| compute | 대상 계산 `_campaign_audience_snapshot`(GR:1481-1600): 동의/수신거부/최소 방문/빈도 상한 순으로 제외, 이유별 개수, consent·opt-out·frequency watermark와 불변 해시. 기회 판단 `campaign_opportunity`(GR:1109-1478): 기준 시간대 14:00-17:00 고정, 수요 예측·재고·마진·동의 대상·민원률·수신거부율 | 있음·연결됨(정적 확인) | 대상이 0명이면 계획 생성을 막음(GR:1537). 야간(조용한 시간)은 `hour_is_quiet`로 거절(GR:323, 시험 `web/lib/campaign-plan.test.ts`의 '밤' 시험) |
| prepare | 불변 발송안 `POST /v1/growth/campaign-opportunities/{id}/plans`(GR:2411, 서비스 GR:1603-1742): 대상 스냅샷+문안+정확한 혜택(`CampaignOfferFactsDTO`)+예약 시각+`preview_hash`, 판 번호·멱등 키. 문안의 숫자는 얼린 혜택과 일치해야 함(GR:324-340). 마진 하한·재고 상한 위반 시 거절(GR:1688 부근) | 있음·연결됨(정적 확인) / 결함 1건 | 결함: `template_approved`는 캠페인 초안 생성 때 호출자가 보낸 불리언(`CampaignBody.templateApproved`, GR:207-217)이며 심사·승인 레코드와 연결되지 않음. 계획 `status`(`preview|adopted|held`)도 요청 본문이 정함(GR:312)이라 'adopted'가 승인 이벤트가 아님 |
| act | 발송 효과 없음. 모듈 머리 주석이 'Google/Meta/Kakao 어댑터, 발송 없음'을 명시(GR:1-5). 결과는 사람이 입력한 `POST /v1/growth/campaigns/{id}/manual-result-attestations`(GR:2428-2443, 서비스 GR:1744-1876)와 읽기 `…/observations`(GR:2445)뿐 | 신규(정확한 승인→outbox→발송·영수증) / 결함 2건 | 결함 1: 수기 결과의 `opt_outs`가 `customer_profiles.opted_out`에 반영되지 않아 다음 대상 계산이 그 수신거부를 모름(위 source 결함 2와 같은 뿌리). 결함 2: `sends`가 해당 계획의 대상 수(`eligible_subject_refs` 길이)를 넘는지 검사하지 않음(GR:1744-1876에 대조 코드 없음). 발송 직전 재검사·야간 재확인·회신 확인은 발송 경로가 없어 존재하지 않음 |
| verify | `test_campaign_opportunity_api_pg.py::test_campaign_preview_manual_result_loop_rechecks_consent`(:202, 동의 철회 뒤 계획 대상에서 빠짐, 수기 결과, 관찰 목록, `incremental_sales` 미노출), `::test_c7_segment_and_campaign_created_via_api_still_reach_a_real_opportunity_plan`(:331), `::test_a_high_opt_out_rate_blocks_the_campaign_before_exclusions_matter`(:477), `::test_opted_out_subject_is_excluded_when_the_rate_stays_under_the_cap`(:498), `::test_exclusion_reasons_are_exclusive_and_consent_outranks_the_rest`(:511), `::test_subject_below_minimum_visits_is_excluded`(:538), `::test_subject_at_the_frequency_cap_is_excluded`(:552). 웹: `web/lib/campaign-plan.test.ts`, `web/components/CampaignPlanForm.test.tsx`. 보조 센서: `test/harness/test_campaign_inputs_have_suppliers.py` | 있음·연결됨(시험 파일 존재, 이번 단계에서 실행하지 않음) / 평가 공백 | 평가 공백: 목적 변경(정보→광고), 옛 audience로 만든 계획 재사용, 계획 이후 철회된 동의를 발송 시점에 막는지는 발송 경로가 없어 시험 대상이 없음 |
| 화면 | `/store/campaigns`(`web/app/store/campaigns/page.tsx`)의 `CampaignPlanSection`→`CampaignPlanForm`: 세그먼트→캠페인 초안→발송안 3단계 제출. BFF `web/app/api/growth/{customer-segments,campaigns}/route.ts`, `campaign-opportunities/[opportunityId]/plans/route.ts` | 있음·연결됨(정적 확인) / 미배선 | 미배선: 고객 프로필 등록(`PUT /v1/growth/customers`), 수기 결과 입력, 관찰 조회에는 BFF 라우트와 화면이 없음(Grep `growth/customers`·`manual-result-attestations`·`observations` 웹 0건). 그래서 제품 화면에서는 고객 대상을 만들 수 없고 결과를 추적할 수 없음 |

평가 공백
- 정보성/광고 목적 분리, 목적 변경 시 옛 대상 승인의 무효화, 수신거부 반영 후 다음 계획 대상 변화를 실제 상태로 확인하는 시험.
- 수기 결과의 `sends`·`opt_outs`가 계획 대상 규모와 일치하는지 확인하는 시험.

외부 조건
- 실제 발송(카카오 친구톡 등)은 채널 계정, 템플릿 심사, 정확한 승인과 outbox가 필요합니다. 로컬에서는 시험 adapter 대역으로 계획→승인→발송 요청 기록까지만 확인할 수 있고, 보류 중인 외부 조건은 해제하지 않았습니다.
- 동의·수신거부 원천(`consent_records`)과 대상 계산은 로컬 PG만으로 확인할 수 있습니다.

다음 B단계 후보
1. 수기 결과의 수신거부·발송 횟수를 프로필에 반영하고 검증: `attest_manual_campaign_result`에서 `sends ≤ 계획 대상 수`를 검사하고, 수신거부는 개별 고객 참조를 받는 별도 입력으로 `customer_profiles.opted_out`을 갱신(또는 동의 철회 기록과 연결)합니다. 변경 파일: `GR`(GR:1744-1876), 필요 시 새 마이그레이션. 시험: `test_campaign_opportunity_api_pg.py`에 '수신거부 반영 후 다음 계획 대상에서 제외' 추가. 확인할 상태: `customer_profiles.opted_out`, 다음 계획의 `excluded_counts_by_reason`. 겹침: 없음(F040이 같은 계획 경로를 읽기 때문에 필드 이름만 유지).
2. 목적 구분 계약: 세그먼트·캠페인에 `purpose`(정보성/광고) 열거형을 두고 동의 조회를 목적별로 분기합니다. 변경 파일: `GR`(CustomerSegmentBody GR:197-205, `_active_customer_rows` GR:623-660), 새 마이그레이션. 시험: 같은 통합 시험 파일. 확인할 상태: 목적별 `excluded_counts_by_reason`. 동의 기록 스키마(`consent_records`)의 목적 값이 정본이므로 해당 계약을 먼저 확인해야 합니다.
3. 고객 프로필 입력과 결과 입력의 BFF·화면 연결: `PUT /v1/growth/customers`, `manual-result-attestations`, `observations`용 BFF 라우트와 `CampaignPlanSection` 확장. 변경 파일: `web/app/api/growth/…` 신규 라우트, `web/lib/manager-bff.ts`의 검증기, 컴포넌트. 시험: `web/lib/campaign-plan.test.ts`, 신규 라우트 시험. 확인할 상태: 브라우저 시험은 이 단계에서 실행하지 않고 B단계에서 수행. 새 BFF 라우트는 등록부 네 곳을 지나야 합니다.

## P71-F039 · SNS 콘텐츠·브랜드 톤·예약 게시

사용자 결과: 점주가 브랜드 톤에 맞는 콘텐츠 초안을 편집·승인하고, 승인한 그 버전만 예약·게시하며, 내부 예약과 실제 게시 결과를 구분해 봅니다.

| 칸 | 현재 경로(파일:줄, API, 화면, 시험) | 분류 | 근거·비고 |
|---|---|---|---|
| source | 브랜드 톤은 요청 본문의 `tone`·`signature` 문자열(`BrandVoiceBody`, GR:131-135, `SocialDraftBody` GR:163-168)로 매번 받음. 브랜드 사실(메뉴·가격·운영 시간)이나 저장된 브랜드 프로필 표는 없음(Grep `brand_voice` 마이그레이션 일치는 고객 사건 초안 열 `brand_voice_version` 하나뿐, `0055_customer_cases.sql:84`). 계정은 `account_id` 문자열 | 신규(브랜드 근거 원천) | 인스타 계정 연결·권한 원천은 F049(연결 설정)에 속하며 이 코드에서는 계정 연결을 확인하지 않음 |
| compute | `render_sns_draft`(`src/domain/entities/phase2_growth.py:188-203`): 캡션 = `"{tone} {subject} 소식을 전합니다. {signature}"`, 해시태그 정규화. 응용 진입점 `draft_sns_content`(`src/application/use_cases/phase2_growth.py:154-163`) | 결함 | 결함: 톤 지시문('따뜻하고 간결하게' 같은 설명)이 캡션 본문에 그대로 들어감. 단위 시험이 이를 정상으로 단언함(`test/unit/phase2/test_growth.py::test_sns_draft_and_instagram_schedule_guards`의 `draft.caption.startswith("따뜻하고 간결하게")`, :69, 리뷰 답변도 `…:55`에서 같은 방식). 구현 위치는 `phase2_growth.py:200`. 톤은 문체 지침이지 게시될 문구가 아님. 브랜드 이탈 검사나 사실 근거 대조는 없음 |
| prepare | 초안 저장 `POST /v1/growth/social-posts/drafts`(GR:2301-2316, 서비스 GR:790-838): `social_posts`에 status=`draft`, 멱등 키, `content_metadata`(해시태그·권장 시각). 예약 `POST /v1/growth/social-posts/{id}/schedule`(GR:2318, 서비스 GR:840-894) | 있음·연결됨(정적 확인) / 결함 3건 | 결함 1: 편집 경로 없음. 초안 본문을 고치는 API가 없어 '편집본→버전 승인'이 성립하지 않음. 결함 2: 예약이 같은 행을 `UPDATE`해 상태·예약 시각·계정/동의 참조를 덮어씀(GR:884-891). 버전·`payload_hash`·승인 대상 고정이 없음(`social_posts`는 `UPDATE`·`DELETE`가 허용된 일반 표, `0015_phase2_platform.sql:209-222,480`). 결함 3: 예약의 `consent_ref`와 `account_id`는 비어 있지 않은 문자열이면 통과하며 동의 기록·연결 계정과 대조하지 않음(`schedule_instagram`, `phase2_growth.py:166-185`) |
| act | 외부 게시 효과 없음: `published_at`을 쓰는 코드가 없고 `…/publish` 라우트는 404(`test_growth_api_pg.py:284-288`). 응답은 `external_effect: False`·`execution_performed: False`(GR:2062-2076). 예약은 내부 상태 `scheduled`일 뿐 | 신규(승인→게시→receipt→취소/대사) | 작업표의 '내부 예약을 게시 성공으로 표시하지 않음'은 현재 코드가 게시 자체를 하지 않아 충족되지만, 이는 기능 부재로 인한 충족입니다. 게시 결과 불명 대사 경로는 없음 |
| verify | `test_growth_api_pg.py::test_growth_drafts_are_durable_and_never_publish_or_send`(:95, 초안→예약→목록→게시 404), `::test_growth_enforces_active_membership_store_and_tenant_scope`(:299). 단위 `test/unit/phase2/test_growth.py::test_sns_draft_and_instagram_schedule_guards`(:61). 웹 `web/lib/live-feature-growth.test.ts`의 social 구획(:31-60, 외부 효과 주장 거부) | 평가 공백 | 예약 후 본문 변경, 승인과 다른 버전 게시, 취소, 같은 초안 재예약 시나리오를 실제 상태로 확인하는 시험 없음 |
| 화면 | 읽기 전용 표면 `social`(`web/components/LiveFeatureSurface.tsx:30`, 남은 `[surface]` 8개 중 하나), BFF는 GET만(`web/app/api/growth/social-posts/route.ts:4`) | 미배선 | 초안 생성·편집·승인·예약 화면과 BFF POST가 없어 제품 화면에서는 SNS 초안을 만들 수 없음 |

평가 공백
- 승인한 버전과 게시될 버전이 같은지, 예약 이후 편집·취소가 가능한지, 결과 불명(게시 요청 후 응답 없음) 처리.

외부 조건
- 실제 인스타그램 게시는 Meta 계정 연결과 승인된 외부 효과 경로(F049·F070)가 필요합니다. 로컬에서는 시험 adapter로 승인→게시 요청 기록→receipt 대사 구조까지만 확인할 수 있고, 보류 중인 외부 조건은 해제하지 않았습니다.
- 초안 편집·버전·승인 대상 고정은 로컬 PG만으로 확인할 수 있습니다.

다음 B단계 후보
1. 초안 버전화(외부 조건 없음): 새 마이그레이션으로 `social_post_versions`(append-only, `payload_hash`, 본문·해시태그·근거 참조)를 만들고, 편집 API `POST /v1/growth/social-posts/{id}/versions`와 예약이 특정 버전 해시를 고정하도록 `schedule`을 바꿉니다. 변경 파일: `GR`(GR:790-894, 라우트 GR:2301-2343), 새 마이그레이션. 시험: `test_growth_api_pg.py`에 편집→버전→예약 해시 고정, 옛 버전 예약 거절 추가. 확인할 상태: `social_post_versions` 행과 `social_posts` 상태. 겹침: F038의 `GR` 변경과 같은 파일이므로 충돌에 주의.
2. 톤 지시문의 본문 누출 제거: 톤을 캡션 앞에 붙이지 않고 `brand_voice_version` 메타로 기록하며, 캡션은 사용자가 편집한 본문을 받도록 계약을 바꿉니다. 변경 파일: `src/domain/entities/phase2_growth.py`(render_sns_draft, render_review_reply), `test/unit/phase2/test_growth.py`, `test_growth_api_pg.py:95` 시험 단언 수정. F037 후보 2와 겹칩니다(같은 render 함수 파일).
3. 예약의 동의·계정 대조: `schedule`에서 `consent_ref`가 현재 유효한 동의 기록인지(`current_consent_records`), 계정이 연결된 계정인지 확인하고 아니면 422로 거절합니다. 변경 파일: `GR`(schedule_social_draft). 시험: 같은 통합 시험 파일. 연결 계정 원천은 F049 결정이 필요하므로 동의 대조부터 시작합니다.

## P71-F040 · 한산 시간 광고·캠페인·지역 유입

사용자 결과: 점주가 한산한 시간대에 캠페인을 할지 말지를 수요·재고·마진·동의·예산·현장 여건으로 판단받고, '하지 않음'을 포함한 대안의 비용과 현장 부담을 비교하며, 시행 뒤 실제 성과를 인과 과장 없이 관찰합니다.

`CO`는 `src/domain/services/campaign_opportunity.py`입니다.

| 칸 | 현재 경로(파일:줄, API, 화면, 시험) | 분류 | 근거·비고 |
|---|---|---|---|
| source | 기회 조회 `GET /v1/growth/campaign-opportunities?storeId&date`(GR:2393-2409, 서비스 GR:1109-1478)가 다섯 원천을 읽음: 마진(`PostgresFinanceService.margins`, GR:1123-1128), 수요 예측(`list_demand_forecasts`, GR:1132), 재고(`inventory_status`, GR:1133), 동의 대상·수신거부율(`customer_profiles`, GR:1212), 최근 30일 `review_issue` 고객 사건 수(GR:1213-1221) | 있음·연결됨(정적 확인) / 결함 2건 / 신규 2건 | 결함 1: 재고 총량 `inventory_total_units`가 품목 단위(kg, ea 등)를 구분하지 않고 `quantity`를 합산함(GR:1173-1177). 이 값이 제안 상한 검사(GR:1690)에 쓰임. 결함 2: 후보 시간대는 상수 `14:00-17:00 Asia/Seoul`(`src/domain/services/campaign_send_window.py:34`)이고 수요 예측의 시간대(slot)에서 한산 구간을 찾지 않음(`calculate_demand_forecast`가 slot 값을 읽지 않음, F033). 신규: 근무 인력·현장 여건 원천과 지역 유입(상권·유동) 원천이 입력에 없음 |
| compute | `compose_campaign_opportunity`(`CO:84-164`): 필수 입력 11개 중 하나라도 없으면 `insufficient_data`, 예측 stale/품질 0.6 미만이면 `insufficient_data`, 차단 사유(재고·마진 하한 0.2·무동의·야간·예산·민원률 5%·수신거부율 5%)가 있으면 `do_not_campaign`, 수요 여유(`capacity - expected`)가 10 미만이면 `observe_only`, 그 외 `recommend_campaign`. 인과 주장은 `Literal[False]` | 있음·연결됨(정적 확인) / 결함 3건 | 결함 1: `capacity_units`가 예측의 `peak_units`(표본 최댓값)로 대체됨(`capacity_basis: forecast_peak_units_proxy`, GR:1329). 실제 수용력(좌석·조리·근무)이 아님. 결함 2: `budget_available`이 상수 `True`(`_F10_PREVIEW_BUDGET_AVAILABLE`, GR:100, 사용 GR:1300)로 공급자가 없고 `test_campaign_inputs_have_suppliers.py:_NO_SUPPLIER`에 등재돼 있음. 결함 3: '하지 않음' 대안과 '함' 대안의 비용·수익 비교는 없고 결과 코드 4개만 있음(`observe_only`·`do_not_campaign`이 '안 함'의 표현). 마진은 직접원가 기준이고 영업이익이 아님(`CAMPAIGN_LIMITATIONS`, GR:251-256) |
| prepare | 기회 저장 `campaign_opportunities`(`migrations/0061_f10_campaign_opportunities.sql:9`, 투영 해시로 중복 방지, GR:1370-1400 부근), 발송안 불변 판 `campaign_plan_versions`(0061:41, `preview_hash`·대상 스냅샷·예산 상한·마진 하한). 케이스 투영 F10 `campaign_opportunity`(GR:1425-1470) | 있음·연결됨(정적 확인) / 결함 1건 | 결함: 조회(`GET`)가 `campaign_opportunities`에 행을 쓰고 관리자 케이스를 만들어 읽기 전용 역할(auditor 포함, `_READ_ROLES`, GR:1118)도 쓰기를 유발함(GR:1370 이후). 읽기 요청이 쓰기가 되는 구조로 감사 역할 요청이 `created_by`로 남음 |
| act | 발송 효과 없음(F038 참조). 중단은 새 판을 `status='held'`로 만드는 것이 유일하며(GR:312, `CampaignPlanBody.status`) 중단 사유·시각·대상 승인 취소 기록은 없음. 관찰은 `manual-result-attestations`(F038)의 `measurement_design`(`manual_observation|comparable_baseline|holdout`)을 라벨로만 받음 | 신규(정확한 승인→발송→중단/관찰) / 결함 1건 | 결함: `comparable_baseline`·`holdout`이라고 적어도 기준 매출·대조군 값이 없어 서버가 인과 비교를 계산하지 않음. `causal_claim_allowed=False`는 지켜지나 '수익성과 실제 성과를 함께 측정'의 수익 쪽(비용·마진 반영) 계산이 없음(관찰은 `observed_sales_krw`만, GR:1744-1876) |
| verify | 단위 `test/unit/growth/test_campaign_opportunity.py`(4개: 게이트 통과 시만 추천 :27, 결측/stale :36, 안 함 추천 :46, 수요 여유 없음 :56). PG `test_campaign_opportunity_api_pg.py`(F038과 동일 목록: 동의 철회·수신거부율·빈도·최소 방문 등). 센서 `test/harness/test_campaign_inputs_have_suppliers.py`(입력 공급자 등재), `test_campaign_vocabulary_parity.py` | 평가 공백 | 적자 캠페인(마진 하한 미달)은 게이트 사유로 막히지만 수익성(비용 대비 기대 수익) 시나리오와 용량 초과(좌석/근무) 시나리오는 입력이 없어 시험도 없음. 무동의 시나리오는 단위·PG 시험이 있음. 인과 과장은 값이 `False`로 고정이라 위반 시험은 없고(고정값이라 위반 불가) 화면 문구 시험만 있음 |
| 화면 | `/store/campaigns`(`web/app/store/campaigns/page.tsx`, `CampaignPlanSection`)가 기회와 발송안 폼을 보여줌. `parseCampaignView`(`web/lib/feature-views.ts`)가 네 가지 결과를 각각 번역(`CAMPAIGN_OUTCOMES`) | 있음·연결됨(정적 확인) | 비용·현장 여건 비교 화면은 없음. 지역 유입 화면은 없음(F042 `location` 표면은 별개) |

평가 공백
- 용량 초과(수요 여유가 현장 능력을 넘음)와 적자 캠페인(비용이 마진을 초과)을 실제 상태로 확인하는 시험이 없고, 입력 자체가 없어서 만들 수 없는 상태입니다.
- 관찰 결과를 인과로 과장하지 않는지는 응답 필드가 고정값이어서 구조적으로 충족되며, 수익 반영 측정은 없음.

외부 조건
- 한산 시간 자료(POS 시간대별 판매)와 근무 인력 자료는 각각 F033(예측 입력)과 근무표 기능(F018)에 의존합니다. 실제 광고 집행(지역 광고·카카오 등)은 채널 계정·예산 결제 연동이 필요해 이 기능에서는 보류이며, 해제하지 않았습니다.
- 로컬에서 대역 없이 확인할 수 있는 범위: 게이트 판단, 대상·마진·재고 계산, 계획 판, 수기 결과 기록.

다음 B단계 후보
1. 재고 합산 결함 수정(외부 조건 없음): 단위가 다른 품목을 합산하지 않도록 `inventory_total_units`를 단위별 집계로 바꾸거나, 판단에 필요한 의미(해당 메뉴 재고 가능 여부)로 대체합니다. 변경 파일: `GR`(GR:1165-1200 및 GR:1690 검사). 시험: `test_campaign_opportunity_api_pg.py`에 'kg와 ea 혼합 스냅샷' 시나리오 추가. 확인할 상태: 기회 응답의 `facts.inventory_total_units`·계획 거절 여부. 겹침: F032(단위 규칙)와 같은 의미 규칙.
2. 조회의 쓰기 분리: `GET /campaign-opportunities`가 쓰기 역할일 때만 저장·케이스 투영을 하고 읽기 역할은 계산만 반환하도록 나누거나 `POST`로 분리합니다. 변경 파일: `GR`(GR:1109-1478, 라우트 GR:2393-2409), `web/app/store/campaigns` 호출부. 시험: 기존 PG 시험에 auditor 호출이 행을 만들지 않는 단언 추가. 확인할 상태: `campaign_opportunities` 행 수. API 계약 변경이므로 `web/lib/api/generated.ts`와 라우트 등록부 점검이 필요합니다.
3. 용량·수익 입력 공급자 등록: `capacity_units`를 예측 최댓값 대신 근무표 기반 값(F018 산출)으로 바꾸기 전에, 현재 대체 값임을 응답 필드(`capacity_basis`)로 이미 노출하는 점을 유지하면서 '예상 비용 대비 마진' 입력을 `compose_campaign_opportunity`에 추가합니다. 변경 파일: `CO`, `GR`, `test/unit/growth/test_campaign_opportunity.py`. 근무 원천(F018)이 선행 조건이므로 이 후보는 B단계에서 비용·마진 입력만 먼저 하고 근무 용량은 보류합니다.

## P71-F041 · 성장 목표·선택지·실행계획 재검토

사용자 결과: 점주가 성장 목표를 말하면 근거·선택지·비용·제약·관찰 기준을 갖춘 실행 계획이 만들어지고, 관련 원천이 바뀔 때 그 계획만 다시 검토됩니다. 근거 없는 성장 약속이나 무관한 업무는 만들어지지 않습니다.

`AMI`는 `src/infrastructure/persistence/autonomous_manager_intents.py`, `MAG`는 `src/infrastructure/persistence/manager_accepted_goal_projection.py`, `WL`은 `src/domain/services/manager_workload_catalog.py`입니다. 이 영역은 PLAN70 Phase 6의 미커밋 작업과 겹칩니다(W에서 `git status` 기준 `AMI`, `src/infrastructure/api/manager.py`, `src/infrastructure/api/main.py`, `src/domain/services/manager_reassessment.py`가 수정 상태).

| 칸 | 현재 경로(파일:줄, API, 화면, 시험) | 분류 | 근거·비고 |
|---|---|---|---|
| source | 일반 목표 접수는 있음: 대화 메시지 → 의도 초안(`ManagerIntentDraft`, `src/domain/entities/manager_intent.py:122`) → 확인(`AMI` `confirm` :644) → 승인된 의도 스냅샷과 `manager-goal:` 연결. 의도 페이로드는 `feature_id`·`capability_ref`·`objective_ref`(비공개 대화 참조)·`target_refs`(store·menu·staff·case만)·`basis`·`work_summary`·`completion_contract`·`observation_scope_ref`(`manager_intent.py:39-120`). 성장 전용 원천은 없음 | 있음·연결됨(일반 목표, 정적 확인) / 신규(성장 원천) | `feature_id`는 능력이 소유한 기능이어야 하며(`manager_intent.py:62`) 관리자 관찰 경로(`WL:MANAGER_WORKLOAD_ROUTES`)는 F03·F05·F06 세 기능뿐임. 성장 기능(F07 재고·F08 문의·F10 캠페인)과 입지·프랜차이즈는 관찰 경로가 없음 |
| compute | 선택지·비용·제약·관찰 기준·가설을 계산하거나 저장하는 코드 없음. 목표의 의미는 `work_summary` 한 문자열과 `completion_contract`(필요 사실·내부 쓰기·외부 영수증·사람 확인)뿐 | 신규 | `ManagerIntentPayload`에 가설·선택지·비용·관찰 기준 필드가 없고 `target_refs` 종류도 4가지로 닫혀 있음(`manager_intent.py:98-101`). 원문 `SMB-02`를 담을 계약이 없음 |
| prepare | 승인 목표의 사람용 투영 `MAG.read`(:23-78): 사건의 `goal_ref`가 `accepted-intent:`/`manager-goal:`이고 원본 영수증·링크·현재 사건 version·승인자·만료와 일치할 때만 검토된 `work_summary`를 돌려줌. 실행 계획 준비 `ManagerPlanPreparation`(`src/domain/entities/manager_plan_preparation.py`)은 계획 가능한 페이로드에 한정(`is_plannable_payload`) | 있음·연결됨(정적 확인, 일반 목표) / 결함 없음(이번 읽기 범위) | 사용처는 `src/infrastructure/api/manager.py:851`에서 조립됨. 시험 `test/integration/test_manager_reviewed_goal_pg.py`(:33 정상, :54 비공개 만료 후 유지, :81 다른 소유자 차단, :95 멤버십 변경 차단, :118 운영 만료). 성장 계획 구조(선택지 비교·비용·제약)를 담는 준비본은 없음 |
| act | 관찰과 재검토: 원천 변화 시 재판단을 예약(`should_reassess`, `src/domain/services/manager_reassessment.py`; 사건이 `monitoring`이고 원천이 `read_changed`일 때만, 같은 행동 반복·상한 6회(`DEFAULT_MAX_REASSESSMENTS`)면 사람에게 넘김). 재판단 run 순서 `src/application/use_cases/reassess_manager_case.py:1-40`. 관찰 범위는 `manager-observation:{store}:{feature}`로 고정(`manager_intent.py:77`) | 있음·연결됨(일반 업무, 정적 확인) / 신규(성장 계획 재검토) | '관련 계획만 재검토'는 관찰 범위가 매장+기능 단위여서 그 단위로는 성립하지만, 성장 기능은 관찰 경로 자체가 없어 F10 등에 대해 재검토가 예약될 수 없음. 시험 `test/integration/test_manager_reassessment_tick_e2e_pg.py`(:213 새 사실→다음 행동 변경, :320 상한→사람 인계), `test_manager_reassessment_requests_pg.py` |
| verify | 위 시험은 일반 업무 기준. 성장 목표를 근거 없이 약속하지 않는지, 무관한 업무 생성을 억제하는지(`manager_propose_intents` 도구, `src/infrastructure/agents/tools/manager_propose_intents.py`)를 성장 시나리오로 확인하는 시험 없음 | 평가 공백 | 일반 의도 검토(`AMI` `propose`/`confirm`)는 있으나 성장 시나리오 입력(근거 부족, 선택지 비교, 관찰 기준 누락)을 넣은 시험이 없음 |
| 화면 | 관리자 사건 상세(`web/components/ManagerCaseDetailSurface.tsx`)와 대화 표면(`ManagerConversationSurface`)이 일반 목표를 보여줌. 성장 목표 전용 화면은 없음 | 신규 | `web/app/manager`는 존재하나 성장 계획 구성(선택지·비용·제약·관찰 기준) 화면은 없음 |

평가 공백
- 성장 목표 시나리오(근거 있는 계획, 근거 없는 약속 거절, 원천 변화 후 해당 계획만 재검토)를 실제 PG 상태로 확인하는 시험이 없습니다.

외부 조건
- 외부 공급자 계정은 필요하지 않습니다. 모델 판단을 쓰는 단계(선택지 설명)는 모델 호출이 필요하나, 구조화 계약과 검증은 결정적 코드로 로컬에서 확인할 수 있습니다. 모델 예산·정책은 PLAN70 승인된 경로를 따릅니다.

다음 B단계 후보
1. 성장 관찰 경로 추가(작은 첫걸음): `MANAGER_WORKLOAD_ROUTES`에 F10(캠페인 기회)을 읽기 전용 관찰 경로로 등록하고 `manager_reads.py`에 읽기 도구를 추가해, F10 목표가 `monitoring`에서 원천 변화로 재판단되게 합니다. 변경 파일: `WL`, `src/infrastructure/agents/tools/manager_reads.py`(W에서 이미 수정 상태), 관련 도구 정책 `src/infrastructure/agents/middleware/manager_tool_policy.py`(수정 상태). 시험: 새 시험 `test/integration/test_manager_growth_observation_pg.py`와 기존 `test_manager_reassessment_tick_e2e_pg.py` 패턴. 확인할 상태: `manager_cases.lifecycle`, 재판단 예약 행. 겹침: PLAN70 Phase 6·7·8 및 `manager_reads.py`·`manager_tool_policy.py` 미커밋 변경과 겹치므로 Phase 6 정리 뒤에 착수해야 합니다.
2. 성장 계획 페이로드 계약(신규, 하위 계약 '목표·가설·관측기준·002 결속'): 선택지·비용·제약·관찰 기준을 갖는 불변 성장 계획 구조를 `src/domain/entities/`에 두고, 근거가 없으면 `insufficient_data`로 거절하는 검증을 둡니다. 변경 파일: 새 도메인 파일, `manager_intent.py` 또는 별도 계획 계약. 시험: 새 `test/unit/domain/test_growth_plan_contract.py`. F002(목표 계획·진척) 계약과 결속해야 하므로 F002 A단계 결과 확인 뒤 착수.
3. 성장 목표 수락 시험 추가(코드 변경 없이 평가 공백을 메움): `test_manager_reviewed_goal_pg.py` 패턴으로 F10 기능 목표를 수락·투영하는 시험을 추가해 현재 일반 경로가 성장 기능에서 어디까지 동작하는지 먼저 확인합니다. 변경 파일: 시험 파일만. 확인할 상태: `agent_accepted_intent_snapshots` 행과 `MAG.read` 결과.

## P71-F042 · 상권·입지 분석·매출 시뮬레이션

사용자 결과: 점주가 후보 입지의 공식 자료와 가정을 넣어 가정별 매출 시나리오를 보되, 출처·시점·불확실성이 함께 나오고 추정과 실제 관측이 구분되며 성공이 보장된다는 인상을 받지 않습니다.

| 칸 | 현재 경로(파일:줄, API, 화면, 시험) | 분류 | 근거·비고 |
|---|---|---|---|
| source | 입지 자료는 호출자가 직접 넣음: `POST /v1/growth/location-briefs`(GR:2457-2479, 서비스 GR:1902-1928, 본문 `LocationFactBody` GR:490-499: address, competitor_count, footfall_per_day, households, avg_rent_krw, source 문자열). 저장 `locations`(`source_ref='supplied_facts'`). 공식 원천 조회 도구 이름만 존재: `_RESEARCH_TOOLS = {region_api_fetch, molit_fetch, okf_view}`(`src/domain/entities/phase2_growth.py:543`)와 `ResearchSubagentContract`(:547, 읽기 전용 R1 이하) | 미배선 / 신규 | 미배선: 계약은 있으나 `region_api_fetch`·`molit_fetch` 구현과 호출처가 없고 사용처는 단위 시험뿐(Grep: `src`에서 계약 이름 일치는 도메인 파일 하나, `test/unit/phase2/test_growth.py:150,179,181`). 삭제 이력: `research_location`은 PLAN_70 Phase 2에서 지워짐(`src/application/use_cases/phase2_growth.py` 머리 주석). 자료 시점(기준일)·URL·인용 필드가 입력에 없음 |
| compute | `make_location_brief`(`phase2_growth.py:486-501`): 같은 주소의 여러 fact를 `competitor_count`·`footfall_per_day`·`households`는 합산, 임대료는 올림 평균, 출처 수는 고유 개수. `make_location_scenario`(:514-541): 월매출 = 일 유동 × 전환율 × 객단가 × 영업일, '영업이익' = 매출×(1−변동비율) − 임대료 | 결함 3건 | 결함 1: 출처가 다른 두 fact를 합산함. 시험이 `semas`(유동 400)+`molit`(200)=600을 정상으로 단언하나(`test_growth.py:149-167`, `test_growth_api_pg.py:233-250 부근`) 같은 상권을 두 기관이 각각 측정했다면 이중 계산임(추정, 출처 간 중복 여부를 판정하는 코드는 없음). 결함 2: `operating_margin_krw`가 인건비·기타 고정비 없이 변동비와 임대료만 반영하는데 이름이 영업이익임(`phase2_growth.py` 시나리오 필드, GR:2206-2213 응답). 결함 3: 가정 1세트만 계산하고 민감도(가정 범위)·불확실성 구간이 없음. 한계 문구는 상수 한 줄(`유동인구·전환율은 추정치이며 현장 검증이 필요합니다.`) |
| prepare | 시나리오 저장 `POST /v1/growth/location-briefs/{id}/scenarios`(GR:2491-2506, 서비스 GR:1946-2009): 브리프 payload를 읽어 가정 4개(`conversion_rate`·`average_ticket_krw`·`open_days`·`variable_cost_rate`)로 계산하고 `assumptions` 문자열 배열을 같이 저장. 조회 `GET /v1/growth/location-scenarios`(GR:2508) | 있음·연결됨(정적 확인) | 시나리오가 브리프의 자료 시점이나 출처 목록을 함께 싣지 않고 주소와 가정만 저장(`_location_scenario_payload`, GR:2206-2213). '추정'과 '실제 관측'을 구분하는 필드가 없음. 모든 값이 추정인 것은 사실이나 화면에서 구별하는 구조는 없음 |
| act | 외부 효과 없음(`external_effect: False`, `execution_performed: False`, GR:2195-2226). 사람 결정(출점 여부)을 기록하는 곳 없음 | 해당 없음(읽기·계산) | 사람 결정 기록은 F043(출점 로드맵)과 연결됨 |
| verify | 단위 `test/unit/phase2/test_growth.py::test_location_scenario_exposes_assumptions_and_research_contract_is_read_only`(:149), `::test_location_scenario_rejects_cross_tenant_brief`(:212), `::test_domain_rejects_invalid_boundary_values`(:207). PG `test_growth_api_pg.py::test_growth_drafts_are_durable_and_never_publish_or_send`(:95)의 입지 구간(:233-278) | 평가 공백 | 오래된 원천, 출처 없는 수치, 성공 보장 문구를 검사하는 시험 없음. 출처가 `supplied:…` 문자열이어서 오래됨/출처 없음을 판정할 근거 필드가 없음 |
| 화면 | 읽기 전용 표면 `location`(`web/components/LiveFeatureSurface.tsx:31`, 남은 `[surface]` 8개 중 하나), BFF `web/app/api/growth/location-briefs/route.ts`는 GET만. 시험 `web/lib/live-feature-growth.test.ts`의 location 구획(:61-80) | 미배선 | 입지 자료 입력·시나리오 생성 화면과 POST BFF가 없음. 시나리오 조회 BFF도 없음(`location-scenarios` 웹 0건, Grep) |

평가 공백
- 자료 시점(stale)·출처 부재·인용 누락·단일 가정 과신을 실제 상태로 확인하는 시험.
- 여러 출처 합산이 이중 계산으로 이어지는 경우.

외부 조건
- 공식 원천(소상공인 상권정보, 국토교통부 실거래가 등) 조회는 외부 API 키·약관·호출 예산이 필요하며, 보류 중인 외부 조건은 해제하지 않았습니다. 로컬에서는 사람이 입력한 자료(기준일·출처 URL·인용 포함)에 대한 계산·표시·평가를 대역 없이 확인할 수 있습니다.

다음 B단계 후보
1. 자료 계약에 기준일·출처 참조 추가(외부 조건 없음): `LocationFactBody`와 `LocationFact`에 `observed_on`(날짜)과 `source_ref`(불투명 참조)를 필수로 두고, 시나리오 payload에 가장 오래된 기준일·출처 목록·`estimate_basis`('추정')를 싣고, 기준일이 기준(예: 12개월)을 넘으면 `stale` 표시와 시나리오 거절 또는 경고를 합니다. 변경 파일: `GR`(GR:490-512, 1902-2009), `src/domain/entities/phase2_growth.py`(LocationFact·LocationBrief), 새 마이그레이션 없이 `payload` jsonb 확장. 시험: `test/unit/phase2/test_growth.py` 확장과 `test_growth_api_pg.py` 입지 구간. 확인할 상태: `locations.payload`, `location_scenarios.payload`.
2. 합산 규칙 수정: 같은 지표를 출처별로 보관하고 합산 대신 출처별 값을 나열하거나 지정한 대표 출처를 사용하도록 `make_location_brief`를 바꿉니다. 변경 파일: `phase2_growth.py`와 위 두 시험의 합산 단언(`test_growth.py:149-167`, `test_growth_api_pg.py`). 계약 변경이므로 F043 로드맵 입력(`location_brief.metrics`)과의 호환을 확인해야 합니다.
3. 가정 범위(민감도) 계산: 전환율·객단가를 낮음/기준/높음 3세트로 계산해 `scenarios[]`로 저장하고 영업이익 이름을 '임대료·변동비 반영 공헌이익'으로 정정합니다. 변경 파일: `phase2_growth.py`(make_location_scenario), `GR`(스키마 DTO). 시험: `test_growth.py`. 화면 연결은 BFF POST 신설 이후.

## P71-F043 · 프랜차이즈 전환·출점 로드맵

사용자 결과: 점주(대표·본사 관리자)가 프랜차이즈 전환과 출점의 단계, 단계별 선행 조건, 입지 체크 결과를 한 로드맵에서 보되, 계획이 만들어진 것과 실제 가맹 준비가 끝난 것을 구분합니다.

| 칸 | 현재 경로(파일:줄, API, 화면, 시험) | 분류 | 근거·비고 |
|---|---|---|---|
| source | 입력은 호출자가 한 요청에 모두 넣음: `POST /v1/ops/franchise-roadmaps`(IO:2649-2667, 본문 `FranchiseRoadmapBody` IO:284-291: `sourceBriefRef` 문자열, `metrics` 숫자 사전, `stages`, `checklistRules`). 서비스 IO:1518-1570. 입지 자료는 F042 `locations`이지만 이 경로는 읽지 않음 | 미배선 / 신규 | 미배선: `sourceBriefRef`가 실제 `locations.id`인지 확인하지 않고, `metrics`는 입지 브리프에서 가져오지 않고 요청이 직접 주는 값임(IO:1536-1540에서 `location_brief` 사전을 요청 값으로 조립). 신규: 준비 문서(정보공개서 등)·가맹 계약·본사 승인 같은 단계별 선행 조건의 실제 원천은 없음 |
| compute | `build_franchise_roadmap`(P2O:127-162): 체크리스트 규칙별로 관측값이 유한 수이고 `minimum` 이상이면 통과, 지표가 없으면 `observed=None, passed=False`. 단계(`RoadmapStage`: 이름, 전환 조건 문자열 1개 이상)는 호출자가 정함 | 있음·연결됨(정적 확인) / 결함 1건 | 결함: `_require_tenant(tenant_id, location_brief["tenant_id"])`가 서비스에서 항상 같은 값을 넣어 호출되므로(IO:1536-1539) API 경로에서는 형식적 검사가 됨. 지표 누락을 통과로 보지 않는 점은 올바름(시험 `test/unit/phase2/test_operations.py:75`의 두 번째 규칙 False) |
| prepare | 저장 `franchise_roadmaps`(`0015_phase2_platform.sql:258`+`0018_internal_operations.sql`의 store 열): stages·checklist jsonb, status=`draft`. 응답의 `status`는 항상 `"draft"`(IO:2296-2316의 `_roadmap_item`). 조회 `GET /v1/ops/franchise-roadmaps?storeId`(IO:2669) | 있음·연결됨(정적 확인) / 결함 1건 | 결함: 상태가 `draft` 하나뿐이고 이후 값으로 바꾸는 코드가 없음(Grep: `franchise_roadmaps` UPDATE 0건). 단계 진행·사람 결정·문서 완료를 기록할 곳이 없어 '계획 생성'과 '실제 준비 완료'를 구분하는 값 자체가 없음. 쓰기 권한은 owner·hq_admin만(`_ROADMAP_WRITE_ROLES`, IO:84) |
| act | 외부 효과 없음(`external_effect: False`, `autonomy_level: L2`). 사람 결정 기록 없음 | 신규(사람 결정·진척 기록) | 실제 출점·계약은 이 제품의 효과가 아니라 점주의 외부 행동이므로 효과 경로가 필요하지 않고, 필요한 것은 진척 근거(문서 참조·결정자·시각)를 남기는 내부 기록임(추정) |
| verify | 단위 `test/unit/phase2/test_operations.py::test_roadmap_consumes_plan17_brief_without_redefining_it`(:75), `::test_roadmap_rejects_cross_tenant_plan17_brief`(:95). PG `test_internal_operations_api_pg.py`의 로드맵 구간(:189-247, 권한 :267). 웹 `web/lib/live-feature-franchise.test.ts`(미충족 항목을 이름으로 표시 등). 시드 `scripts/seed/seed_franchise_demo.py` | 평가 공백 | 준비 없는 확장 추천을 막는 시험은 없음. 확장 추천 자체가 없고 체크리스트 결과만 있음 |
| 화면 | 읽기 전용 표면 `franchise`(`web/components/LiveFeatureSurface.tsx:29`, `web/lib/deep-surfaces.ts`의 `/ops` 허브 링크 '프랜차이즈 로드맵'). BFF는 GET만(`web/app/api/ops/franchise-roadmaps/route.ts:4`) | 있음·연결됨(읽기, 정적 확인) / 미배선(쓰기) | 로드맵 생성·진척 기록 화면과 POST BFF가 없음 |

평가 공백
- 선행 조건 미충족 상태에서 다음 단계로 넘어가지 못하는지, 계획만 있는 상태가 '준비 완료'로 표시되지 않는지에 대한 시험.

외부 조건
- 없음. 정보공개서·계약 준비 등 외부 서류의 실제 발급·제출은 점주의 외부 행동이며 이 기능은 참조와 사람 결정만 기록하므로 로컬 PG만으로 확인할 수 있습니다(추정). 법률 자문은 이 기능의 범위가 아닙니다.

다음 B단계 후보
1. 로드맵 진척 기록 계약(외부 조건 없음): 새 마이그레이션으로 `franchise_roadmap_progress`(append-only: 단계 이름, 선행 조건 번호, 상태 `not_started|evidence_attached|human_confirmed`, 근거 참조, 결정자, 시각)를 만들고 `POST /v1/ops/franchise-roadmaps/{id}/progress`를 추가합니다. 응답의 로드맵 상태는 진척에서 계산합니다. 변경 파일: 새 마이그레이션, `IO`(create_franchise_roadmap 인근, 라우트 IO:2649-2680), `P2O`(build_franchise_roadmap), `_roadmap_item`. 시험: `test_internal_operations_api_pg.py`와 `test/unit/phase2/test_operations.py`. 확인할 상태: `franchise_roadmap_progress` 행, 목록 응답의 계산된 상태. 새 라우트는 등록부를 점검해야 합니다.
2. 입지 브리프 연결: `source_brief_ref`를 `locations.id`로 검증하고 `metrics`를 그 브리프 payload(F042)에서 읽어 오며 요청 값은 덮어쓰기 목적일 때만 허용합니다. 변경 파일: `IO`(create_franchise_roadmap), `GR`의 location 조회 재사용. 시험: 통합 시험에 '없는 브리프 거절' 추가. F042 후보 1(자료 기준일)과 payload 형식이 겹치므로 필드 이름을 먼저 맞춰야 합니다.
3. 읽기 화면에서 상태 표현 정정: 로드맵 상태를 'draft' 고정 문구 대신 진척에서 계산한 상태(예: 준비 중, 근거 첨부, 사람 확인)로 표시. 변경 파일: `web/lib/live-feature-parse` 계열(franchise 파서, `web/lib/live-feature-types.ts`), 시험 `web/lib/live-feature-franchise.test.ts`. 후보 1 이후.

## P71-F044 · 지점 비교·히트맵·공통 예외

사용자 결과: 여러 매장을 가진 점주가 같은 기간·같은 단위로 매장을 비교하고, 비교할 수 없는 매장과 누락된 원천을 숨기지 않고 보며, 매장 간 공통 예외를 권한 있는 범위 안에서만 집계해 봅니다.

`MGR`는 `src/infrastructure/api/manager.py`입니다. `MGR`는 PLAN70 Phase 6 미커밋 작업과 겹칩니다(W에서 `git status` 기준 수정 상태).

| 칸 | 현재 경로(파일:줄, API, 화면, 시험) | 분류 | 근거·비고 |
|---|---|---|---|
| source | 매장 지표 `POST /v1/ops/store-metrics`(IO:2349-2367, 서비스 IO:708-746): 수행률(`fulfillment_rate`)·매출(`sales_krw`)·클레임(`claims`)을 `store_metrics`에 지표별 행으로 기록. 유일한 쓰기 경로임(Grep: `INTO store_metrics`는 IO:732 한 곳). `sales` 표(POS 웹훅)에서 지표를 만드는 코드는 없음 | 있음·연결됨(수기 입력 경로, 정적 확인) / 미배선 | 미배선: 제품 화면의 BFF에 `store-metrics` POST가 없음(`web/app/api/ops/`에 `monitor`·`demand-forecasts`·`franchise-roadmaps` 라우트만). 따라서 제품 경로에서는 지표가 쌓이지 않음. 지표에 기간(일·주·월)과 단위 정의가 없음: `measured_at` 한 시각과 `source_ref` 문자열뿐(`0015_phase2_platform.sql:234-243`) |
| compute | `make_monitor_snapshot`(`src/domain/entities/phase2_growth.py:336-348`): 매장별 `health_score = max(0, 수행률 − 클레임 수×0.05)`, 매장 정렬, 총매출 합계. `monitor_snapshot`(IO:748-781): 매장·지표 쌍마다 `DISTINCT ON … ORDER BY measured_at DESC`로 최신 값을 따로 고르고, 세 지표가 모두 있는 매장만 포함 | 결함 3건 | 결함 1: 지표마다 최신 값을 독립적으로 고르므로 한 매장의 매출·수행률·클레임이 서로 다른 시점·기간 값일 수 있고 어느 시점인지 응답에 없음(IO:760-766, 셀에 `measured_at` 없음 IO:2210-2226). 총매출 `total_sales_krw`는 이렇게 기간이 섞인 값을 합산함. 결함 2: 지표가 하나라도 없는 매장은 오류나 '자료 없음' 표시 없이 조용히 빠짐(`required <= values.keys()` 필터, IO:773-780). 0으로 채우지는 않으나 '누락 원천 표시'는 없음. 결함 3: `health_score`의 클레임 감점은 건수에 고정 계수 0.05를 곱해 매장 규모(주문 수)를 정규화하지 않음. 시험은 이 식을 그대로 단언함(`test/unit/phase2/test_growth.py:111-122`) |
| prepare | 읽기 모델만 있고 준비본·승인 대상은 없음: `GET /v1/ops/monitor?storeId`(IO:2369-2380). 권한 범위는 `_store_access`(IO:403-421)가 정함: 대표·본사 관리자는 테넌트 전체 매장, 그 외는 활성 멤버십 매장만, 없는 매장은 403. 별도 읽기 모델: `GET /v1/manager/briefings/today`의 `normal_summary.stores`(`MGR:2112-2125`, 지표 SQL `MGR:1911-1920`, 같은 `DISTINCT ON` 방식) | 있음·연결됨(정적 확인) / 결함 1건 | 결함: 브리핑의 지표도 매장·지표별 최신 값을 따로 고르고 신선도는 전체 한 값으로 합산함(`MGR:2096-2108`의 `source_freshness`). 매장별 신선도와 비교 기준 기간이 없음. 같은 방식이 두 곳(IO:760, MGR:1911)에 중복돼 있어 규칙이 두 벌임 |
| act | 없음(L0 읽기 모델, `autonomy_level: "L0"`). 공통 예외 집계 함수 없음. 사건 목록은 매장·기능으로 거르는 조회(`GET /v1/manager/cases?storeId&featureId`, `MGR:2181-2198`)만 있고, 여러 매장에 걸친 같은 종류의 예외를 묶는 코드는 없음 | 신규(공통 예외 집계) | 작업표의 '매장별 예외와 결과를 정확한 범위로 집계'에 해당하는 코드가 없음(Grep: `common_exception`·교차 매장 집계 일치 0건) |
| verify | 단위 `test/unit/phase2/test_growth.py::test_store_heatmap_is_an_l0_read_model`(:111). PG `test/integration/test_internal_operations_api_pg.py::test_internal_operations_persist_deterministic_read_models_and_proposals`(:87)의 지표·모니터 구간(:96-115, 중복 409), `::test_internal_operations_enforce_role_store_and_tenant_scope`(:251, 모니터 권한 :279,:294). 브리핑 `test/integration/test_briefing_projection_pg.py::test_pending_approval_is_one_card_and_metrics_are_folded`(:158), `::test_manager_briefing_denies_non_manager_cross_store_and_revoked_membership`(:183). 웹 `web/lib/live-feature-monitoring.test.ts` | 있음·연결됨(시험 파일 존재, 이번 단계에서 실행하지 않음) / 평가 공백 | 평가 공백: 서로 다른 기간의 지표 혼합, 지표 누락 매장의 표시, 다른 테넌트 지표 혼입은 권한 시험은 있으나 '기간 혼합'과 '누락 표시' 시나리오는 없음 |
| 화면 | 읽기 전용 표면 `monitoring`(`web/components/LiveFeatureSurface.tsx:27`, `web/lib/deep-surfaces.ts` `/ops` 허브 '매장 모니터링'). BFF `web/app/api/ops/monitor/route.ts`는 GET. 파서 `web/lib/live-feature-types.ts`는 총매출이 숫자가 아니면 '확인 불가'로 표시('0이 아님', 시험 `live-feature-monitoring.test.ts:66`) | 있음·연결됨(읽기, 정적 확인) | 히트맵 시각 표현·기간 선택·비교 불가 매장 표시는 없음. 매장 수가 0인 테넌트는 정상 빈 상태로 처리됨 |

평가 공백
- 서로 다른 기간·단위 지표가 한 비교에 섞이는 경우, 지표 누락 매장이 목록에서 사라지는 경우, 타 매장(권한 밖) 지표가 합계에 섞이는 경우를 실제 상태로 확인하는 시험.

외부 조건
- 없음. 지표 원천(POS `sales`, 클레임 `customer_cases`)이 이미 로컬 PG에 있어 대역 없이 확인할 수 있습니다. 실제 POS 연동은 이 기능의 선행 조건이 아닙니다.

다음 B단계 후보
1. 기간 고정 비교 읽기 모델(외부 조건 없음): `store_metrics`에 기간(`period_start`/`period_end`)과 단위를 필수로 하는 새 마이그레이션과 입력 계약을 두고, `monitor_snapshot`이 요청한 동일 기간(예: `date=…`)의 값만 선택하며 지표가 없는 매장은 `missing_metrics` 목록과 함께 `comparable=false`로 반환합니다. 합계는 비교 가능한 매장만 포함하고 제외 건수를 같이 줍니다. 변경 파일: 새 마이그레이션, `IO`(save_store_metrics, monitor_snapshot, `_snapshot_item`), `src/domain/entities/phase2_growth.py`(make_monitor_snapshot, HeatmapCell). 시험: `test_internal_operations_api_pg.py`에 기간 혼합·누락·타 테넌트 시나리오, `test_growth.py:111` 확장. 확인할 상태: `store_metrics` 행과 응답의 `comparable`/`missing_metrics`. 겹침: `MGR`의 브리핑 지표 SQL(MGR:1911)은 PLAN70 Phase 6 수정 파일이라 이번에는 건드리지 않고 규칙만 `IO` 쪽에 정함.
2. 지표 입력 경로 연결: `sales` 표(POS)와 `customer_cases`에서 기간별 지표를 계산해 `store_metrics`에 기록하는 읽기 전용 집계 함수 또는 작업, 또는 `POST /v1/ops/store-metrics`의 BFF. 변경 파일: `IO` 또는 새 집계 모듈, `web/app/api/ops/store-metrics/route.ts` 신규(등록부 점검 필요). 시험: PG 시험에 `sales` 행 삽입 후 지표 일치 확인. 후보 1 이후.
3. 공통 예외 집계 읽기 모델: `manager_cases`를 현재 권한의 매장 범위에서 `feature_id`·`lifecycle`·`kind`별로 매장 수와 함께 세는 읽기 함수(예: `GET /v1/manager/cases/summary`)를 추가합니다. 변경 파일: `MGR`(미커밋 수정 파일이므로 PLAN70 Phase 6 정리 뒤) 또는 별도 라우터. 시험: 새 PG 시험으로 '권한 밖 매장 사건은 합계에서 제외'를 확인. 후보 1과 독립이나 `MGR` 겹침 때문에 후순위입니다.

## 영역 요약

조사 범위와 한계: P71-F032부터 F044까지 13개 기능의 코드·시험·화면을 W에서 읽기만 했습니다. 시험·PG·브라우저는 실행하지 않았고, 모든 '있음·연결됨'은 정적 확인입니다. 이 조사만으로 기능 완료를 표시하지 않았고, 보류 중인 외부 조건(공급자, 카카오, 인스타그램, 공식 상권 API 등)은 해제하지 않았습니다. 구현 대장의 상태는 바꾸지 않았습니다.

### 기능별 분류 개수
한 칸이 두 분류에 걸리면 각각 한 번씩 셉니다. '해당 없음'은 따로 두었습니다. 6칸은 source·compute·prepare·act·verify·화면입니다.

| 기능 | 있음·연결됨 | 미배선 | 결함 | 신규 | 평가 공백 | 비고 |
|---|---|---|---|---|---|---|
| F032 재고·입출고·단위 | 4 | 0 | 2 | 1 | 1 | 입출고 원장 없음, 추천이 `inventory_items` 덮어씀 |
| F033 수요·인력 예측 | 2 | 2 | 2 | 0 | 1 | act 해당 없음 1, 판매 시계열(`sales`) 미연결, backtest 없음 |
| F034 발주·승인·입고·청구 | 3 | 0 | 4 | 1 | 1 | 중복 주문 기록 가능, 합계 불일치 입고도 `resolved`, 승인·청구 없음 |
| F035 문의 분류·응답·후속 | 4 | 1 | 2 | 1 | 1 | 재오픈 신호 검사가 항상 통과, `waiting_customer` 도달 불가 |
| F036 예약·취소·노쇼 | 0 | 0 | 0 | 5 | 1 | 전부 신규, 문자열 참조 배열만 존재 |
| F037 리뷰 답변·불만 회복 | 1 | 4 | 1 | 1 | 1 | 리뷰 초안이 별점 상용구, 고객 사건과 미연결, 화면 없음 |
| F038 단골·재방문 캠페인 | 5 | 1 | 3 | 1 | 1 | 수신거부 미반영, 목적 분리 없음, 고객·결과 BFF 없음 |
| F039 SNS 콘텐츠·예약 게시 | 1 | 1 | 2 | 2 | 1 | 편집·버전 없음, 톤 문구가 캡션에 노출, 게시 경로 없음 |
| F040 한산 시간 캠페인 | 4 | 0 | 4 | 2 | 1 | 재고 단위 합산, 용량이 예측 최댓값 대체, 조회가 쓰기 유발 |
| F041 성장 목표·재검토 | 3 | 0 | 0 | 4 | 1 | 성장 관찰 경로(F10 등) 없음, 계획 계약 없음 |
| F042 상권·입지 시뮬레이션 | 1 | 2 | 1 | 1 | 1 | act 해당 없음 1, 출처 합산, 기준일·인용 없음 |
| F043 프랜차이즈 로드맵 | 3 | 2 | 2 | 2 | 1 | 상태가 `draft` 고정, 입지 브리프 미연결 |
| F044 지점 비교·히트맵 | 4 | 1 | 2 | 1 | 1 | 지표별 최신 값 혼합, 누락 매장 조용히 제외, 지표 쓰기 BFF 없음 |

합계: 있음·연결됨 35, 미배선 14, 결함 25, 신규 22, 평가 공백 13(칸 기준, 중복 포함).

### 영역 공통 관찰
- 외부 조건 없이 로컬 PG만으로 B단계를 진행할 수 있는 후보가 많습니다(F032, F033, F034의 수기 경로, F035, F036의 수기 원장, F038, F039의 버전화, F042, F043, F044). 실제 공급자·채널 효과가 필요한 부분(F034 공급자 주문, F037·F039 게시, F038 발송)은 모두 보류 조건에 걸려 있고 이 보고서는 해제하지 않았습니다.
- 여러 기능이 '수기 입력 또는 호출자 제공 값'을 정본처럼 쓰고 있습니다(F033 예측 표본, F034 추천 입력, F038 수신거부·발송 횟수, F042 입지 자료, F043 지표, F044 지표). 실제 원천(`sales`, `consent_records`, `locations`)과 연결하는 것이 여러 기능의 공통 선행 조건입니다.
- 새 BFF 라우트나 화면을 추가하는 후보는 등록부 네 곳(라우트·OpenAPI·권한·시험 센서)을 지나야 하므로 후순위로 두었습니다.

### 파일 겹침 지도
- `src/infrastructure/api/internal_operations.py`: F032, F033, F034, F043, F044가 같이 수정합니다. 한 번에 하나의 B단계만 이 파일을 수정하도록 순서를 정해야 합니다.
- `src/infrastructure/api/growth.py`와 `src/domain/entities/phase2_growth.py`: F037, F038, F039, F040, F042가 같이 수정합니다.
- `src/infrastructure/api/customer_cases.py`와 `src/domain/entities/customer_case.py`: F035, F036, F037이 같이 수정합니다.
- PLAN70 Phase 6 미커밋 파일과 겹침: F041(`autonomous_manager_intents.py`, `manager_reads.py`, `manager_tool_policy.py`), F044의 브리핑 읽기(`src/infrastructure/api/manager.py`). Phase 7·8 착수 전에는 이 파일을 건드리는 후보를 후순위로 둡니다.

### 영역 안에서 먼저 할 B단계 후보 3개
1. **수기 주문·입고 기록의 서버 검증과 이동 중 수량 반영(F034 후보 1+F032 후보 2).** 근거: 가장 큰 사용자 피해(중복 발주)와 직접 연결되고(`manual_order_attestations`에 준비본당 유일 제약 없음, 같은 키 재시도가 409, `received` 입고가 수량 합계와 무관하게 `resolved`, `confirmed_inbound`가 어디서도 0이 아님), 외부 조건이 없으며, 기존 시험 `test_f07_inventory_proposal_api_pg.py`를 확장해 실제 상태(행 수, 케이스 생애주기)로 확인할 수 있습니다. 파일: `internal_operations.py`, 새 마이그레이션. F032 후보 1(입출고 원장)과 같은 파일이므로 이 후보를 먼저 하고 원장은 다음에 합니다.
2. **기간 고정 지점 비교 읽기 모델(F044 후보 1).** 근거: '다른 기간 혼합'과 '누락 매장 조용한 제외'는 계약 위반이 코드에서 확인된 결함이고(`DISTINCT ON … measured_at DESC`가 지표별로 독립), 외부 조건이 없으며, 같은 규칙이 F040 이후의 비교 기능에도 쓰입니다. PLAN70 Phase 6 미커밋 파일(`manager.py`)은 건드리지 않고 `internal_operations.py` 쪽 규칙만 바꿉니다.
3. **고객 사건 재오픈 신호 검증과 고객 확인 상태 도달(F035 후보 1, F037 선행).** 근거: 재오픈 계약이 요청 본문 값 하나로 만들어져 검사가 항상 통과하고(`customer_cases.py:880-882`), `waiting_customer` 상태가 API로 도달할 수 없어 `no_response` 해결 사유와 '고객 확인 전 종결 방지'가 동작할 수 없습니다. F037(불만 회복)의 선행 조건이고 외부 조건이 없으며 기존 `test_customer_case_api_pg.py`를 확장해 확인할 수 있습니다.

차순위 후보: F038 후보 1(수신거부 반영, 발송 경로가 생기기 전에 먼저 정해야 하는 안전 규칙), F040 후보 1(재고 단위 합산 수정, F032 단위 규칙과 같은 의미), F039 후보 1(초안 버전화), F042 후보 1(자료 기준일·출처 필드).
