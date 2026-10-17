# Assessment B — Impeccable 탐지 및 브라우저 검증

- 검토자: `/root/ux_assessment_b`
- 날짜: 2026-10-13
- 작업 트리: `C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저`
- 고정 대상: `web/app/manager/page.tsx`
- slug: `web-app-manager-page-tsx`
- A와 독립적으로 검사했습니다. A 완료 통보를 받은 뒤에만 부모에게 결과를 전달했습니다.
- 제품·시험·설정 코드를 수정하지 않았습니다. 한국어 문장은 korean-plain-writing 기준으로 작성했습니다.

## 확인한 결함

| 우선순위 | 확인한 문제 | 실제 근거 | 최소 수정 위치 |
|---|---|---|---|
| P1 | 긴 정산 참조가 카드의 금액과 근거를 화면 밖으로 밀어냅니다. | 320px, 허용 길이 200자의 정산 URL에서 article 폭은 280px인데 안쪽 h3·p는 636px입니다. main은 clientWidth 320 / scrollWidth 673이며 overflow-x:hidden입니다. 오른쪽 금액과 문구를 읽거나 가로 스크롤로 복구할 수 없습니다. 문서 전체 scrollWidth 검사와 axe는 통과합니다. | `web/components/SettlementWorkspace.tsx:149`·`:150`, `web/components/TaxHandoffWorkspace.module.css:9`, `web/app/globals.css:329`·`:1339`. 정산 카드의 그리드 열에 minmax(0,1fr)를 쓰거나 자식의 min-width:0과 제목의 overflow-wrap:anywhere를 함께 적용합니다. |
| P1 | 직원 출퇴근 조작 바가 모바일 하단 메뉴를 덮습니다. | native 오류 화면에서 .actions는 y=739, 높이73, z-index25이고 직원 탭은 y=755, 높이57입니다. 근태 클릭은 disabled 다시 확인 버튼이 pointer events를 가로채며 실패했습니다. 합성 출근 전 화면에서도 페이지 끝으로 이동하면 오늘·근태·더보기의 중앙을 출근 찍기 버튼이 덮습니다. 키보드 이동은 가능합니다. | `web/app/globals.css:834`, `web/components/StaffToday.tsx:229`·`:265`, `web/components/StaffShell.tsx:55`. 직원 조작 바를 카드 안에 두거나 직원 탭 높이를 피하도록 범위를 좁힙니다. 같은 .actions를 쓰는 매니저 초기 오류·빈 대화 분기(`ManagerConversationSurface.tsx:452`·`:470`)도 수정 영향 범위입니다. |
| P1 / AA | 실제 글자 대비가 AA 기준에 못 미칩니다. | 매니저 사용자 말풍선의 12px 시각 14개: #6b7280 / #fbefe9 = axe 4.28:1, 기존 센서 4.29:1, 기준4.5:1. 승인함 503 오류의 다시 불러오기: #ac5435 / #fee2e2 = 4.22:1. 두 유형 모두 axe color-contrast serious로 확인했습니다. | 시각: `web/app/globals.css:2050`, `web/components/ManagerConversationSurface.tsx:513`. 오류 버튼: `web/app/globals.css:514`·`:1609`. 기존 틴트용 보조색을 쓰고 오류 면의 버튼 색 조합을 따로 정합니다. |
| P2 | 모바일 매니저 헤더에서 부제·역할·매장 범위가 서로 폭을 빼앗습니다. | 320px 기본 헤더124px, 부제77px 폭, 범위51px 폭입니다. 375px의 200% 글자 모의 설정에서는 헤더508px, 부제57px 폭으로 한두 글자씩 세로로 흐릅니다. 캡처에서 확인했습니다. | `web/components/AgentOwnerShell.tsx:100`, `web/app/globals.css:954`·`:2054`. 모바일은 제목/매장과 역할/범위를 별도 행으로 배치합니다. |
| P2 | 승인 항목 선택의 실제 누르는 영역이 작습니다. | 긴 이름·제목이 있는 승인 3행에서 활성 체크박스2개가 모든 폭에서24×24px입니다. 더 큰 클릭용 label이 없습니다. 제품 DESIGN.md의44px 기준에 미달합니다. WCAG2.2의24px 최소 위반으로 과장하지 않았습니다. | `web/components/ApprovalQueue.tsx:638`. 의미를 유지하면서 체크박스 주변에44px 클릭 영역을 만듭니다. |

정산 카드 증거: [긴 참조 캡처](b/settlement-worst-320.png).
직원 메뉴 증거: [출근 전 메뉴 가림](b/staff-happy-nav-occlusion-375.png).
헤더 증거: [200% 글자 설정](b/manager-text200-375.png).

## 실제 Impeccable 실행

명령은 설치된 `C:/Users/aquap/.agents/skills/impeccable/scripts/impeccable.cmd`를 사용했습니다.

`detect --json`에 Manager*.tsx 실제 컴포넌트10개, AgentOwnerShell/AppShell/StaffShell/SettlementWorkspace/ApprovalQueue 5개와 web/app/manager의 scannable7개를 넣었습니다. 총22개로500개 미만입니다. 지정한 web/components/manager 디렉터리는 없어서 실제 flat 컴포넌트로 범위를 맞췄습니다.

- 종료 코드: 0
- CLI JSON: `[]`
- primary/advisory findings: 0 / 0
- CLI rule 이름·위치·오탐: 해당 없음
- ignore.md: 없음
- 결과 파일: [detector JSON](assessment-b-detector-20261013.json)
- 기존 context 실행과 slug 확인은 성공했습니다. PRODUCT.md가 없다는 경고는 기존 구현 검토의 차단 사유가 아니었습니다.

mutable preflight에서 document.title 변경, script 태그 삽입, script 실행 플래그를 모두 확인했습니다. 이후 실제 live-server --background를 실행해 PID67504, 포트8400의 detect.js를 삽입했습니다. 사용자에게 보이는 오버레이를 임의로 만들지 않았습니다.

| 실제 페이지 | 브라우저 탐지 수 | rule |
|---|---:|---|
| /manager | 15 | undersized-ui-text 1, low-contrast 14 |
| /manager/work | 2 | undersized-ui-text 1, flat-type-hierarchy 1 |
| /notifications/approvals | 2 | undersized-ui-text 1, flat-type-hierarchy 1 |
| /settings/settlement | 4 | undersized-ui-text 1, low-contrast 2, first-viewport-column-overflow 1 |
| /work | 2 | side-tab 2 |
| 합계 | 25개 관측 / 5 rule | 같은 공통 요소가 페이지마다 반복된 수치입니다. 고유 제품 결함25개를 뜻하지 않습니다. |

브라우저 콘솔의 전체 rule 기록을 [browser JSON](assessment-b-browser-20261013.json)에 저장했습니다. 마지막 독립 Human 탭에는 실제15개 outline이 생겼고 [오버레이 캡처](b/final-overlay-manager-375.png)를 남겼습니다. 검사 후 탭을 닫았으므로 현재 보이는 오버레이가 있다고 주장하지 않습니다.

오탐·보조 신호를 구분했습니다.

- 10px 브랜드 영문 슬로건의 undersized-ui-text 4건은 작업용 글자라는 분류가 맞지 않습니다. 핵심 조작 실패로 세지 않았습니다.
- 직원 오류 안내의 side-tab 2건은 문구를 동반하는 의도된 경고 테두리입니다. 장식 패턴이라는 이유만으로 결함으로 세지 않았습니다.
- flat-type-hierarchy 2건은 조밀한 업무 화면의 타이포 판단 자료입니다. 자동 차단 사유가 아닙니다.
- 정산의 first-viewport-column-overflow는 입력 양식 때문에 첫 화면이 길다는 신호입니다. 이것만으로 누락이나 clipping을 확정하지 않았습니다.
- 정산 placeholder 2건은 #757575 / #fbfbfc 4.46:1입니다. 실제 label이 따로 있어 우선순위는 낮지만 색 조합은 기준 미달입니다.
- 직원 오류의 비활성 다시 확인 버튼을 기존 readability 센서는2.7:1로 보고했습니다. 비활성 조작의 대비 면제 때문에 axe가 위반으로 세지 않았습니다. 이 수치를 AA 결함으로 세지 않았고, 메뉴 가림은 별도의 pointer 검사로 확정했습니다.
- 기존 focus 센서는 네이티브 날짜 입력 내부 이동2회를 ratio:null로 보고했습니다. 실제 예정 입금일에 키보드 포커스를 다시 둔 결과 :focus-visible=true, 파란 solid2px outline이었습니다. 포커스 누락 결함으로 세지 않았습니다.

## 검증 범위

대표5페이지를 1440×900, 375×812, 320×812로 확인했습니다. baseline15상태, API 경계/큰 글자 상태를 포함해 총36상태와 캡처40개를 저장했습니다.

기본 화면은 합성 DB 사본을 사용하는 실제 Next→로컬 API 경로입니다. 점주와 직원은 서로 다른 브라우저 context를 사용했습니다. 직접 DB를 쓰거나 실제 업무를 접수·승인·출퇴근 처리하지 않았습니다.

| 화면 | 경계 상태 |
|---|---|
| 매니저 | 600자 실제 형식의 한국어 메시지, J, emoji, 한 건, 빈 이력, 503, API100건×10페이지로 총1000건 |
| 맡긴 일 | 현재 합성 DB의 업무·목표 목록, 3개 폭, 키보드, 200% 글자 |
| 승인 | 긴 매장명·제목, proposal/run, 해시 없는 잠긴 항목, 빈 목록, 503, 3개 폭 |
| 직원 | 실제 매장 조회 차단 상태, 기존 계약 형태의 출근 전·긴 업무·짧은 제목·증빙 없는 완료, 배정 매장 없음 |
| 정산 | 기존 settlement fixture, 200자 참조, 긴 원천명, J/emoji, null 예정일, 6개 상태 이름, 한 건, 빈 목록, 503,1000건, 허용 상한 금액 |

검토에 사용한 데이터는 컴포넌트의 기존 client API 경계에만 넣었습니다. 직원의 실제 매장 조회 차단은 최근 정책에 따른 상태이며, 이를 제거하거나 권한 확대를 제안하지 않았습니다.

기존 e2e/fixtures/readable.ts, focus-ring.ts, clipping.ts와 web/lib/contrast.ts를 임시 메모리 모듈로 재사용했습니다. axe-core4.13.0도 이미 설치된 것을 사용했습니다. baseline의1440/320에서10회, 정산 worst와 승인 error에서2회 검사했습니다. 매니저 시각14개와 승인 오류 버튼1개를 제외한 검사에서는 axe violation0이었지만 incomplete 항목은 원본 JSON에 유지했습니다.

모든 baseline의 문서 가로 넘침은0px입니다. 정산 worst의 내부 잘림처럼 문서 scrollWidth만으로 잡히지 않는 실패는 별도로 측정했습니다. 키보드5화면에서88개 포커스 관측을 남겼습니다. 날짜 입력 내부 관측2개를 제외한 링은 최소7.92:1 이상이며, 매니저 skip link가 MAIN#pos-content로 이동했습니다.

200% 검사는 텍스트 노드의 실제 computed font-size를2배로 바꾼 모의 설정입니다. body16→32px를 확인했습니다. 실제 브라우저 메뉴의 zoom이나 실제 기기 설정을 조작했다고 주장하지 않습니다.

### 데이터 경계

| 렌더 값 | 출처와 확인한 한계 |
|---|---|
| 매장명·역할·범위·nav label·상태 | Store context, shell props, 고정 label. 매장명 read model의 길이 제한은 이번 범위에서 확인하지 못했습니다. |
| 메시지 본문·발화자·시각·처리 상태·의도 검토 | ManagerConversationMessageDTO와 view model. 입력600자, BFF2000byte, 이력100×10페이지. 의도/완료 조건은 기존 서버·view 계약을 사용합니다. |
| 업무 제목·상태·갱신 시각·목표 제목/진척 | Manager work/goal view model. 실제 목록을 검토했으며 title 자체의 최종 backend 길이 상한은 미확인입니다. |
| 승인 제목·매장·대상·종류·위험·결정 이름·대기 시각·개수 | ApprovalQueue의 기존 parser와 test fixture. 화면 선택 값과 잠긴 상태를 포함했습니다. |
| 직원 근무 시각·휴게·업무 제목/마감/상태/증빙·목록·점검 문구·파일 | 기존 attendance/daily-status envelope. 점검 내용 입력200자. 이미지 오류·미디어 다운로드는 실행하지 않았습니다. |
| 정산 원천명·참조·통화·금액·날짜·마감·warnings·입금 근거·합계·목록 | settlement.ts: 이름64자, 참조200자, 금액 minor0~10^13, 마감0~11, 통화5개. 예상 입금일 null 가능. 응답 목록의 최대 길이 제한은 parser에서 찾지 못했습니다. |

한국어·짧은 이름·emoji·긴 URL·숫자 상한·선택값·빈 목록·한 건·큰 목록·오류·권한 차단을 검사했습니다. dark mode/RTL은 이 표면의 지원 계약이 확인되지 않아 시험하지 않았습니다. 대표5페이지의 모든 추가 상세·승인 확정·파일 업로드 분기까지 다 검사한 결과는 아닙니다.

## break-ui 결과

| # | 심각도 | 필드 / 값 | 실제 결과 | 수정 |
|---|---|---|---|---|
| 1 | Broken | 정산 source_ref, 허용200자 URL | 제목의 intrinsic 크기가 카드 그리드 열을636px로 늘려 금액과 근거가 잘립니다. | 정산 카드의 shrink·wrap를 함께 수정합니다. 위 P1 위치 참조. |
| 2 | Broken | 직원 근무 상태 failed / not_clocked_in | 고정 actions가 직원 메뉴3개를 덮습니다. | actions를 직원 표면에 맞게 제한합니다. 위 P1 위치 참조. |
| 3 | Ugly | 매니저 부제·role·scope, 모바일/큰 글자 | 매우 좁은 열로 나뉘고 헤더가508px까지 늘어납니다. | 모바일 헤더 행을 분리합니다. |
| 4 | Fragile | 정산 목록1000건 | 실제1000개 article을 만들었습니다. 탐색/렌더 버팀은 확인했지만 페이지 분할이나 가상화가 없습니다. 전체 navigation+측정까지4.1초였으며 프레임 드롭을 계측한 수치는 아닙니다. | 실제 목록 상한과 사용량이 확인된 뒤 페이지 분할을 결정합니다. |

잘 버틴 것: 매니저600자 메시지와 짧은/emoji 메시지, 빈/한 건/1000건 이력의 wrapping, 승인 제목240px 최소 열과 허용된 표 가로 스크롤, 해시 없는 승인 잠금, 정산 빈 상태·503 안내, 날짜/통화/금액 formatting은 실제 화면에서 확인했습니다. 매니저1000건의 navigation+측정은1.5초였습니다.

검토용 회색 Demo/Worst/Empty/One/1000/Error 버튼은 별도 브라우저 탭에만 만들었습니다. One 전환 후 article1개와 URL의data=one을 확인했습니다. 부모의 정리 지시에 따라 context를 닫아 현재 전환 버튼은 실행 중이 아닙니다. 제품·시험·설정 파일에 전환 기능을 넣지 않았습니다.

## 모션 검토

| Before | After | Why |
|---|---|---|
| 기본 버튼 color/background-color/border-color,140ms,ease | 유지 | STANDARDS.md의 hover/color easing·버튼 시간 범위 안입니다. 변위를 추가하지 않습니다. |
| prefers-reduced-motion: reduce | 유지 | 실제 computed transitionDuration이0.14s→0.00001s로 바뀝니다. |
| 반복 status pulse1.2s | 상태 표시로 유지 | source의 transform/opacity만 사용하며 감소된 모션 분기가 있습니다. 조작 애니메이션300ms 예산과 다른 지속 상태 표시입니다. |

**Approve — 검사한 표면의 모션 범위.** 느린 진입·scale(0)·ease-in·레이아웃 속성 애니메이션은 이 범위에서 확인되지 않았습니다. 실제 기기 제스처·GPU 프레임 시간은 측정하지 않았습니다.

## 실행 제한과 정리

- 첫 native browser VM의 dynamic import는 ERR_VM_DYNAMIC_IMPORT_CALLBACK_MISSING으로 실패했습니다. 이미 설치된 모듈을 임시 번들로 준비해 기존 센서를 재사용했습니다.
- native filename 읽기는 W를 allowed roots 밖으로 거절했습니다. 기본 폴더 .web/_verify/assessment-b-20261013에 임시 runtime과 캡처를 만들고 캡처를 W로 복사했습니다. 두 위치의 캡처는 출력 증거입니다.
- 첫 정산 참조203자가200자 계약을 넘어서 응답이 거절됐습니다. 제품 결함으로 세지 않았고200자로 고친 뒤 재검증했습니다.
- live-server는 stop --keep-inject로 종료됐고 PID67504도 남아 있지 않습니다. 원래 제품 HTML에 삽입한 것이 없어서 이 옵션으로 소스 제거 작업을 피했습니다.
- B의 owner/staff context와 마지막 overlay 페이지를 닫았습니다. 부모의 Next/API 서버 수명에는 손대지 않았습니다.
- 임시 runtime/build/detect 소스4개를 삭제했습니다. detector JSON, browser JSON, 보고서와40개 W 캡처를 보존했습니다.
- 최신 PLAN71 인계·AGENTS·critique·break-ui CATALOG·review-animations/STANDARDS를 읽고 적용했습니다. 최신 UI 후보를 검토했으며 기본 폴더 제품 코드로 바꾸지 않았습니다.

실제 기기, 전체 E2E, 화면 밖 업무 실행·외부 연동은 검사하지 않았습니다. 합성 API의 성공 화면은 운영 데이터나 실제 금융 상태를 검증한 근거가 아닙니다.

