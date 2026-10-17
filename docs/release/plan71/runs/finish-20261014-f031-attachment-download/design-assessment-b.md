Method: dual-agent (Assessment B: /root/attachment_design_b · Assessment A: 부모가 별도 실행, 현재 평가 미열람)

# 첨부 원본 자료 — 평가 B

## 범위와 자료

이 검토는 점주가 지원사업 초안에 쓰인 원본을 고르고 내려받는 Operate 화면을 대상으로 합니다. 기준 파일은 `web/components/GrantDossierAttachments.tsx`이며 작업 폴더는 `C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저`입니다.

`DESIGN.md`의 모바일 단일 열, 주요 누름 영역 44px 이상, 확인하지 못한 사실과 다음 행동 표시, 접수·전송·완료 구분 기준을 읽었습니다. `SSOT_제품정의.md`의 점주 모바일·지원사업 맥락과 `PLAN_71`의 F030~F031 범위도 대조했습니다. Impeccable `reference/critique.md`와 `korean-plain-writing`을 적용했습니다.

검토한 캡처는 같은 폴더의 `attachments-1440.png`, `attachments-390.png`, `attachments-320.png`, `attachments-text200-320.png`, `attachments-downloaded-320.png`, `attachments-withdrawn-320.png`입니다. 모두 `view_image`로 확인했으며 큰 글자·내려받기 완료 캡처는 원래 해상도로 다시 확인했습니다. 실제 API/BFF/브라우저 기록은 `browser.json`, `browser-refusal.json`, `browser-db-and-archive.json`을 읽었습니다.

현재 대상의 SHA-256은 `95d37d3db574898f27b30d7b339d399f5f00ac781cb8017ca46e1e91d5fa27e7`입니다. 대상 컴포넌트, `web/app/globals.css`, `web/lib/dossier-attachments.ts`의 현재 바이트는 첫 후보와 r2 manifest에 기록된 바이트와 같습니다. 기존 브라우저 캡처는 생성 폰트 갱신 전 증거입니다. 이 일치만으로 갱신 뒤 글꼴 렌더까지 재검증했다고 표시하지 않습니다.

## 실제 CLI 진단

작업 폴더 W에서 다음 명령을 실제 실행했습니다.

```powershell
& 'C:/Users/aquap/.agents/skills/impeccable/scripts/impeccable.cmd' detect --json 'web/components/GrantDossierAttachments.tsx'
```

엔진은 `impeccable-engine 0.1.11`입니다. 실제 원시 JSON과 종료 결과는 다음과 같습니다.

```json
[]
```

| 항목 | 결과 |
|---|---|
| 실제 detector exit | 0 |
| 발견 수 | 0 |
| 반환된 rule 이름 | 없음 |
| 반환된 파일·줄 위치 | 없음 |
| rule별 수 | 반환된 rule 없음, 총 0 |
| 자동 탐지 오탐 | 0건 |
| target slug | `web-components-grantdossierattachments-tsx` |
| ignore list | `.impeccable/critique/ignore.md` 없음 |

빈 JSON은 이 파일에서 detector가 인식하는 패턴을 찾지 않았다는 뜻입니다. 상태 문구, 동의 의미, 실제 누름 영역, 고정 UI와의 겹침을 모두 통과했다는 뜻은 아닙니다. 파일·줄이 있는 탐지 결과를 임의로 만들지 않았습니다.

## 캡처와 기존 실행 증거의 대조

| 확인 항목 | 캡처·소스에서 확인한 점 | 기존 브라우저 기록 |
|---|---|---|
| 가로 넘침 | 1440·390·320 화면에서 첨부 카드·행·문장이 폭 안에서 줄바꿈됩니다. 큰 글자 캡처도 가로 잘림은 보이지 않습니다. | 세 폭의 `overflow: 0`, 글자 확대의 `overflow: 0` |
| 누름 영역 | 체크박스 자체는 20px입니다. 그러나 전체 행이 native `label`이며 CSS `min-height: var(--touch-min)`과 12px padding을 갖습니다. 토큰은 48px입니다. 버튼도 같은 48px minimum입니다. | `keyboard_selection: true`. 실제 DOM rect·터치·스크린리더의 이번 재측정은 없음 |
| 큰 글자 | 첨부 영역의 긴 문장과 확인 행은 세로로 늘어나며 버튼 글자가 두 줄로 표시됩니다. 행·버튼의 글자가 잘리지는 않습니다. 중복 설명이 선택까지의 거리를 크게 늘립니다. | `elements: 11`, `allFontsDoubled: true`. 첨부 패널 글자만 2배로 조정한 기록이며 전체 앱 200% 확대 인수와 다릅니다. |
| 확인 누락 | 초기 내려받기 버튼이 비활성이고 완료 캡처에는 원본 선택 및 네 확인 항목이 모두 체크되어 있습니다. | `incomplete_confirmation_blocked: true` |
| 실제 내려받기 | 완료 캡처에 원본 내려받기 안내와 직접 접수 안내가 있습니다. | ZIP 파일명 확인, `download_failure: null`; 운영 공급자 호출 0 |
| 철회 뒤 차단 | 철회 캡처는 파일 선택·확인 항목·내려받기 버튼을 숨깁니다. | `status: 403`, `zip: false`, `current_document_withdrawn: true`, `download_ui_hidden: true` |
| 업무 상태·외부 효과 | 내려받기와 직접 접수가 다른 행동임을 안내합니다. | `case_unchanged: true`, `manual_submissions: 0`, archive의 `automatic_submission: false`, `official_form_completed: false`; 모델·도구·운영 공급자 호출 0 |

체크박스의 20px 그림만 보고 누름 영역이 작다고 판정하지 않았습니다. 행 전체가 label인 점과 48px 토큰을 함께 확인했습니다. 반대로 CSS minimum만으로 실제 기기의 접근성 전체를 통과했다고 판정하지 않았습니다.

## B에서 관측한 문제

### B-01 · P2 · 철회 상태를 진행 중으로 읽게 하는 문구

`attachments-withdrawn-320.png`는 원본과 내려받기 버튼이 사라진 상태인데 “원본 자료를 확인하는 중입니다.”라고 표시합니다. 기존 `browser-refusal.json`은 현재 원본 철회와 403 차단을 확인했습니다. 사용자는 처리를 기다리면 원본이 다시 나타날 것으로 읽을 수 있습니다. 화면은 다음 확인 버튼을 제공하지만 기다림과 현재 사용 불가를 구분하지 않습니다.

관련 위치는 `GrantDossierAttachments.tsx:45`의 로딩 문구와 `:46`의 서버 `view.message` 표시입니다. 진행 중 문구는 실제 loading일 때만 쓰고, 원본을 제공할 수 없는 조회 결과는 “현재 이 원본을 내려받을 수 없습니다. 원본 목록을 다시 확인해 주세요.”처럼 현재 가용성과 다음 행동을 표시하는 것이 좋습니다. 개인정보·권한 상세를 불필요하게 노출하지 않아도 구분할 수 있습니다. 제안 명령은 `impeccable clarify`입니다.

### B-02 · P2 · 같은 주의를 두 번 읽어야 선택에 도달합니다

초기 1440·390·320 캡처와 큰 글자 캡처에서 “공고의 필수 서류와 신청 서식은 원문에서 확인해야 합니다.”가 고정 설명과 바로 다음 메시지에 반복됩니다. 이 반복은 큰 글자 화면에서 원본 선택을 화면 아래로 밀며, 새 상태 정보가 있는지 다시 읽게 합니다.

관련 위치는 `GrantDossierAttachments.tsx:44`와 `:46`입니다. 초안 근거 원본과 공식 신청 서식의 구분은 한 번 분명하게 유지하고, 그 다음 메시지는 현재 원본 가용성이나 필요한 행동만 알려주는 것이 좋습니다. 네 확인 항목 자체를 삭제하라는 제안은 아닙니다. 제안 명령은 `impeccable distill`입니다.

### B-03 · P2 확인 필요 · 고정 매니저 버튼·하단 메뉴가 첨부 내용을 덮는 순간

320 캡처의 “원본 목록 다시 확인”, 완료 캡처의 성공 문구와 다시 확인 버튼, 큰 글자 캡처의 첫 원본 행에 고정 매니저 버튼·하단 메뉴가 겹쳐 있습니다. 1440 캡처에서도 매니저 버튼이 내려받기 버튼의 오른쪽 부분을 덮습니다. 가로 넘침 0과 별개의 문제입니다.

이는 제공된 전체 페이지 캡처에서 실제로 보이는 겹침입니다. 다만 이번 lane에서 viewport·scroll 위치별 hit test를 하지 않았으므로 “내려받기가 불가능하다”거나 “스크롤해도 읽을 수 없다”는 결론은 내리지 않습니다. 확인 위치는 `GrantDossierAttachments.tsx:58~60`의 상태·버튼 영역과 바깥 셸의 고정 UI입니다. 실제 작은 높이 viewport에서 성공 문구·각 버튼을 충분히 드러내고 누를 수 있는지 재확인이 필요합니다. 재현되면 매니저 진입의 위치·크기와 콘텐츠 하단 여유를 조정하는 것이 좋습니다. 제안 명령은 `impeccable adapt`입니다.

B 범위에서 P0 또는 P1로 확정할 문제는 관측하지 않았습니다. 이 판단은 평가 A의 휴리스틱 점수나 전체 제품 출시 판정을 대신하지 않습니다.

## 라이브·오버레이·정리 범위

이번 검토에는 브라우저 자동화 도구가 노출되어 있지만, 부모가 기록한 실제 QA 서버는 이미 종료됐고 현재 full87542의 소스·시험·캐시를 고정해야 합니다. 새 Next 서버, PG 시험, 기존 W 캐시 변경을 금지한 조건을 지켰습니다. 따라서 이번 B에서는 새 탭의 라이브 탐색, mutable injection preflight, detector script 주입, live console 검사, 화면의 탐지 overlay 표시를 실행하지 않았습니다. 사용자에게 보이는 overlay가 있다고 주장하지 않습니다.

fallback은 위 여섯 캡처의 직접 검사와 기존 실제 API/BFF/ZIP·철회·DB 기록 대조입니다. 이전 브라우저 실행은 실제 기능 증거이며 이번 독립 B가 직접 실행한 브라우저 검증과 구분했습니다. 이번 lane은 서버·live-server·브라우저 탭을 새로 만들지 않았으므로 정리할 서버·탭이 없습니다. 이전 QA 종료는 부모의 인계 조건이며 여기서 프로세스나 listener를 새로 검사해 종료를 재인증하지 않았습니다.

이번 lane은 이 평가 B 문서만 작성했습니다. 코드·시험·TESTING·PG·Next 캐시를 수정하지 않았고 detector용 임시 파일도 만들지 않았습니다. 합성 캡처 기반 대조만으로 실제 휴대폰·터치·스크린리더·전체 앱 큰 글자·키보드·overlay까지 확인했다고 표시하지 않습니다.

## 독립성 기록

현재 평가 A와 코드·구조 검토 본문은 읽지 않았습니다. 기존 브라우저 범위를 확인하려고 첫 후보 `validation.json`을 읽는 과정에서 `reviews`의 `APPROVE/CLEAR` 상태 메타가 함께 노출됐습니다. 해당 요약을 B의 판단 근거로 사용하지 않았습니다. 이 노출을 완전 미열람으로 기록하지 않습니다. 현재 평가 A에는 접근하지 않았으며 B의 결과·detector 내용은 A 완료 전 부모에게 전달하지 않습니다.

Questions skipped: 평가 B는 독립 증거 lane입니다. 사용자 질문, 휴리스틱 채점, 종합 보고서와 저장·trend 단계는 부모가 두 평가를 합친 뒤 처리합니다.

