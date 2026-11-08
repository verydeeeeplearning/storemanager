# LC-A 진입·가입 (에이전트 보고 요약 + 직접 검증)

W HEAD c87dc5a9 + 미커밋. [V]=내가 직접 코드/화면으로 확인.

## 진입
- `/` 화면 없음. 미인증 → /login. proxy 공개경로: /login, /auth/, /api/test/, /_next/, manifest, /invite/, /api/invitations/start (web/lib/supabase/proxy.ts:21-32). 랜딩·가격·체험 공개 페이지 없음. [V 화면]
- 로그인 왼쪽 패널 = 브랜드, '가게 운영 시스템', H1 '가게 운영의 다음 행동을 한곳에서 관리합니다.', 기능 나열 1줄 (login/page.tsx:34-39). AI/매니저/가격/체험 언급 없음. [V]
- PWA start_url /today (manifest.ts:11)

## 가입
- 신규 가입 = OAuth 뿐. 매직링크 shouldCreateUser:false (LoginForm.tsx:35-41). [V 주석 login/page.tsx]
- OAuth 카탈로그 kakao/naver/google/apple; naver custom-oidc라 버튼 불가 (oauth-providers.ts:41-48,79-86). 표시 목록 NEXT_PUBLIC_OAUTH_PROVIDERS, 비면 버튼 0 (OAuthButtons.tsx:27-29). .env.example:122 = kakao.
- 가입/로그인 구분 없음. 카드 제목 '다시 만나 반가워요' (login/page.tsx:42) [V], '이미 초대받으셨나요? 이메일로 일회용 로그인 링크' (:56) [V]
- 첫 OAuth 콜백에서 POST /v1/onboarding/workspaces/provisional → owner + WORKSPACE_TRIAL (callback/route.ts:57-68, onboarding.py:1683,1756, workspace_provisioning.py:55-65)
- 콜백 성공 시 항상 FIRST_RUN_LANDING=/onboarding/intro (onboarding-bootstrap.ts:30,52) [V]. 재방문 구분 없음 (프로비저닝 멱등, onboarding.py:1912 주석). 매직링크 confirm → /today (confirm/route.ts:19) [V]
- entry-routing.ts: staff→/work, owner/hq/store_manager→점주 셸, 상태 null→/today, PAYMENT_REQUIRED→/onboarding/dday, TRIAL+매장0→/onboarding/intro, else /today
- intro CTA: '기능 둘러보기'(/today), '직원 초대하기'(/settings). 매장 등록 버튼 없음, 뒤로가기 '← 등록 진행'만 (intro/page.tsx:36,66-73) [V 화면]

## 동의
- /consent-terms: 필수3(이용약관, 개인정보, 만14세)+선택1(마케팅), 전체동의 (consent-terms.ts:23-50)
- 승인 문안 없으면 전부 비활성 + 'draft-2026-08-17' 노출 (ConsentTermsForm.tsx:101-105)
- requiresConsent 호출 = app/page.tsx:32, consent-terms/page.tsx:31 뿐 [V grep]. 콜백→/onboarding/intro, confirm→/today 은 게이트 우회. 백엔드 별도 검사 미확인.

## 초대(직원)
- 링크를 점주가 카톡 등으로 전달. /invite/[token] 공개. '로그인하고 합류하기' → 쿠키 15분 → /login (점주와 같은 화면, 초대 맥락 없음)
- 합류폼: 이름, 생년월일, 입사일, 개인정보 동의 (InviteAccept.tsx:106-173) → '/' → 약관 4항목 다시 가능

## auth_not_configured
- '지금은 로그인할 수 없습니다 — 서버에 로그인 설정이 없습니다. 잠시 뒤 다시 열어 보시고, 계속 같으면 담당자에게 알려 주세요.' (login-reason.ts:73-77) [V 화면]. 폼은 그대로 보임.

## 기타 위험
- OAuth 취소 안내가 이메일 링크로 유도 (login-reason.ts:53-57) → 신규는 막다른 길
- 이메일 오류 단일 문구 '잠시 후 다시 시도' (LoginForm.tsx:44)
- unauthorized 문구 '초대한 분에게 접근 권한 확인' 이 점주 가입 실패에도 (login-reason.ts:63-67)
- '업무 이메일', '매직링크 받기' 용어
- e2e: /login·OAuth·초대 구동 spec 없음, e2e/specs/login.md는 계획 스텁
