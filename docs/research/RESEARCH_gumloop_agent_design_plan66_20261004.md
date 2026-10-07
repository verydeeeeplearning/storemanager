# Gumloop 사례를 통한 Store OS 자율형 매니저 설계 보완 조사

국내 적용 후속: [대한민국 SMB 업무와 연동 설계](RESEARCH_korea_smb_agent_localization_20261004.md). 사용자 요청에 따라 여섯 업종 구성, 국내 업무 패키지, 네이버·카카오·POS·회계·ERP의 확인된 API 범위와 인수 기준을 구체화했다.

Gumloop는 Store OS의 자율형 매니저를 제품으로 표현하고 SMB 전반의 업무로 확장하는 데 참고 가치가 높다. 특히 업무별 시작점, 실행 전에 확인할 변경 내용, 반복 실패에서 나온 개선안, 업무 결과와 비용을 연결하는 화면이 유용하다. 권고는 기존 실행 기반 위에 고객 확보·재방문, 견적·납품·수금, 구매·재고, 채용 후 온보딩 같은 업무를 추가하는 것이다. Gumloop 서비스 도입이나 런타임 교체를 권고하는 조사는 아니다.

조사일은 2026년 10월 4일이다. 사용자가 지정한 솔루션 6개와 Use Cases 페이지를 읽고, 연결된 고유 사용 사례 34개의 제목·개요를 전수 확인했다. 그중 16개는 상세 기능 설명을 확인했다. 공식 기능 문서, 고객 사례 4개, 업무 자동화 예시와 HR·결제·ERP·일정 커넥터 설명을 추가 대조했다. 로그인한 제품의 실제 동작, 유료 플랜별 제공 범위, 성능·보안 인증의 독립 검증은 수행하지 않았다.

사용자의 후속 지시에 따라 조사 범위를 현재 매장 업무에서 SMB의 다른 영역까지 넓혔다. 기존 세 업무는 공통 실행 기반의 검증 순서이며 최종 제품 범위의 상한이 아니다. 아래의 우선순위는 개발 순서에 관한 제안으로 읽는다.

이 문서는 **설계 보완 제안**이다. PLAN66·68의 승인 범위, 구현 상태, 출시 게이트를 변경하지 않는다. 외부 제품 설명은 아래에서 ‘Gumloop 설명’, 저장소 사실은 ‘현재 근거’, 우리가 도출한 변경은 ‘제안’으로 구분한다.

## 비교 기준과 현재 상태

사용자 요청의 기준인 [PLAN66](../plans/PLAN_66_franchise_b2b_commercial_readiness.md)은 프랜차이즈 B2B 상용화, 복구, 본사 운영, 지원, 비용, 데이터 생명주기의 수용 조건을 소유한다. 자율형 운영 매니저의 직접 설계는 현재 [PLAN68](../plans/PLAN_68_agent_first_manager.md), [68A 서버 계약](../plans/PLAN_68A_agent_manager_contracts.md), [68B 제품 경험](../plans/PLAN_68B_agent_manager_experience.md), [68C 검증](../plans/PLAN_68C_agent_manager_verification.md)에 있다. 두 계획의 소유권을 유지해야 중복 구현을 피할 수 있다.

또한 [기존 SMB 확장 설계](../design/agent-manager-smb-expansion.md)에 SMB-01~12와 PLUS-01~05가 이미 있다. 성장·마케팅·월간 재무·일반 업무 연동은 신규 아이디어가 아니라 기존 제품 목표다. 이번 조사는 그 목표를 구체적인 반복 업무로 분해하고, 아직 독립된 업무 계약이 구체화되지 않은 영역을 제안한다. 세부 상태는 [SMB 확장 인수 대장](../release/plan68/expanded-acceptance-matrix.json)의 미검증 범위를 따른다.

- PLAN66 실행 대장은 2026년 9월 11일 갱신 기준으로 45개 작업 중 11개 완료, 25개 진행, 9개 대기이며, 8개 출시 게이트는 모두 `not_run`이다. 이는 오늘 운영 환경에서 다시 측정한 결과가 아니다. [실행 대장](../release/plan66/implementation-status.json)
- PLAN68 대장에서는 이번 제안과 직접 관련된 K05~K18, U11·U12·U16, Q05가 `pending`이다. 코드의 부분 구현과 대장상의 인수 완료를 혼동하지 않는다. [실행 대장](../release/plan68/implementation-status.json)
- 조사 시 HEAD는 `6b38041e33c3fec1e3c078e6199315647f584714`이며 작업 트리에 다른 작업의 변경이 있었다. 아래 코드는 그 시점 작업 트리의 읽기 전용 표본 확인이다. 전체 실행 배선 감사나 테스트 재실행은 아니다.

이미 존재하는 중요한 기반도 확인했다.

| 확인한 로컬 근거 | 비교에 주는 의미 |
|---|---|
| [manager_next_action.py](../../src/domain/entities/manager_next_action.py) | 읽기·계산·자료 요청·제안·대기·재확인·인계·완료 후보를 구분한다. 다음 행동 제안을 실행 권한으로 취급하지 않는다. |
| [delegation_policy.py](../../src/domain/services/delegation_policy.py) | 범위·버전·유효기간·허용·금지·보고 조건을 결정론적으로 조합한다. 정책 엔진을 새로 도입할 이유가 없다. |
| [work_engine.py](../../src/infrastructure/agents/work_engine.py) | 관측·산술·판단·인가·집행을 분리하고 기존 그래프 실행 경로를 사용한다. |
| [mcp_seam.py](../../src/infrastructure/agents/mcp_seam.py) | 인증된 요청의 tenant 경계와 직접 실행 가능한 도구 등급의 제한이 있다. 커넥터 수가 권한의 기준이 아니다. (PLAN_70 Phase 2에서 제거, 필요하면 git 이력에서 복원) |
| [manager_case_control.py](../../src/infrastructure/runtime/manager_case_control.py) | Case 제어가 연결된 run·승인·outbox와 조정된다. ‘일시정지 버튼’만 새로 만들 문제가 아니다. |
| [attention_policy.py](../../src/domain/services/attention_policy.py) | 중요도·자료의 오래됨을 처리하는 기반이 있다. 선제 보고를 전부 신규 기능으로 분류하면 안 된다. |

## 요청한 일곱 페이지의 판단

| 페이지 | 확인한 내용과 근거 수준 | Store OS에 적용할 판단 |
|---|---|---|
| [Marketing](https://www.gumloop.com/solutions/marketing) | 콘텐츠·SEO·경쟁 분석·광고·데이터 업무를 커넥터, 공유 스킬, 반복 실행, 결과물로 구성한다. 제품 소개 수준이다. | SMB-02/04를 콘텐츠 준비·지역 수요·캠페인·성과 검토로 구체화한다. SEO 필요성은 업종별로 달리 판단한다. |
| [Sales](https://www.gumloop.com/solutions/sales) | 발굴·통화 후속·리드 보강·파이프라인 검토와 조직별 평가 기준을 강조한다. | ‘문의→상담→견적→후속→수주’로 번역한다. 가맹 영업뿐 아니라 소형 대행사·설치·수리·교육 사업에도 적용 후보가 된다. |
| [Operations](https://www.gumloop.com/solutions/operations) | 공개 본문은 업무 자동화 소개와 공통 기업 통제가 중심이며 상세 실행 설계는 적다. | 구체적 힌트는 Data·Invoice·Sheets·Chief of Staff 상세 사례에서 얻는다. 이 페이지로 복구 보장을 추론하지 않는다. |
| [Engineering](https://www.gumloop.com/solutions/engineering) | 코드와 시각적 자동화를 함께 쓰는 방향, 개발 도구 연결, 공통 관리 기능을 소개한다. | 결정론 계산과 모델 판단을 섞어 쓰는 기존 업무 엔진 방향과 부합한다. 범용 시각적 편집기·컴퓨터 사용 도입 근거로 삼지 않는다. |
| [Support](https://www.gumloop.com/solutions/support) | 티켓 분류·후속 연락·이탈 신호를 소개한다. 상세 사례에서는 중복 이슈 묶기와 담당자 이관이 구체화된다. | SUP-01~03의 사건 처리와 책임자 인계에 우선 적용한다. 제품 운영지원과 매장 소비자 문의는 별개로 유지한다. |
| [Security](https://www.gumloop.com/solutions/security) | 도구별 인가, 실행 주체 추적, 자격증명 회수, MCP 목록을 설명한다. 심화 거버넌스는 Gumstack으로 연결한다. | 고객이 통제를 확인하는 관리 화면을 참고한다. Gumstack 기능이 모든 Gumloop 상품에 포함된다고 전제하지 않는다. |
| [Use Cases](https://www.gumloop.com/use-cases) | 역할보다 구체적인 업무와 결과물을 시작점으로 제시한다. 연결된 고유 상세 사례는 34개였다. | ‘에이전트 만들기’ 대신 ‘맡길 일 고르기→가능한 자료 확인→범위 검토→첫 결과’로 진입을 구성한다. |

운영·개발·지원 솔루션 페이지가 짧다는 사실을 해당 제품 기능이 없다는 뜻으로 읽지 않았다. 공개 자료에서 확인되는 구체성의 차이다.

## 상세 사례에서 가져올 업무 패턴

아래 11개는 상세 본문까지 확인했다. 오른쪽은 Store OS에 대한 제안이며, Gumloop가 국내 POS나 우리의 업무 계약을 지원한다는 뜻이 아니다.

| 상세 사례 | Gumloop 설명에서 확인한 패턴 | 우리 적용 후보 |
|---|---|---|
| [Data Agent](https://www.gumloop.com/use-cases/data-agent) | 공통 지표 정의를 사용해 질문·차트·정기 보고를 연결 | 마진 조사에서 지표 정의·자료 시점·계산 근거를 함께 제공. 자유 SQL을 직접 허용하기보다 기존 읽기·계산 포트 사용 |
| [Invoice Processor](https://www.gumloop.com/use-cases/ai-invoice-processing-agent) | PDF 추출, 합계 검증, 오류 표시, 기록 전 필드 확인 | 원천 자료 수집→정형 검증→격리·검토→반영. POS-01~04·IMP-02의 제품 설명을 구체화. OCR은 별도 범위 |
| [Chief of Staff](https://www.gumloop.com/use-cases/chief-of-staff-agent) | 여러 요청을 정리하기 전에 관련 자료를 조회하고 우선순위를 설명 | 다중 intent를 접수하고 자료가 필요한 항목과 당장 가능한 항목을 구분. 다른 업무를 조용히 취소하지 않음 |
| [Support Agent](https://www.gumloop.com/use-cases/support-agent) | 분류, 중복 연결, 심각도·담당자 매핑, 반복 문제 보고 | 사건을 합쳐 없애지 않고 공통 원인을 연결. SUP 운영지원과 소비자 문의의 권한·종결 조건은 각각 유지 |
| [Shopify](https://www.gumloop.com/use-cases/shopify) | 기본 운영 지침 위에 가게 지침을 더하고, 쓰기 전에 읽기와 변경 비교를 제시 | 본사 기본 기준+매장 예외+유효 버전. ‘초안 생성’과 ‘실제 반영’의 구분을 화면에 표시 |
| [Meeting Prep](https://www.gumloop.com/use-cases/meeting-prep-agent) | 일정 직전, 여러 원천을 묶은 시점 맞춤 브리핑 | 점장 교대·본사 점검 전 브리핑 후보. 단순 매일 정시 보고 외에 업무 기한과 연결된 재확인 |
| [CRM Agent](https://www.gumloop.com/use-cases/crm-agent) | 오래된 건 감지→근거 보강→우선순위·기록 갱신 | 정체 Case 발견→현재 사실 재조회→다음 행동 재판단. CRM 자체 도입보다 사건 관리 패턴 활용 |
| [Ad Campaign Management](https://www.gumloop.com/use-cases/ad-campaign-management) | 시간별 관찰, 일별 요약, 개선 초안과 결과 측정 | 관찰 주기와 사용자 보고 주기를 분리. 광고비 변경은 별도 승인·범위 결정 전 미지원 |
| [Competitor Analysis](https://www.gumloop.com/use-cases/competitor-analysis) | 변화 감지→추가 조사→공유 가능한 결과물 | 공고 조건 변경 감지 후 기존 dossier를 재검토하는 MON-03 패턴에 활용 |
| [Brand Monitoring](https://www.gumloop.com/use-cases/ai-brand-monitoring-agent) | 출처가 붙은 관측을 누적하고 필터 가능한 결과물 제공 | 리뷰·경쟁 관찰의 후속 후보. 원문 삭제·보존 정책을 무시한 무기한 누적은 채택하지 않음 |
| [Google Sheets Agent](https://www.gumloop.com/use-cases/google-sheets-agent) | 구조를 먼저 읽고 변경 범위를 보여 준 뒤 일괄 수정 | IMP import preview와 대사 결과, HQ 변경 영향 표시. 덮어쓰기 전 검토를 실제 서버 계약에 결속 |

## SMB 전반으로 확장할 업무 영역

Gumloop의 부서 이름을 그대로 메뉴로 옮기기보다, 소규모 사업자가 반복해서 놓치는 일을 지속 책임으로 묶는 편이 적합하다. 아래의 고객 가치와 우선순위는 **설계 가설**이다. 실제 시장 수요·연동 가능성·절감 시간을 측정한 순위가 아니다. 기존 SMB 요구와 연결하되, 새로운 영역은 별도 업무 계약과 인수 기준을 구체화한다.

| 업무 영역 | 매니저에게 맡길 요청과 자율 수행 흐름 | 사람의 결정과 완료 증거 | 기존 목표와 관계 |
|---|---|---|---|
| 성장 계획·콘텐츠·캠페인 | “다음 달 비는 시간대 매출을 채워 줘.” 실적·상품·대상·콘텐츠 성과를 읽고 계획·소재·일정 준비, 실행 후 재검토 | 게시 내용·대상·예산 승인. 게시 증거와 이후 판매·마진 관찰을 분리 | SMB-02/04·PLUS-01/05의 구체화 |
| 신규 문의·상담·견적 후속 | “들어온 문의를 놓치지 말고 견적 후속을 챙겨 줘.” 문의 분류, 필요한 정보 질문, 상담 준비, 견적 초안, 기한별 후속 | 견적 금액·범위·외부 연락 결정. 단순 전송 대신 고객 회신·수락·종결 상태 확인 | SMB-03/06 기반의 새 영업 lifecycle |
| 기존 고객·재방문·갱신 | “다시 오지 않는 고객과 갱신 누락을 챙겨 줘.” 동의·구매/방문 이력·열린 불만을 대조, 후속 대상과 제안 준비 | 연락 대상·혜택·빈도 승인. 수신거부 반영, 회신·재예약·갱신을 실제 기록으로 확인 | 성장·마케팅 목표에 고객 유지 계약 추가 |
| 예약·변경·노쇼 대응 | “예약 변경과 빈 시간을 관리해 줘.” 예약·가용 시간·담당자·준비 조건 확인, 변경 후보·리마인더 준비 | 예약 확정·취소·요금 정책 적용 결정. 실제 예약 상태와 방문 기록 분리 | SMB-03·PLUS-02의 예약형 업종 패키지 |
| 구매·재고·공급사 | “품절과 과잉 재고를 줄이고 입고를 챙겨 줘.” 판매·재고·리드타임·발주 잔량 확인, 보충안·대체안, 입고 지연 추적 | 공급사·수량·단가·기한 승인. 발주 수락, 실제 입고, 청구 대사를 각각 확인 | PLUS-01/02에 구매·입고 계약 구체화 |
| 비용·매입 청구서 점검 | “청구서 누락·중복·이상 금액을 찾아 줘.” 원본 수집, 필드 추출, 합계·발주·입고 대조, 예외 질문, 비용 요약 | 오류 정정·회계 반영·지급 결정. 검증된 기록과 unresolved 차이 보존 | SMB-05의 명확한 첫 업무 후보 |
| 청구·미수금·현금 일정 | “납품한 일의 청구와 미수 확인을 챙겨 줘.” 납품 확인, 청구 초안, 지급기한 관찰, 입금 대사, 후속 연락 준비 | 금액·세금 처리·외부 연락·환불은 정해진 승인 경로. 입금과 약속을 구분 | SMB-05를 넘어서는 고객 사업의 매출채권 업무 |
| 고객 불만·리뷰·서비스 회복 | “반복 불만의 원인을 해결해 줘.” 문의·리뷰 중복 연결, 원인 후보, 담당자 조치, 답변 초안, 후속 확인 | 보상·공개 답변 결정. 답변 발송·실제 조치·고객 확인을 각각 기록 | 지원 패턴을 고객사의 소비자 응대에 확장 |
| 채용 행정·온보딩·교육 | “지원자 연락과 새 직원 적응을 챙겨 줘.” 지원 서류 정리, 일정 조율, 승인된 안내 문서 준비, 교육·준비물 추적 | 채용·조건·권한 부여 결정은 담당자. 문서 발송과 교육 이수·계정 준비 완료를 구분 | 기존 근무 운영과 인접하지만 별도 onboarding 계약 필요 |
| 약속·프로젝트·납품 관리 | “고객과 약속한 일을 끝까지 챙겨 줘.” 메일·회의의 담당·기한 추출, 자료 요청, 중간 점검, 납품물 준비 | 일정·범위·추가 비용 합의. 내부 완료 보고와 고객의 납품 인수 분리 | SMB-03/07/08을 프로젝트형 SMB로 구체화 |
| 지식·문서·정기 의무 관리 | “매뉴얼과 갱신 기한을 놓치지 말아 줘.” 출처 검색, 문서 버전·소유자·만료일 확인, 변경안·준비 서류 제시 | 계약·규정·법률 판단은 해당 책임자. 검토·발행·수신·이행을 각각 추적 | SMB-01/08·HQ의 조직 지식 확장 |
| 계정·접근권·디지털 운영 | “퇴사자 접근과 끊긴 연결을 정리해 줘.” 계정·연동 목록, 사용권·오류·갱신 시점 확인, 정리안·담당자 인계 | 접근 회수·구독 해지·설정 변경 결정. 실제 공급자 반영과 잔여 접근 확인 | IAM·IMP 운영 경험을 고객사의 내부 IT 업무로 확장 |

여기서 **고객 사업의 청구·미수금**과 PLAN66 BIL의 **Store OS 구독 수금**은 다른 도메인이다. 기록·권한·금액·인수 조건을 공유 원장에 섞으면 안 된다. 마찬가지로 고객사의 채용 업무는 우리 사용자 계정 초대와 다르며, 소비자 응대는 Store OS 장애 지원과 다르다.

### 확장 판단을 뒷받침하는 추가 자료

- [AI Marketing Agent](https://www.gumloop.com/use-cases/ai-marketing-agent)는 조사·콘텐츠·CRM·캠페인을 한 업무로 연결하고 전송·기록 변경 전 확인을 설명한다. [Content Creation](https://www.gumloop.com/use-cases/content-creation)은 내부 자료를 여러 채널용 초안으로 전환한다. **우리 제안:** 한 번 검토한 상품·가격·브랜드 사실을 모든 소재가 공유하고, 원천이 바뀌면 미게시 초안을 재검토한다.
- [Social Media Agent](https://www.gumloop.com/use-cases/ai-social-media-agent)는 실제 계정 성과를 분석해 아이디어와 콘텐츠 일정을 만든다. **우리 제안:** 좋아요·노출만으로 목표를 끝내지 않고 예약·문의·판매·마진과 연결 가능한 범위를 표시한다. 해당 페이지의 핵심 결과는 분석과 계획이므로 자동 게시가 항상 된다고 전제하지 않는다.
- [Lead Qualification](https://www.gumloop.com/use-cases/lead-qualification-agent)은 분류 기준·배정 규칙·제외 목록·누락 감시를 설명한다. [Gong Agent](https://www.gumloop.com/use-cases/ai-gong-agent)는 통화의 약속을 담당자·기한과 연결하고 후속 초안을 만든다. **우리 제안:** 대기업 SDR 용어를 문의·견적·상담·납기 약속으로 번역한다.
- [업무 자동화 예시](https://www.gumloop.com/blog/business-process-automation-examples)는 고객 onboarding, 청구서 대사, 직원 안내 문서, 인터뷰 일정 등을 제시한다. [Greenhouse connector](https://www.gumloop.com/connectors/greenhouse-mcp)는 지원자 자료·면접 일정·평가 자료 조회 경로를 설명한다. **우리 제안:** SMB에서는 연락·일정·서류·교육 준비부터 시작한다. 자동 탈락 결정이나 직원의 잠재 성향 평가를 제품 가치로 삼지 않는다.
- [PayPal connector](https://www.gumloop.com/mcp/paypal)는 청구서·미납 알림·거래 조회를, [NetSuite connector](https://www.gumloop.com/connectors/netsuite-mcp)는 주문·재고·청구 관련 레코드와 시스템 간 연결을 설명한다. **우리 제안:** 미수 확인과 발주·입고·청구 대사의 구조를 참고한다. PayPal·NetSuite를 국내 SMB의 기본 도구로 채택하자는 뜻은 아니다.
- [Calendly connector](https://www.gumloop.com/connectors/calendly-mcp)는 가용 시간, 예약 목록, 취소, 일회 예약 링크 도구를 열거한다. **우리 제안:** 예약 후보 제시와 실제 확정의 차이를 모델링한다. 이 목록만으로 직접 예약 확정 기능이 있다고 가정하지 않는다.
- [Security](https://www.gumloop.com/solutions/security)는 Gumloop 플랫폼과 MCP 사용의 거버넌스를 설명한다. 위의 고객사 IT 관리 패키지는 **우리의 추가 발상**이지 그 페이지가 자율 보안 대응 Agent를 제공한다는 관찰이 아니다.

### 업종별로 묶어 제공할 네 가지 시작 구성

| 구성 | 예시 업종 | 먼저 묶을 업무 | 주로 확인할 성과 |
|---|---|---|---|
| 예약형 사업 매니저 | 미용·교육·방문 수리 | 문의→예약→준비→변경 대응→방문→재예약 | 문의 누락·조율 시간·예약 상태 정확성·재방문 |
| 판매형 사업 매니저 | 소매·식음·온라인 판매 | 수요→재고→구매→입고→판매 촉진→마진 확인 | 품절·과잉·폐기·대사 차이·공헌이익 |
| 프로젝트형 사업 매니저 | 소형 대행사·설치·제작·컨설팅 | 문의→견적→수주→약속 관리→납품 인수→청구→입금 대사 | 후속 누락·납기·재작업·미청구·미수 확인 |
| 여러 지점 운영 매니저 | 프랜차이즈·다지점 서비스 | 공통 기준→지점 예외→수행→문제 이관→통합 결과 | 기준 도달·미완료·반복 문제·조율 부담 |

이 구성들은 사용자에게 여러 Agent를 관리하게 하는 메뉴가 아니다. 한 매니저가 맡은 목표를 따라 필요한 업무 기능을 선택하고, 각 기능의 실제 결과를 공유하는 제품 구상이다. 업종별 효과의 크기와 최적 조합은 고객 자료로 검증해야 한다.

## 기능 사이를 이어야 생기는 추가 가치

부서별 자동화만 늘리면 사용자가 계속 자료를 옮기고 우선순위를 조정해야 한다. 다음 연결 흐름을 인수하면 기존 SMB 확장 목표의 ‘seamless’를 구체적으로 검증할 수 있다. 전부 설계용 시나리오다.

| 시작 사건 | 이어지는 업무 | 연결을 인수하는 핵심 조건 |
|---|---|---|
| 다음 주 예약·매출이 부족함 | 과거 수요·고객·상품 확인→캠페인 초안→재고·인력 검토→승인된 실행→예약·마진 관찰 | 같은 사업·기간·상품 근거 유지. 캠페인 도중 품절·인력 부족이 생기면 남은 실행을 재검토 |
| 신규 고객 문의 | 상담 준비→견적→일정·자원 확인→수주→납품→청구→입금 확인 | 문의·견적·주문·납품·청구의 식별자와 상태를 연결하되 하나의 ‘완료’로 합치지 않음 |
| 반복 불만 발생 | 관련 주문·예약 조회→현장 조치→답변 검토→고객 확인→FAQ·절차 변경 제안 | 같은 고객에게 중복 연락하지 않음. 공개 답변에 다른 고객·직원 정보가 섞이지 않음 |
| 공급사 단가 상승 | 원가·마진 재계산→대체 공급·가격·행사 선택지→승인→반영 결과·청구 차이 확인 | 세금·단위·통화·유효일을 보존. 비교 견적이 실제 발주나 입고로 둔갑하지 않음 |
| 새 직원 합류 확정 | 안내 자료·교육·장비·계정 준비→담당자 확인→근무 준비→누락 후속 | 확정된 채용 조건만 사용. 계정 권한은 담당자가 승인한 범위에 결속. 서류 생성과 실제 준비 완료를 구별 |

### 넓은 업무 범위를 지원하는 최소 설계 원칙

새 업무마다 별도 챗봇·스케줄러·승인·비용 원장을 만들지 않는다. 기존 responsibility·Case·wakeup·policy·approval·outbox·receipt·artifact 연결을 사용하고, 아래 내용을 업무별로 등록하는 방향을 권고한다. 이는 계약 설계안이며 현재 코드에 모두 구현됐다는 주장이 아니다.

| 업무별로 명시할 것 | 예시 |
|---|---|
| 시작·재개 조건 | 문의 접수, 고객 회신, 납기 도래, 새로운 청구서 |
| 필요한 자료와 신뢰 조건 | 주문 번호, 실제 금액·통화, 자료 시점, 권한·동의, 필수 항목 |
| 허용된 준비와 효과 | 읽기·비교·초안, 별도 허용된 발송·게시·확정 |
| 외부 서비스의 실제 능력 | 조회·작성·취소·결과조회 지원 여부와 검증 상태 |
| 필요한 결정 | 담당자, 현재 검토 대상, 내용·금액·기간·횟수 한도 |
| 완료와 예외 | 예약 확정, 실제 입고, 고객 인수, 입금 대사, 불명확 결과 |
| 보고·비용·보존 | 중요한 변화, 완료·실패·사람 결정, 총 작업 비용, 원문 보존 범위 |

커넥터 하나를 연결했다고 해당 업무가 완성된 것은 아니다. ‘메일 발송 도구 있음’과 ‘고객 문의를 누락 없이 종결함’은 다른 수용 조건이다. 국내 POS·회계·예약·쇼핑·메시지 서비스의 지원 여부는 각 공급자 공식 API·계정·권한·결과 조회를 별도로 확인한다.

### 확장 구현 순서 제안

1. **기존 목표를 실제 업무로 만들기:** 성장·콘텐츠, 이메일·일정 정리, 월간 비용 점검을 SMB-02~05에 따라 수직 연결한다. 동시에 문의 후속과 청구서 검토를 첫 고객의 실제 자료로 좁혀 검증한다.
2. **성과와 가까운 연결 넓히기:** 견적→납품→청구, 기존 고객→재예약·갱신, 구매→입고→청구 대사를 업종별로 추가한다. 원천 자료·효과 조회가 되는 영역부터 시작한다.
3. **조직 운영 추가:** 채용 후 onboarding·교육, 내부 문서·접근권 점검, 여러 지점의 공통 패키지를 추가한다.
4. **운영 결과를 보고 확장:** 누락·사람 재작업·해결 시간·완료당 비용·마진 영향을 기준으로 다음 업무를 선택한다. 웹사이트에 나열된 Agent 수를 제품 진척 지표로 삼지 않는다.

새 범위의 공식 작업 분할은 기존 [SMB 확장 설계](../design/agent-manager-smb-expansion.md)와 인수 대장에 연결할 후속 계획의 자리다. PLAN66에는 전 영역을 붙여 거대 계획으로 만들기보다 공통 상용화 조건과 해당 인수 증거를 연결한다. 이번 조사에서 계획이나 대장을 변경하지 않았다.

## 설계 보완 후보와 중복 여부

### 업무 패키지를 첫 화면의 단위로 사용

**제안:** 첫 화면에는 ‘마진 하락 조사’, ‘근무 공백 대응’, ‘지원사업 계속 확인’처럼 사용자가 맡길 수 있는 일을 제시한다. 각 항목에 필요한 자료, 가능한 자동 처리, 필요한 사람 결정, 나올 결과물을 보여 준다. 모든 커넥터를 먼저 연결하게 하지 않는다.

**현재 근거:** PLAN68 U16에 첫 가치·자료 범위·연결 상태가 이미 있다. 새로운 업무 카탈로그 엔진보다는 U16과 IMP-04의 지원 범위 표시를 구체화하는 보완이다. Gumloop의 [사례 선택 방식](https://www.gumloop.com/use-cases)에서 얻은 제품적 추론이다.

한 패키지의 설명은 기존 정본을 참조한다.

| 사용자에게 설명할 것 | 연결할 기존 정본 |
|---|---|
| 무엇을 계속 챙기는가 | 목표·책임·ManagerCase |
| 어떤 자료를 언제 확인하는가 | source·freshness·wakeup |
| 어디까지 맡겼는가 | 현재 delegation policy와 승인 범위 |
| 무엇을 받으면 끝나는가 | 업무 완료 조건·필수 evidence |
| 지금 왜 기다리는가 | 자료·사람 결정·연결·예산·실행 상태 |
| 어떻게 멈추거나 넘기는가 | 기존 Case 제어와 담당자 인계 |

### 감지와 본 실행을 분리하고 각각 비용을 기록

**Gumloop 설명:** AI trigger는 최초 기준 상태를 잡고 이후 변화만 탐지한다. 읽기만 가능하며 실행은 후속 에이전트가 맡는다. 감지가 비어 있어도 polling 비용은 발생한다. 중복 방지와 과도한 발화 차단도 설명한다. [AI triggers](https://docs.gumloop.com/core-concepts/ai_trigger_creation)

**제안:** 동일 자료의 반복 확인에는 가능한 한 저비용 센서를 사용한다. 의미 있는 변화나 기한 도래가 있을 때 기존 bounded 판단 경로를 깨운다. ‘조회 성공·변화 없음’, ‘조회 실패’, ‘자료 오래됨’, ‘초기 기준 미확보’를 별도로 표시한다. 초기 자료가 이미 위험한 경우를 놓치지 않도록 첫 스냅샷 평가와 이후 변화 감지는 구분한다.

**현재 근거:** K05~K08의 wakeup·inbox·재판단, RUN-03의 공정성, BUD-01~03의 비용 경계가 기반이다. 새 scheduler를 만들자는 제안이 아니다. 추가할 핵심은 **감지 시도·감지 오류·발화·실행·보고 비용의 분류**, 최초 관측 동작, 동일 이상에 대한 재알림 정책이다. Gumloop의 횟수·시간 상한을 그대로 복사하지 않고 우리 처리 창과 비용 실측으로 정한다.

### 정책 변경 전에 실제 영향 미리보기

**Gumloop 설명:** App Rules 편집기는 최근 도구 호출에 규칙을 다시 적용해 허용·차단·태깅 결과를 보여 준다. 조직과 에이전트 규칙은 함께 적용되고 차단이 우선한다. [App Rules](https://docs.gumloop.com/enterprise-features/app-policies/app-rules)

**제안:** 본사가 ‘마감 미완료 후속 확인’이나 점장이 ‘비긴급 보고 18시 묶음’을 바꾸면, 저장 전에 어떤 매장·업무·승인·예약이 달라지는지 보여 준다. 과거 합성 사례에 대한 판정 비교와 현재 진행 업무의 영향 목록을 함께 제공한다. 표본에서 문제가 없었다는 결과를 모든 미래 입력의 안전 보장으로 표시하지 않는다.

**현재 근거:** HQ-01/03의 유효 기준 preview, 기존 정책 compiler, K09의 승인 결속, K14의 영향 재검토가 있다. 보완점은 **변경 전후 판정 예시와 원인 설명을 같은 검토 화면에 모으는 것**이다. CEL이나 다른 규칙 언어를 새로 도입할 필요는 없다.

### 지식과 절차와 권한을 사용자가 구별하게 만들기

**Gumloop 설명:** Brain은 인용 가능한 지식, Skills는 재사용할 절차, Connectors는 실제 도구 동작을 맡는다. 조직 스킬은 중앙에서 배포할 수 있고 GitHub를 정본으로 둔 스킬은 Gumloop 안에서 읽기 전용이다. [Brain](https://docs.gumloop.com/core-concepts/brain), [Organization Skills](https://docs.gumloop.com/core-concepts/organization_skills)

**제안:** ‘우리 가게가 기억하는 것’에서 출처 있는 사실, 본사 절차, 개인 보고 선호, 실행 허용 범위를 별도 항목으로 설명한다. 검색한 문서가 바로 정책이 되거나 직원의 개인 선호가 본사 기준으로 승격되면 안 된다. 본사 패키지는 원본 버전과 매장 예외를 같이 보여 준다.

**현재 근거:** HQ·IMP-04, K14/15, U11에 이미 타입·범위·버전·철회가 설계돼 있다. 새 장기 메모리 저장소가 필요한 것은 아니다. UI와 출처·버전 추적을 강화하는 보완이다. 자료의 원천 권한 회수는 다음 동기화에만 의존하지 않고 기존 현재 소속 재검증과 함께 다뤄야 한다.

### 개선안을 적용한 뒤 같은 문제가 재발하는지 추적

**Gumloop 설명:** Reflections는 여러 작업에서 반복 신호를 찾고 원 대화 근거를 확인한 뒤 구체적 변경안을 낸다. 기본은 검토 대기이며, 적용 후 문제가 돌아오면 별도 상태로 표시한다. 기각한 제안을 반복하지 않고 활동이 적으면 검토를 건너뛴다. [Reflections](https://docs.gumloop.com/core-concepts/reflections)

**제안:** 개선안에 근거 사건, 반복 빈도, 변경 diff, 영향 범위, 적용 버전, 관찰 기간, 효과 확인 상태를 연결한다. ‘적용됨’ 다음에 ‘관찰 중·재발 확인·효과 판단 자료 부족’을 표시한다. 기각한 같은 제안은 동일 근거로 다시 제시하지 않되, 새로운 중대한 근거가 생긴 경우에는 그 차이를 설명한다.

**현재 근거:** K14의 적용·철회, U11의 측정·효과 확인 전 표시, Q05의 holdout·교란 통제가 이미 있다. 신규 보완은 **여러 사건에서 개선 후보를 만들 때의 기준**, **재발 추적**, **기각 제안의 반복 억제**, **검토 비용과 조용한 생략**이다. 초기에 자동 적용을 열거나 반복 승인을 권한 확대 근거로 삼지 않는다.

### 결과물을 대화 밖에서도 같은 업무로 다시 찾기

**Gumloop 설명:** 생성한 파일은 대화와 연결된 artifact이며, 같은 대화에서 같은 파일명을 다시 내보내면 버전으로 관리한다. 별도 미리보기와 접근 설정을 제공한다. [Agent Artifacts](https://docs.gumloop.com/core-concepts/agent_artifacts)

**제안:** 마진 조사표, 근무 후보안, 지원사업 dossier를 Case와 연결된 결과 카드로 보여 준다. 카드에는 결과물 버전, 사용한 자료의 기준시각, 부족한 자료, 후속 행동, 현재 완료 상태를 표시한다. 보고서를 만들었다는 사실만으로 외부 전달이나 업무 완료를 선언하지 않는다.

**현재 근거:** K11의 완료 증거, K12/13의 게시·도달, U05/U09/U10의 결과 화면에 연결한다. 파일명만으로 업무 식별자를 만들지 않는다. 일반 문서 편집기나 공개 파일 호스팅을 필수 범위로 추가할 필요는 없다.

### 연결 상태와 실제 실행 계정을 함께 설명

**Gumloop 설명:** 에이전트는 개인 기본 계정, 지정 계정, 팀 기본 계정을 선택할 수 있다. App trigger는 생성자의 자격증명을 사용한다고 설명한다. [Agents](https://docs.gumloop.com/core-concepts/agents), [Agent Triggers](https://docs.gumloop.com/core-concepts/agent_triggers)

**제안:** ‘POS 연결됨’ 외에 대상 매장, 연결 주체, 실제 사용 범위, 마지막 정상 수신, 실패 사유, 이 연결에 의존하는 업무를 보여 준다. 점장 이동·퇴사·연결 회수 시 대기 업무와 자격증명 사용권을 현재 정책으로 다시 확인한다. 후임자의 계정으로 조용히 바꾸지 않는다.

**현재 근거:** IMP-01·IAM-02·GOV-02 및 U16의 연결 해제 영향 preview가 이미 관련 계약을 가진다. 자동 실행의 주체까지 관리 화면과 인수 시험에 나타내는 보완이다. 비밀값은 화면·보고서·모델 문맥에 표시하지 않는다.

### 비용과 성공과 사람 개입을 한 업무에서 연결

**Gumloop 설명:** Performance는 비용, 품질 평가, 실행 목록을 연결하고 발생 경로·모델·커넥터별 사용량과 작업당 비용을 보여 준다. Evaluations는 기준별 판정과 분류값을 만든다. [Performance](https://docs.gumloop.com/core-concepts/agent_performance), [Evaluations](https://docs.gumloop.com/core-concepts/evaluations)

**제안:** 점주에게는 진행·기다림·필요한 결정·결과를, 본사 운영자에게는 지연·미확정 효과·재발·비용을 보여 준다. 대화 횟수나 모델 호출 수보다 근거 있는 완료당 비용, 사람의 재작업, 자료 부족으로 기다리는 시간을 측정한다. 지속 관찰 업무는 유한 업무와 분모를 나누고, 점검 준수·중요 변화 누락 등으로 평가한다.

**현재 근거:** BUD-03·OBS·REL-03, K17/Q08/Q10에 대부분의 지표가 있다. 보완은 **제품에서의 표시와 원장 연결**, **감지·판단·도구·보고·개선 검토 비용의 배분**이다. LLM 평가가 승인 위반·금액 정확도·receipt·업무 완료의 정본이 되어서는 안 된다. Langfuse 단일 싱크와 actor_id 비수출은 유지한다.

### 사람이 처리할 때 필요한 인계 내용을 고정

**제안:** 인계 카드에 문제, 영향 매장, 시급성, 확인한 근거, 이미 시도한 조치, 남은 결정, 담당자, 다음 확인 시점을 담는다. 외부 채널 전달 실패와 담당자 미확인을 따로 보여 준다. 같은 장애를 반복 설명하게 만드는 지원 비용을 줄이는 것이 목적이다.

**현재 근거:** SUP-03의 독립 CS 인수와 K10의 인계, K12/13의 보고·도달에 연결한다. 자동 답변 품질만 높이는 것으로 지원 운영을 완료 처리하지 않는다. 이 판단은 복잡한 문제를 사람에게 넘기는 [Samsara 사례](https://www.gumloop.com/blog/how-samsara-streamlines-marketing-and-sales-operations-with-gumloop)와 Reflections의 사람 조치 안내에서 얻은 제안이다.

### 전문 에이전트 위임은 읽기 작업부터 제한적으로 검토

**Gumloop 설명:** 별도 문맥의 전문 에이전트로 위임하고 결과를 모으는 방식을 제공한다. [Subagents](https://docs.gumloop.com/core-concepts/agents#subagents)

**제안:** 향후 근거 수집·비교처럼 독립된 읽기 업무가 실측 병목일 때만 제한적으로 쓴다. 부모의 tenant·매장·정책·비용·중지 상태는 자식에게도 적용돼야 한다. 자식 결과는 근거 후보이며 집행 승인이나 완료 증거가 아니다.

**현재 판단:** PLAN68의 현재 세 업무를 완주하기 위한 필수 추가 구조가 아니다. 기존 MON-03 lifecycle과 Store OS 경계를 먼저 재사용한다. 범용 다중 에이전트 조직도와 무제한 위임은 후순위다.

## 기존 계획에 넣을 구체적인 수용 조건 제안

아래 우선순위는 조사자의 제안이다. 새로운 작업 ID나 출시 게이트를 등록한 것이 아니다. 반영한다면 각 소유 작업의 명세·인수 대장에 동기화한다.

| 순서 | 반영 위치 | 추가하거나 더 명확히 할 수용 조건 |
|---|---|---|
| 1 | PLAN66 RUN-03·BUD-01/03, PLAN68 K05~08·K17 | 감지 성공·변화 없음과 감지 실패를 구분. 동일 source version의 중복 사건은 회차를 중복 만들지 않음. 감지 비용도 배부되며 한 매장의 이상 반복이 다른 매장 처리를 막지 않음 |
| 2 | HQ-01/03, K09·K14·U06/U11 | 정책 변경 preview의 대상·자료·정책 버전을 저장 시 재검증. 검토 중 자료가 바뀌면 stale 처리. 변경 후 영향 업무가 실제 재검토되고 옛 승인이 재사용되지 않음 |
| 3 | K14·U11·Q05, SUP-03 | 같은 문제를 근거로 개선안을 적용한 뒤 재발하면 추적 상태에 나타남. 표본 부족은 효과 입증으로 계산하지 않음. 기각한 동일 근거 제안의 반복 발행 방지 |
| 4 | BUD-03·OBS·REL-03, K17·Q08/Q10 | 같은 업무의 감지·판단·도구·보고·검토 비용을 중복 없이 합산. 재시도와 UNKNOWN 비용 보존. 시스템 실행 성공과 업무 완료를 별도 집계 |
| 5 | IMP-01·IAM-02·GOV-02, U16·Q02/Q06 | trigger 생성자 또는 연결 권한 회수 뒤 예약 실행·검색·외부 효과의 권한 재검증. 다른 매장의 공유 연결은 유지. ‘권한 회수로 대기’ 상태가 보임 |
| 6 | HQ-01~04·IMP-04, K14·U11 | 본사 v2 배포 중 매장 v1 진행 건의 keep/switch가 유지. 공통 패키지·매장 예외·적용 버전이 화면과 실행에 일치. 동시 변경은 CAS 충돌로 보존 |
| 7 | K11~13·U05/U09/U10 | 결과 카드에서 source 시점과 실제 완료 근거로 이동 가능. 새 버전이 생겨도 과거 승인·완료 이력 보존. 산출물 생성만으로 도달·완료 표시 금지 |
| 8 | SUP-01~03·AT-12, K10·U05 | 구현에 참여하지 않은 담당자가 카드·허용 도구만으로 조사·처리 또는 이관 가능. 이미 한 시도와 남은 결정이 유지. 연락 수락과 담당자 확인을 구분 |
| 9 | IMP-04·U16 | 첫 사용자가 가능한 업무 한 개를 접수하고 완료 또는 대기 이유를 이해. 미지원 POS·발주·외부 발송은 실행 가능으로 표시하지 않음 |

순서 1~4가 가장 큰 설계 보완이다. 그중 1·2는 M2/M3의 업무 실행과 함께, 3은 기존 M4 개선 단계에서, 4는 계측을 각 단계에서 시작해 M6 운영 인수에서 확인한다. M4 기능을 M1의 새 선행 조건으로 만들어 현재 구현을 멈출 필요는 없다.

## 세 가지 실제 시연에 적용

### 마진 조사

‘이번 주 마진이 왜 떨어졌는지 알아봐 줘’라는 요청을 받으면 현재 자료와 부족한 자료를 먼저 보여 준다. 자료가 없으면 무엇을 기다리는지와 실제 예약된 다음 확인 시점을 기록한다. 사람이 기존 입력 경로로 자료를 보완하면 같은 업무가 재개되고, 결정론 계산과 출처가 있는 설명이 결과 카드에 붙는다. 품질 검토가 필요한 행은 정상 매출 합계에 들어가지 않는다.

검증 포인트는 동일 자료 재전송의 중복 조사 방지, 연결 오류와 변화 없음의 구분, 앱 종료 후 재개, 근거 있는 결과와 감지 비용의 확인이다. 이미 [PLAN68 §6.1](../plans/PLAN_68_agent_first_manager.md)에 권고된 첫 시연을 강화한다. Invoice 사례를 참고하더라도 OCR 도입을 이 시연의 새 선행으로 넣지 않는다.

### 본사 기준 배포

본사가 매뉴얼을 바꾸면 두 매장의 진행 건과 예외에 대한 영향 목록을 본다. 검토·발행 뒤 매장별 적용 버전, 수신, 수행 결과를 구분한다. 기존 세션은 명시한 keep/switch 정책을 따른다. 한 직원이 예외를 제안해도 전체 본사 기준이 자동 변경되지 않는다.

이는 공유 스킬과 변경 미리보기를 HQ-01~04·AT-03/04에 옮기는 방식이다. 고객별 프롬프트 포크나 새로운 배포 엔진을 만들 필요가 없다.

### 지원사업 지속 관찰

‘우리 가게에 맞는 지원사업을 계속 확인해 줘’라는 책임 아래, 변함없는 공고 조회는 조용히 기록한다. 자격·마감·요구자료가 바뀌면 출처와 기준시각을 붙여 기존 dossier를 재검토하고 필요한 결정만 올린다. 공고 조회 실패를 새 공고가 없다는 뜻으로 표시하지 않는다. 실제 신청·제출은 현재 제외 범위를 유지한다.

일정 전체를 삭제하는 것과 새 확인을 일시 중지하는 것, 이미 생성된 결과의 조회·정정을 구분한다. 변경 알림을 받았다는 사실만으로 신청 준비 완료를 선언하지 않는다.

## 그대로 채택하면 안 되는 부분

| 확인한 문서 조건 | Store OS의 판단 |
|---|---|
| HITL 문서에는 connector의 기본값이 Always allow로 설명되고, ‘다시 묻지 않기’는 해당 도구의 이후 자동 승인을 저장한다. [HITL](https://docs.gumloop.com/core-concepts/human_in_the_loop) | 특정 연락 승인에서 불특정 미래 수신자·내용까지 권한을 넓히지 않는다. 기존 T0/T1/T2 및 정확한 범위·내용·기간 결속을 유지한다. |
| 팀 에이전트는 팀 작업 열람을 기본값으로 설명하며, 복사 권한이 있으면 숨겨진 구성을 포함해 복제할 수 있다. [Agent Access](https://docs.gumloop.com/core-concepts/agent_access) | 설정 가시성과 데이터 접근권을 혼동하지 않는다. 본사 공통 설정, 개인 대화, 매장 자료의 별도 범위를 유지한다. |
| 동시 스킬 수정은 마지막 완료가 덮어쓰며, 비정상 종료 시 변경 저장이 안 될 수 있다고 설명한다. [Skills](https://docs.gumloop.com/core-concepts/skills) | 권한·기준·절차 변경에 그대로 사용하지 않는다. 기존 버전·CAS·불변 이력·철회 검증을 유지한다. |
| Webhook URL 자체가 호출 자격이고 별도 API key 없이 접수한다고 설명한다. [Agent Triggers](https://docs.gumloop.com/core-concepts/agent_triggers) | POS-02의 이벤트 ID·시각·연결 범위 인증을 URL 비밀만으로 대체하지 않는다. |
| Brain의 원천 문서 권한은 지원 원천에 한해 동기화 시 snapshot을 만든다. [Brain](https://docs.gumloop.com/core-concepts/brain) | 원천 ACL 즉시 반영을 보장한다고 읽지 않는다. 우리 현재 권한·철회·파기 요구에 맞는 재검증과 제외 경로가 필요하다. |
| 평가 문서는 대화 transcript를 분석하고, 대화가 다시 완료되면 최신 평가로 교체한다고 설명한다. [Evaluations](https://docs.gumloop.com/core-concepts/evaluations) | 실행 인수의 불변 증거와 평가 버전을 별도로 보존한다. ‘좋은 답변’ 점수로 실제 외부 효과나 완료를 대체하지 않는다. |
| 코드 sandbox와 공유 패키지·workspace를 제공한다. [Sandbox](https://docs.gumloop.com/core-concepts/agent_sandbox_and_secrets) | 현재 PLAN65와 reviewed MCP 경계를 유지한다. 범용 코드·브라우저 실행을 이 조사만으로 제품에 열지 않는다. |

공개 문서만으로 Gumloop의 정확히 한 번 효과, 충돌 시 승인 재검증, 매장별 이탈 후 차단, 국내 데이터 처리 적합성, 실제 처리 지연은 입증되지 않는다. 문서에서 확인하지 못한 보장이 없다고 단정하지도 않는다. 이 영역에서는 Store OS의 현재 계약이 더 명시적이며, 이를 축소할 근거가 없다.

## 공개 설명끼리 어긋나는 세 지점

1. **채널 상태:** Marketing/Sales 페이지는 Teams·Gmail 등을 Coming soon으로 표시하지만 [Teams 공식 문서](https://docs.gumloop.com/core-concepts/agents_teams)와 [Agent Email Inbox 문서](https://docs.gumloop.com/core-concepts/agents_email)는 설정 절차를 제공한다. Email Inbox는 Gmail connector와도 다른 기능이다. 모든 계정에서 제공된다고 단정하지 않고 기능별 확인이 필요하다.
2. **역할 이름:** 솔루션의 Admin·Editor·Viewer 설명과 달리 현재 [Agent Access](https://docs.gumloop.com/core-concepts/agent_access)는 에이전트의 Owner·User 두 역할을 설명한다. 조직 역할·스킬 역할과 에이전트 역할을 합쳐 하나의 RBAC 표로 가져오면 틀린다.
3. **조건부 승인:** [HITL](https://docs.gumloop.com/core-concepts/human_in_the_loop)은 App Rules를 조건부 승인에 연결해 설명하지만, 더 상세한 [App Rules](https://docs.gumloop.com/enterprise-features/app-policies/app-rules)는 block/tag와 사후 검토를 구분한다. `tag`가 실행 전 승인 대기와 같다고 간주하면 안 된다. 실제 지원 action과 API는 제품에서 검증해야 한다.

이 불일치는 페이지 개정 시점이나 기능별 의미 차이일 수 있다. 제품 결함으로 단정하지 않는다. 우리 제안은 Gumloop의 조건부 승인 구현을 전제하지 않고 기존 Store OS 계약을 사용한다.

## 고객 사례가 주는 도입 시사점

Gumloop가 게시한 고객 사례는 사용 방식의 근거로 읽었다. 제공자가 보고한 절감 시간·매출·만족도는 우리 제품의 기대 성과나 검증된 인과 효과로 사용하지 않았다.

- [Samsara](https://www.gumloop.com/blog/how-samsara-streamlines-marketing-and-sales-operations-with-gumloop): 승인된 고객 사례 데이터에서 후보와 이유를 찾고, 해결하지 못한 지원 문제는 사람에게 넘긴다. 제한된 자료 집합과 인계 기준부터 시작하는 참고 사례다.
- [Instacart](https://www.gumloop.com/blog/how-instacart-automated-high-value-outreach-with-gumloop): 높은 가치의 고객군에서 조사·개인화 초안을 만들고 담당자가 검토 후 보낸다. 우리도 자료 준비·초안 생성의 가치를 먼저 측정할 수 있다.
- [Shopify의 사내 도입](https://www.gumloop.com/blog/how-shopify-is-accelerating-ai-adoption-with-gumloop): 파일럿 후 재사용·공유를 확대한 사례다. Shopify 매장 운영 Agent 상품 페이지와는 다른 사례이며 둘을 혼동하지 않는다.
- [Gusto](https://www.gumloop.com/blog/how-gusto-accelerates-gtm-with-gumloop): 코칭·미팅 준비·고객 위험 신호·후속 초안이 현업의 반복 시점에 연결된다. 특정 순간에 필요한 준비물을 주는 방식이 유용하다. 이는 Gusto 내부 GTM 사례이며 고객사의 급여를 자율 처리하는 증거가 아니다.

## 사용 사례 34개 검토 범위

아래는 목록의 고유 상세 링크를 기준으로 한 전수 개요 확인이다. ‘상세’ 16개는 본문의 핵심 기능 설명을 대조했고, ‘개요’ 18개는 제목·설명 수준에서 선별했다. 모든 사례의 로그인 후 실행이나 템플릿 설정을 검증했다는 뜻은 아니다. 우선순위는 SMB 확장을 포함한 판단이며 고객 업종에 따라 바뀐다.

| 사례 | 깊이 | 우리 활용 판단 |
|---|---|---|
| [Meeting Prep](https://www.gumloop.com/use-cases/meeting-prep-agent) | 상세 | 기한·교대 전 브리핑 |
| [Data Agent](https://www.gumloop.com/use-cases/data-agent) | 상세 | 마진 조사 우선 |
| [CRM Agent](https://www.gumloop.com/use-cases/crm-agent) | 상세 | 정체 사건 재판단 패턴 |
| [Content Creation](https://www.gumloop.com/use-cases/content-creation) | 상세 | 콘텐츠·캠페인 기본 목표 |
| [AI Marketing Agent](https://www.gumloop.com/use-cases/ai-marketing-agent) | 상세 | 성장 계획부터 실행 연결 |
| [SEO Automation](https://www.gumloop.com/use-cases/seo-automation) | 개요 | 웹 유입형 업종의 선택 패키지 |
| [SEO Keyword Research](https://www.gumloop.com/use-cases/seo-keyword-research-agent) | 개요 | 검색 유입 성장 후보 |
| [SEO Content Refresh](https://www.gumloop.com/use-cases/seo-content-refresh) | 개요 | 오래된 자료의 재검토 패턴 |
| [SEO Content Brief](https://www.gumloop.com/use-cases/seo-content-brief-generator) | 개요 | 구조화된 작업 준비물 |
| [Internal Linking](https://www.gumloop.com/use-cases/ai-internal-linking-agent) | 개요 | 콘텐츠가 많은 사업의 선택 기능 |
| [SEO Optimization](https://www.gumloop.com/use-cases/ai-seo-optimization-agent) | 개요 | 검색 유입형 업종의 선택 기능 |
| [SERP Analysis](https://www.gumloop.com/use-cases/ai-serp-analysis-agent) | 개요 | 출처 있는 비교 결과물 |
| [SEO Dashboard](https://www.gumloop.com/use-cases/seo-dashboard-generator) | 개요 | 공유 가능한 보고 형식 |
| [Programmatic SEO](https://www.gumloop.com/use-cases/programmatic-seo-agent) | 개요 | 대량 콘텐츠 수요 확인 후 |
| [UTM Builder](https://www.gumloop.com/use-cases/utm-builder-agent) | 개요 | 명명 규칙·구조 검증 패턴 |
| [Marketing Analytics Dashboard](https://www.gumloop.com/use-cases/marketing-analytics-dashboard-generator) | 개요 | 다중 원천·공통 지표 보고 |
| [Brand Monitoring](https://www.gumloop.com/use-cases/ai-brand-monitoring-agent) | 상세 | 리뷰·브랜드 관찰 후속 |
| [Competitor Mention Tracker](https://www.gumloop.com/use-cases/ai-competitor-mention-tracker) | 개요 | 변화 감지·분류 후속 |
| [Web Scraping](https://www.gumloop.com/use-cases/ai-web-scraping-agent) | 개요 | 근거 수집 패턴만 참고 |
| [Social Media](https://www.gumloop.com/use-cases/ai-social-media-agent) | 상세 | 계정 성과에서 콘텐츠 일정 |
| [Ad Campaign Management](https://www.gumloop.com/use-cases/ad-campaign-management) | 상세 | 관찰·보고 주기 분리 |
| [Competitor Analysis](https://www.gumloop.com/use-cases/competitor-analysis) | 상세 | 감지→조사→결과 갱신 |
| [Salesforce](https://www.gumloop.com/use-cases/ai-salesforce-agent) | 개요 | 영업 데이터 연동 방식 참고 |
| [Sales Dashboard](https://www.gumloop.com/use-cases/sales-dashboard-generator) | 개요 | 본사 보고 형식 참고 |
| [Gong](https://www.gumloop.com/use-cases/ai-gong-agent) | 상세 | 고객 약속·후속 작업 연결 |
| [Lead Generation](https://www.gumloop.com/use-cases/lead-generation-agent) | 개요 | B2B 고객 확보 확장 |
| [LinkedIn Automation](https://www.gumloop.com/use-cases/linkedin-automation-agent) | 개요 | B2B 영업 업종의 선택 채널 |
| [Lead Qualification](https://www.gumloop.com/use-cases/lead-qualification-agent) | 상세 | 문의 분류·담당 배정·누락 감시 |
| [Call Analysis](https://www.gumloop.com/use-cases/call-analysis-agent) | 개요 | 반복 이견·불만 분석 후보 |
| [Google Sheets](https://www.gumloop.com/use-cases/google-sheets-agent) | 상세 | import preview·변경 검토 |
| [Invoice Processor](https://www.gumloop.com/use-cases/ai-invoice-processing-agent) | 상세 | 추출·검증·예외·대사 |
| [Chief of Staff](https://www.gumloop.com/use-cases/chief-of-staff-agent) | 상세 | 다중 요청·우선순위·근거 |
| [Support Agent](https://www.gumloop.com/use-cases/support-agent) | 상세 | 운영지원·반복 문제·인계 |
| [Shopify](https://www.gumloop.com/use-cases/shopify) | 상세 | 공통 절차+가게별 설정 |

## 조사 한계와 변경 범위

공식 문서는 실제 제공자가 밝힌 기능 계약의 근거이고, 마케팅 화면은 제품 방향의 근거다. 어느 쪽도 장애 주입·실제 권한 회수·부하 시험의 대체 증거가 아니다. 역할·채널·규칙 동작의 공개 설명 차이는 위에 남겼다. 가격·인증 적합성·운영 SLA·절감률을 검증하거나 권고하지 않았다.

이 조사에서는 위 로컬 파일과 계획을 읽고 외부 자료를 조회했다. 제품 코드·설정·의존성·계획 상태·외부 계정은 변경하지 않았으며, 제품 테스트도 실행하지 않았다. 새 산출물은 이 조사 메모 한 파일이다. 계획에 반영할 때는 현재 진행 중인 변경과 최신 대장을 다시 대조해야 한다.
