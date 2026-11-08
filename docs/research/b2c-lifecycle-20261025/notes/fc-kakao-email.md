# 카카오 로그인으로 점주 이메일을 받을 수 있는가

작성일: 2026-10-25. 상태: 5개 절 모두 완료. 코드·설정 수정, 서버 실행, 로그인, 콘솔 접속은 하지 않았다.
조회 기준: 카카오 문서는 2026-10-25에 developers.kakao.com에서 직접 내려받아 원문 HTML을 확인했다(요약 도구 결과만 믿지 않고 표의 원문 행을 대조했다). 카카오 문서 페이지에는 작성일과 버전 표기가 없다(미확인).

## 절 목록
1. 카카오 `account_email` 동의항목 조건 - 완료
2. 이메일 거부·없음·미인증 시 응답 값 - 완료
3. Supabase Kakao provider의 scope와 이메일 없는 사용자 처리 - 완료
4. 저장소 설정 확인 - 완료
5. 결론 - 완료

---

## 1. 카카오 `account_email` 동의항목 조건

### 확인한 사실
- 동의항목 표의 `카카오계정(이메일) (account_email)` 행은 지원 동의 단계 `[필수, 선택, 이용 중 동의]`의 필요 조건으로 `비즈 앱`과 `테스트 앱`만 적는다. 같은 표의 `이름`, `성별`, `연령대`, `생일`, `전화번호` 행은 필요 조건이 `동의 단계 설정 권한`(추가 기능 신청, 즉 검수로 얻는 권한)과 `테스트 앱`이다. 따라서 이메일은 검수 없이 비즈 앱 전환만으로 설정하는 항목으로 분류된다. 출처: https://developers.kakao.com/docs/ko/kakaologin/utilize (동의항목 > 개인정보 동의항목 표, 원문 HTML에서 행 대조).
- 같은 행의 `중요` 항목은 '이메일 사용 시 주의 사항'(https://developers.kakao.com/docs/ko/kakaologin/common#policy-user-info-email)으로 연결된다. 그 내용은 다음과 같다. 이메일 주소는 함께 제공하는 유효 여부와 인증 여부를 항상 확인하고 사용해야 한다. 유효하지 않은 이메일은 일부 마스킹해서 제공한다(예: `ka***@kakao.com`). 인증되지 않은 이메일은 서비스가 발송한 메일을 수신하지 못할 수 있다. 이메일은 사용자 요청으로 바뀔 수 있으므로 ID나 동일인 판단 기준으로 쓰지 않기를 권장한다.
- 비즈 앱의 정의는 '비즈니스 정보를 등록한 앱'이며, 비즈 앱의 기능으로 '카카오 로그인 동의항목 중 [이메일]을 [필수 동의]로 설정 가능'이 맨 앞에 나온다. 출처: https://developers.kakao.com/docs/ko/app-setting/app (앱 분류, 비즈니스 정보). 기본 앱(별도 권한이 없는 초기 상태)은 이 설정 대상이 아니다.
- 비즈 앱 전환 방법은 두 가지다. (가) `[앱] > [일반] > [비즈니스 정보]`에서 사업자 정보 등록(국내는 사업자등록번호, 해외는 D-U-N-S 번호, 앱 아이콘 등록 필요, 앱 오너만 가능). (나) 사업자등록번호가 없는 개인이나 단체는 `개인 개발자 비즈 앱`으로 전환할 수 있다. 조건은 앱 소유자의 본인인증 완료와 '카카오비즈니스 통합 서비스 약관' 동의다. 개인 개발자 비즈 앱은 사업자 정보가 없어 비즈니스 채널은 연결하지 못한다. 출처: 같은 앱 문서.
- FAQ에는 상충해 보이는 문장이 있다. 'Q. 학생이라 사업자 정보가 없습니다. 개인정보 동의항목 신청은 어떻게 하나요?'에 대해 '카카오로그인은 누구나 사용할 수 있지만, [개인정보 동의항목] 권한 신청은 사업자 정보가 등록된 비즈 앱만 가능합니다. 테스트 앱을 활용해 앱 멤버를 대상으로 개발 및 테스트할 수 있습니다.'라고 답한다. 출처: https://developers.kakao.com/docs/ko/kakaologin/faq. 이 문장은 '추가 기능 신청(검수)이 필요한 항목'을 가리키는 맥락이며, 이메일 행은 검수 대상이 아니다.
- 동의 단계의 정의는 다음과 같다. 필수 동의는 사용자가 동의하지 않으면 카카오 로그인을 완료할 수 없다. 선택 동의는 동의하지 않아도 로그인이 완료되고, 필요한 시점에 '동의항목 추가 동의 요청 API'로 다시 요청할 수 있다. 이용 중 동의는 로그인 동의 화면에서 요청하지 않는다. 출처: utilize 문서(동의 단계).
- 검수 절차가 필요한 항목에 한해 '비즈 앱 전환, 신청 자격 확인(본인인증, 오너·에디터 권한), 비즈니스 정보 심사' 순서로 진행하며 심사에는 영업일 기준 3~5일이 걸린다고 안내한다. 출처: https://developers.kakao.com/docs/ko/kakaologin/prerequisite (개인정보 동의항목 추가 기능 신청). 이메일 행에는 이 절차가 연결되어 있지 않다.
- 테스트 앱은 앱 멤버를 대상으로 개발·테스트하는 용도이며, '실제 서비스에는 원본 앱의 앱 키를 사용해야 한다'고 안내한다. 출처: 앱 문서(테스트 앱). 따라서 점주 대상 운영에는 쓸 수 없다.
- 개인정보 국외이전: 카카오 API로 받은 개인정보를 국외에 보관·처리하려면 이전 국가 등을 고지하고 동의를 받아야 한다. 앱 관리 페이지의 `[카카오 로그인] > [동의항목] > [개인정보 국외이전]`에 등록하면 동의 화면에 필수 동의항목이 추가된다. 출처: common 문서, prerequisite 문서. 이 저장소의 Supabase 리전은 Tokyo(`.env.example` 98줄)이므로 이메일을 Supabase에 저장하면 이 안내가 해당한다.
- `카카오계정으로 수집 후 제공` 옵션: 카카오계정에 등록되지 않은 정보를 동의 화면에서 사용자에게 입력받아 제공한다. 필수 동의 항목에서는 로그인 과정에서 수집하고, 선택·이용 중 동의에서는 로그인 중 수집·제공이 되지 않는다. 설정 불가 항목은 전화번호이며 이메일은 불가 항목에 들어 있지 않다. 출처: utilize 문서(카카오계정으로 수집 후 제공), prerequisite 문서(동의항목 설정창 [B]).

### 판단
- 이메일 수신을 위한 필수 조건은 비즈 앱 전환이다. 검수는 필요 없다고 문서의 표 구조에서 읽힌다. 그러나 이 판단은 문서 해석이며, 실제 콘솔에서 개인 개발자 비즈 앱으로 이메일 [필수 동의]가 설정되는지는 확인하지 못했다(미확인). 콘솔 접속이 허용되지 않았기 때문이다.
- 개인 개발자 비즈 앱의 가능 범위: 사업자 정보가 없어도 본인인증과 약관 동의로 비즈 앱이 된다. 비즈 앱이 되면 이메일을 필수 동의로 설정할 수 있다고 앱 문서가 적는다. 따라서 개인 개발자 앱에서는 '기본 앱 상태로는 불가, 개인 개발자 비즈 앱 전환 후 가능'이 문서상 결론이다. 다만 FAQ의 '사업자 정보가 등록된 비즈 앱만 가능'과 문장이 충돌하므로 콘솔에서 한 번 확인해야 한다.
- 문서 내부에 해석 충돌이 하나 있다. 앱 문서(app-setting/app)는 비즈 앱의 기능으로 '[이메일]을 [필수 동의]로 설정 가능'을 적는데, 이는 비즈 앱이 아닌 앱에서는 선택 동의까지만 가능했던 과거 정책을 암시한다. 반면 동의항목 표(kakaologin/utilize)는 필수·선택·이용 중 동의 전부에 비즈 앱 또는 테스트 앱을 요구한다. 표가 항목별로 더 구체적이고, Supabase 문서(마지막 변경 2026-10-22)도 'only available for apps that are registered as Biz App'이라고 적으므로 표를 따른다. 다만 실제 콘솔에서 비즈 앱이 아닌 앱의 이메일 행이 어떤 상태인지는 확인하지 못했다(미확인).
- 이메일을 [필수 동의]로 두면 이메일 제공에 동의하지 않는 사용자는 로그인 자체를 완료하지 못한다. 가입 전환율과 연락처 확보 중 무엇을 우선할지는 제품 결정이다. [선택 동의]로 두면 로그인은 되지만 이메일이 없는 사용자가 생긴다.

---

## 2. 이메일 거부·없음·미인증 시 응답 값

### 확인한 사실
- 사용자 정보 조회 응답의 이메일 관련 필드(kakao_account 아래, 모두 '필요 동의항목: 카카오계정(이메일)'): `email_needs_agreement`(Boolean, 사용자 동의 시 대표 이메일 제공 가능), `is_email_valid`(Boolean, true는 유효한 이메일, false는 이메일이 다른 카카오계정에 사용돼 만료), `is_email_verified`(Boolean, true는 인증된 이메일, false는 인증되지 않은 이메일), `email`(String, 대표 이메일). 출처: https://developers.kakao.com/docs/ko/kakaologin/rest-api (사용자 정보 조회 > KakaoAccount).
- 이메일 동의가 필요한 사용자의 응답 예제는 `"email_needs_agreement": true` 하나만 담고 `email`, `is_email_valid`, `is_email_verified`는 포함하지 않는다. 동의한 사용자의 예제는 `email_needs_agreement: false`, `is_email_valid: true`, `is_email_verified: true`, `email: ...`을 담는다. 출처: rest-api 문서(응답 예제 'property_keys로 이메일, 프로필 지정 요청').
- FAQ '사용자 정보 조회 API로 필요한 사용자 정보를 제공받지 못했습니다'의 원인 목록: (가) 동의항목을 필수·선택으로 설정하지 않음, (나) 사용자가 동의 화면에서 동의하지 않음(값이 비어 있을 수 있음), (다) 카카오에 정보가 없음. 예를 들어 이메일을 [필수 동의]로 설정했어도 카카오계정에 이메일을 등록하지 않았다면 이메일 값이 제공되지 않는다. (라) '카카오계정으로 수집 후 제공' 옵션이 꺼져 있으면 값이 없는 항목은 빈 값으로 제공된다. (마) 사용자가 거부한 항목은 카카오도 보유하지 않으므로 빈 값으로 반환된다. 출처: faq 문서.
- FAQ '동의 화면에 특정 필수 동의항목이 노출되지 않습니다': 필수 동의로 설정했어도 사용자에게 정보가 없으면 동의 화면에 그 항목이 노출되지 않는다. 이때 '수집 후 제공' 옵션을 설정하면 사용자가 정보를 입력하고 동의하는 단계를 거친다. 출처: faq 문서.
- 유효하지 않은 이메일(`is_email_valid=false`)은 일부 마스킹(`ka***@kakao.com`)해서 제공한다. 미인증 이메일(`is_email_verified=false`)은 메일 수신이 안 될 수 있다. 출처: common 문서(이메일 사용 시 주의 사항).
- OpenID Connect ID 토큰의 `email` 클레임은 '유효한 이메일 값이 있는 경우에만 제공'한다. 출처: rest-api 문서(OIDC: 토큰 발급, ID 토큰 페이로드).
- 문서에 명시되지 않은 것: 이메일이 없는 계정에서 `email_needs_agreement`가 어떤 값으로 오는지, 이메일 미인증 계정이 [필수 동의] 화면에서 막히는지는 문서에 없다(미확인). 거부 시 필드 부재는 응답 예제에서 읽은 것이고 서술 문장은 없다.

### 판단
- 이메일 수신 가능 여부는 사용자별로 다음 다섯 경우로 갈린다. (1) 동의하고 유효·인증된 이메일이 있음: 수신 가능. (2) 동의했지만 `is_email_verified=false`: 값은 오지만 메일이 도달하지 않을 수 있으므로 발송 대상에서 구분해야 한다. (3) `is_email_valid=false`: 마스킹된 값이 오므로 사용할 수 없다. (4) 선택 동의에서 거부: `email_needs_agreement=true`이고 이메일 필드가 없다. (5) 카카오계정에 이메일이 없음: 필수 동의로 설정해도 값이 없을 수 있고, '수집 후 제공'을 켜면 로그인 중에 입력을 받는다.
- 따라서 '카카오가 이메일을 준다'와 '그 이메일로 체험 종료 안내가 도달한다'는 다른 문제다. 저장하는 쪽은 `email`뿐 아니라 `is_email_verified`와 `is_email_valid`도 함께 판단해야 한다.

---

## 3. Supabase Kakao provider의 scope와 이메일 없는 사용자 처리

### 확인한 사실 (소스: supabase/auth master c3348e8f, 커밋 시각 2026-10-21 12:39 UTC, 2026-10-25 조회)
- 기본 scope는 코드에 고정되어 있다. `internal/api/provider/kakao.go` 87~91줄: `oauthScopes := []string{"account_email", "profile_image", "profile_nickname"}`. 93~95줄: 클라이언트가 `scopes` 옵션을 주면 이 목록 뒤에 덧붙인다(`append`). 즉 기본 scope를 빼는 방법이 없다. 출처: https://github.com/supabase/auth/blob/master/internal/api/provider/kakao.go
- 사용자 조회: `/v2/user/me` 응답에서 `kakao_account.email`, `is_email_valid`, `is_email_verified`를 읽는다. `email`이 빈 문자열이 아니면 이메일 1건을 만들고 `Verified = is_email_verified && is_email_valid`로 설정한다(53~61줄). 빈 문자열이면 이메일 목록이 비어 있다. 같은 파일.
- 이메일이 없을 때: `internal/api/external.go` 184~186줄 `if len(userData.Emails) == 0 && !emailOptional { return NewInternalServerError("Error getting user email from external provider") }`. 즉 `email_optional`이 꺼져 있으면 로그인이 거부된다(500 계열 오류). `email_optional`이 켜져 있으면 이메일 없는 사용자가 생성된다(`hasEmails` 판정, 410줄). 설정 키는 `OAuthProviderConfiguration.EmailOptional`(`email_optional`)이며(`internal/conf/configuration.go` 73줄), 환경변수로는 `GOTRUE_EXTERNAL_KAKAO_EMAIL_OPTIONAL` 형태다(`split_words` 규칙에서 유추, 미확인).
- 이메일은 있으나 미인증인 신규 가입: `external.go` 410~455줄(신규 사용자 분기, 오류 문구는 443줄·451줄). 신규 사용자이고 후보 이메일이 `Verified=false`이며 `Mailer.AllowUnverifiedEmailSignIns`(기본 false, `configuration.go` 674줄)가 꺼져 있으면, Supabase가 해당 이메일로 확인 메일을 보내고 `provider_email_needs_verification`(422) 오류로 로그인을 막는다. 즉 카카오 `is_email_verified=false` 또는 `is_email_valid=false`인 신규 점주는 Supabase 단계에서 가입이 거부된다.
- 문서: https://supabase.com/docs/guides/auth/social-login/auth-kakao (원본 `apps/docs/content/guides/auth/social-sign-in/auth-kakao.mdx`, 마지막 변경 커밋 70fe3de0, 2026-10-22). 내용: 카카오 콘솔 동의항목에 `account_email (optional)`, `profile_image`, `profile_nickname`을 설정한다. 'If you don't need an email address (or `account_email` isn't available for your app), you can omit `account_email` and enable **Allow users without an email** in the Supabase Kakao provider settings.' 그리고 노트로 'account_email consent item is only available for apps that are registered as "Biz App"'. 문서는 기본 scope 목록을 적지 않는다.
- 설정 키: 대시보드 이름은 'Allow users without an email'이고, Supabase CLI 쪽 키는 `email_optional`이다(`supabase/cli` `apps/cli-go/pkg/config/auth.go` 368줄, 카카오 매핑 1311줄·1535줄 `ExternalKakaoEmailOptional`). CLI 템플릿 주석: 'it will allow the user to successfully authenticate when the provider does not return an email address.'
- 문서와 코드의 불일치(핵심): 문서는 비즈 앱이 아니면 `account_email`을 생략하라고 안내하지만, 코드는 항상 `account_email`을 요청한다. 비즈 앱이 아닌 앱에서는 카카오가 인가 요청 단계에서 `KOE205 invalid_scope`(앱에 설정하지 않은 동의항목 포함)로 거부하므로 사용자는 동의 화면에도 도달하지 못한다. 카카오 오류표의 KOE205 정의 출처: https://developers.kakao.com/docs/ko/kakaologin/trouble-shooting. 이 불일치는 supabase/auth 이슈 #2574(2026-06-12, open)와 수정 PR #2579(2026-06-16, open, 미병합, mergeable_state blocked, 2026-10-25 조회)에 보고되어 있다. 이전 시도 PR #2397(기본 scope에서 제거)은 하위 호환 우려로 2026-02-26에 닫혔다. 출처: https://github.com/supabase/auth/issues/2574, https://github.com/supabase/auth/pull/2579, https://github.com/supabase/auth/pull/2397. (이슈·PR 본문은 토론 자료이며 공식 문서가 아니다. 단, 소스 동작은 위 kakao.go로 직접 확인했다.) PR #2579에는 2026-10-23에 'Kakao Developers 소속'이라고 밝힌 사용자(honuuk)가 같은 내용(account_email은 비즈 앱 전용, 개인 개발자도 본인인증으로 비즈 앱 전환 가능, KOE205)을 확인하는 댓글을 남겼다. 신원은 확인하지 못했다(참고용).
- 호스팅된 Supabase(이 저장소는 Tokyo 리전 호스팅 사용)가 master와 같은 코드를 쓰는지는 확인하지 못했다(미확인). 다만 이슈 #2574가 2026-06에 열려 있고 PR이 병합되지 않았으므로 현재도 `account_email` 고정 요청일 가능성이 높다.

### 판단
- 이 저장소의 카카오 로그인이 한 번이라도 정상 동작했다면, 카카오 앱에서 `account_email` 동의항목이 이미 설정되어 있다는 뜻이다. Supabase가 항상 `account_email`을 요청하기 때문이다. 반대로 카카오 로그인이 KOE205로 실패한다면 비즈 앱 전환이 선행되지 않은 상태다. 어느 쪽인지는 카카오 콘솔과 실제 로그인 기록을 보지 않고는 알 수 없다(미확인).
- Supabase 경로를 유지하는 한 이메일 없는 카카오 사용자를 수용하는 방법은 둘뿐이다. (가) 카카오 앱을 비즈 앱으로 두고 `account_email`을 선택 동의로 설정한 뒤, Supabase에서 'Allow users without an email'을 켠다. 이때 동의를 거부한 사용자는 이메일 없는 계정으로 생성된다. (나) 'Allow users without an email'을 끈 채 `account_email`을 필수 동의로 설정한다. 이때 거부 사용자는 카카오 단계에서 로그인이 중단되므로 Supabase까지 오지 않는다.
- (가)와 (나)에서 공통으로 남는 문제가 있다. 카카오계정에 이메일이 없거나 이메일이 미인증·무효인 경우다. 필수 동의에 '카카오계정으로 수집 후 제공'을 함께 켜면 이메일이 없는 계정은 카카오 로그인 중에 이메일을 입력하게 된다. 그래도 미인증 이메일이 오면 Supabase가 신규 가입을 422로 막는다(`AllowUnverifiedEmailSignIns` 기본 꺼짐). 이 영향은 카카오 계정의 이메일 미인증 비율에 비례하며, 그 비율은 문서에 없다(미확인).
- 비즈 앱 없이 가려는 경우의 우회로로 Supabase의 Custom OAuth/OIDC provider가 있다. 문서에 따르면 provider ID는 `custom:`으로 시작하고, `scopes` 배열로 scope를 직접 정하며, `email_optional`을 `true`로 주면 이메일 없는 로그인을 허용한다(무료 플랜 최대 3개). 출처: https://supabase.com/docs/guides/auth/custom-oauth-providers (날짜·버전 표기 없음, Kakao 예시는 없음). 카카오 OIDC를 이 방식으로 붙이는 절차는 이번에 확인하지 않았다(미검증). 이 방식에서는 `account_email`을 요청하지 않으므로 이메일은 오지 않고, 매장 등록 화면에서 직접 받아야 한다.
- 이 저장소의 `web/lib/oauth-providers.ts` 4~12줄, 24~48줄 주석도 네이버를 같은 Custom OIDC로 붙여야 한다고 적고 있고, 시작 경로(버튼)는 아직 없다.

---

## 4. 저장소 설정 확인

대상: `C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저` (브랜치 `codex/plan71-handoff-20261017`). 파일 목록은 `git ls-files -z`에서 `archive/` 제외 8,820개를 얻어 검색했다. 읽기 전용이다.

### 확인한 사실
- 카카오 scope·옵션을 지정하는 코드는 없다. `web/components/OAuthButtons.tsx` 48~51줄은 `supabase.auth.signInWithOAuth({ provider, options: { redirectTo: ... } })` 한 번만 호출하며 `scopes`와 `queryParams`를 넘기지 않는다. provider 이름은 `web/lib/oauth-providers.ts` 42줄 `{ id: 'kakao', label: '카카오로 시작하기', mechanism: 'native', supabaseProvider: 'kakao' }`에서 오고, 이 타입(32~39줄)에는 scope 필드가 없다. 따라서 요청 scope는 전부 Supabase 기본값이다(절 3: `account_email`, `profile_image`, `profile_nickname`).
- 버튼 표시 설정: `.env.example` 119~122줄, `web/.env.example` 30~36줄 모두 `NEXT_PUBLIC_OAUTH_PROVIDERS=kakao`. `account_email`, `email_optional`, `EMAIL_OPTIONAL`, `queryParams`, `scopes:` 중 어느 것도 `web/`, `src/`, `scripts/`, `.github/`, `deploy/`, 환경 예시 파일에 없다(grep으로 확인, `infra/terraform`의 `service_account_emails`만 이름이 겹쳤고 무관하다).
- `supabase/config.toml`은 없다(`supabase/` 디렉터리 자체가 없음). Supabase는 호스팅 프로젝트(Tokyo 리전, `.env.example` 98줄)이며 'Allow users without an email' 같은 공급자 옵션은 저장소에 코드로 남아 있지 않다. 따라서 현재 값은 콘솔을 봐야 알 수 있다(미확인).
- 콜백: `web/app/auth/callback/route.ts` 27~29줄은 `error` 쿼리가 있으면 이유와 무관하게 `/login?reason=oauth_denied`로 보낸다. 35줄 `exchangeCodeForSession`, 57줄 `provision(access_token)`으로 `/v1/onboarding/workspaces/provisional`을 호출한다. 이메일을 읽거나 저장하는 줄은 없다. Supabase가 이메일 없음(500)이나 미인증(422)으로 거부해도 사용자에게는 같은 `oauth_denied`로 보인다.
- 웹 신원: `web/lib/auth.ts` 54~64줄은 `claims.sub`, `app_metadata.tenant_id`, `app_metadata.role`만 읽는다. 이메일은 쓰지 않는다.
- 매직링크: `web/components/LoginForm.tsx` 35~41줄은 `signInWithOtp({ email, options: { shouldCreateUser: false } })`이다. 즉 매직링크는 기존 사용자 전용이고 신규 점주는 OAuth(카카오)로만 가입한다. 같은 내용을 `docs/plans/PLAN_63_supabase_exit_to_gcp.md` 281줄, `docs/operations/REMAINING_WORK_20260906.md` 399줄이 적는다.
- 백엔드 인증 코드에 이메일 처리가 없다. `src/infrastructure/auth/supabase_jwt.py`, `identity_platform_jwt.py`, `supabase_directory.py`, `identity_platform_directory.py`, `src/infrastructure/api/auth.py`, `src/application/use_cases/workspace_provisioning.py`에서 `email`을 grep한 결과가 0건이다. `identity_claims.py`가 정의하는 클레임은 `storeos` 네임스페이스 아래 tenant_id, role, store_id뿐이다(35~50줄).
- DB: `src/infrastructure/persistence/migrations/0001_init.sql` 23~31줄 `users` 테이블의 열은 `id, tenant_id, store_id, role, channel_ids jsonb`뿐이다. 마이그레이션 319개 전체에서 `email` 문자열은 `0062_f02_operation_sessions.sql` 220줄(알림 채널 열거형 `'email'`) 한 곳뿐이고, `users`를 바꾸는 `ALTER TABLE`은 찾지 못했다. 제품 SPEC `docs/specs/내가게매니저_제품SPEC_v1.0.md` 934~939줄의 `users`도 같은 구조다. 따라서 점주 이메일을 저장하는 열은 현재 없다.
- 기타 이메일 값: `src/domain/value_objects/tax_invoice.py` 78~82줄의 선택 `email`은 세금계산서 상대방 값이며 로그인 이메일과 무관하다. `src/infrastructure/security/google_oidc.py` 63줄은 내부 스케줄러 서비스 계정 토큰 검증이다. 이메일을 보내는 코드(SMTP, SendGrid, Mailgun, Resend, SES 패턴)는 `src`, `web`, `infra`, `scripts`에서 찾지 못했다. 알림 채널 중 카카오는 `src/domain/services/notification_channel_policy.py` 64줄 `KAKAO_PILOT_TOPICS = frozenset()`로 어느 주제도 열려 있지 않다.
- 저장소의 기존 판단: `docs/plans/PLAN_63_supabase_exit_to_gcp.md` 137줄(Q63-04, 2026-09-03 열림)은 '카카오는 이메일을 필수 동의로 받으려면 비즈 앱 전환과 비즈니스 정보 심사를 요구한다(공식 문서 확인). 사용자가 전환을 보류했으므로 이메일은 선택 동의이고, 거부한 사용자는 이메일 없이 계정이 생긴다'고 적는다. `docs/operations/HANDOFF_20260904_계정교체.md` 35줄은 카카오·네이버 콘솔의 콜백 주소 등록을 '아직 안 했다'고 적고, 같은 문서는 프로덕션이 한 번도 부팅에 성공하지 못했다고 적는다.
- 향후 변경: `.env.example` 90~96줄에 Identity Platform(GCP)이 Supabase Auth를 대체하는 PLAN_63 이관이 설명되어 있다. 이관되면 카카오 연동 방식과 이메일 클레임 경로가 달라진다.

### 판단
- 저장소 코드는 카카오 이메일을 한 번도 받아 쓰지 않는다. 다만 요청 자체는 코드가 아니라 Supabase 기본값으로 이미 나가므로, 저장소만 보고 '이메일을 요청하지 않는다'고 결론 내리면 틀린다.
- 저장소의 Q63-04 전제('비즈 앱 전환 없이 이메일을 선택 동의로 받는다')는 현재 카카오 동의항목 표(선택 동의도 비즈 앱 또는 테스트 앱 필요)와 맞지 않는다. 또한 Supabase가 `account_email`을 항상 요청하므로, 비즈 앱이 아니면 선택 동의 여부와 무관하게 KOE205로 로그인이 시작되지 않는다. 이 전제는 카카오 콘솔에서 이메일 행이 설정 가능한 상태인지 직접 확인하기 전까지 미확인으로 다뤄야 한다.
- 같은 문서가 '필수 동의에 비즈니스 정보 심사가 필요하다'고 적은 부분도 현재 카카오 문서의 표와 다르다. 현재 표는 이메일에 `비즈 앱`만 적고, 비즈니스 정보 심사는 카카오싱크 등 추가 기능의 선행 조건으로 나온다. 개정 시점에 따라 정책이 달랐을 가능성이 있으며 어느 쪽이 맞는지는 콘솔 화면으로 확인해야 한다.

---

## 5. 결론

### (a) 현재 설정으로 이메일을 받을 수 있는가
- 판단: 확정할 수 없고, 받을 수 있는 경로가 열려 있다고도 말하기 어렵다. 이유는 세 가지다. 첫째, Supabase 기본 scope가 항상 `account_email`을 요청하므로 카카오 앱이 비즈 앱이 아니면 로그인이 KOE205로 시작되지 않는다. 둘째, 비즈 앱이면 이메일은 Supabase `auth.users.email`과 액세스 토큰의 `email` 클레임으로 들어오지만(https://supabase.com/docs/guides/auth/jwt-fields, `email`은 항상 존재하는 클레임으로 문서화됨. 이메일 없는 사용자의 값은 문서에 없음, 미확인), 제품 DB에는 저장되지 않는다. 셋째, 카카오 콘솔과 Supabase 대시보드의 현재 설정을 확인할 수 없었고 문서상 프로덕션은 아직 부팅되지 않았으며 카카오 콜백 주소도 등록 전이다.
- 따라서 '카카오 로그인으로 이메일을 받는다'는 계획은 비즈 앱 전환을 전제로 해야 한다. 전제를 충족해도 이메일 없음·미인증·무효 사용자는 남는다.

### (b) 받으려면 바꿔야 할 것
1. 카카오 개발자 콘솔 (사람이 해야 하는 작업)
   - 앱을 비즈 앱으로 전환한다. 사업자등록번호가 있으면 `[앱] > [일반] > [비즈니스 정보]`에서 사업자 정보를 등록한다. 없으면 `개인 개발자 비즈 앱`(앱 소유자 본인인증, 카카오비즈니스 통합 서비스 약관 동의)을 쓴다. 점주 대상 상용 서비스에 개인 개발자 비즈 앱이 허용되는지는 FAQ 문장('사업자 정보가 등록된 비즈 앱만')과 앱 문서가 충돌하므로 콘솔에서 확인한다(미확인).
   - `[카카오 로그인] > [동의항목]`에서 `카카오계정(이메일)`을 [필수 동의]로 설정하고 '카카오계정으로 수집 후 제공'을 켠다. 동의 목적 문구를 입력한다. `profile_nickname`, `profile_image`도 설정한다(Supabase가 함께 요청한다).
   - `[개인정보 국외이전]`을 등록한다. 이메일을 Tokyo 리전 Supabase에 두기 때문이며, 등록하면 동의 화면에 필수 동의항목이 추가된다.
   - Redirect URI에 `https://<project-ref>.supabase.co/auth/v1/callback`을 등록하고(Supabase 문서: App Settings > App > Platform Key > Kakao Login Redirect URI), Client Secret을 활성화한다. Kakao Login 상태를 ON으로 한다.
2. Supabase 대시보드
   - 이메일을 필수 동의로 받으면 'Allow users without an email'은 끈 채로 둔다. 이메일 거부 사용자는 카카오 단계에서 막힌다. 선택 동의로 두면 이 옵션을 켜야 하며, 그러면 이메일 없는 계정이 만들어진다.
   - 미인증 이메일의 신규 가입 거부(422 `provider_email_needs_verification`)는 `AllowUnverifiedEmailSignIns` 기본값 때문이다. 이 옵션을 켜는 것은 계정 탈취 위험이 있으므로 권하지 않는다. 대신 사용자에게 카카오계정 이메일 인증을 안내하는 화면 문구가 필요하다. 이 옵션의 대시보드 노출 여부는 확인하지 못했다(미확인).
3. 코드 (저장소)
   - 요청 단계는 변경이 필요 없다. 이메일을 제품 DB에 두려면 마이그레이션(`users`에 열을 추가하거나 별도 연락처 테이블), 프로비저닝 경로(`/v1/onboarding/workspaces/provisional`)에서 토큰 `email` 클레임을 읽어 저장하는 코드, `email_verified` 구분 저장이 필요하다. 카카오 문서는 이메일이 바뀔 수 있으므로 로그인마다 갱신하기를 권장한다.
   - `web/app/auth/callback/route.ts` 27~29줄은 모든 `error`를 `oauth_denied`로 처리하므로, 이메일 문제로 막힌 사용자에게 원인을 알리려면 `error_code`(`provider_email_needs_verification` 등)를 구분하는 문구가 필요하다.
   - Identity Platform으로 이관하면(PLAN_63) 이 경로 전체가 달라지므로 이관 일정과 함께 결정한다.
4. 비즈 앱 전환을 피하려면: Supabase 기본 카카오 provider는 쓸 수 없다(이슈 #2574, PR #2579 미병합). 대안은 Custom OIDC provider(`email_optional=true`)이며 미검증이다. 이 경우 카카오에서 이메일은 받지 못하므로 아래 (c)가 유일한 수단이 된다.

### (c) 이메일 없는 사용자를 줄일 수 없을 때의 대안
- 매장 등록 화면에서 연락 이메일을 받고 확인 메일로 검증한다. 카카오 이메일이 있고 `is_email_verified=true`이면 미리 채워 확인만 받는다. 저장할 때 출처(카카오/직접 입력)와 검증 여부를 분리해 둔다. 저장소의 PLAN_63 Q63-04도 같은 방향이다.
- 체험 종료 안내를 이메일 한 갈래에 의존하지 않는다. 앱 내 알림과 로그인 시 배너를 병행한다. 카카오 알림톡 채널은 현재 구현이 열려 있지 않다(`KAKAO_PILOT_TOPICS`가 비어 있음).
- 이메일을 보내는 코드가 저장소에 없으므로, 이메일 갈래를 택하면 발송 수단(공급업체, 발신 도메인 인증)도 함께 정해야 한다.
- 이메일 없음·미인증 비율을 줄이는 효과는 문서에 수치가 없다(미확인). 필수 동의와 '수집 후 제공'을 켠 뒤 `is_email_verified` 분포를 로그로 집계해 보완 경로의 필요 규모를 정하는 편이 안전하다.

### 확인하지 못한 것 (요약)
- 카카오 콘솔의 실제 동의항목 설정 상태, 개인 개발자 비즈 앱으로 이메일 필수 동의가 설정되는지.
- 호스팅 Supabase가 master와 같은 `kakao.go`를 쓰는지, 대시보드의 'Allow users without an email' 현재 값.
- 이메일 없는 카카오 계정에서 `email_needs_agreement` 값과 Supabase 토큰 `email` 클레임 값.
- 카카오 문서 페이지의 작성일·버전(표기 없음). 조회일은 2026-10-25다.
- PR #2579의 병합 일정.

### 출처 목록
- https://developers.kakao.com/docs/ko/kakaologin/utilize
- https://developers.kakao.com/docs/ko/kakaologin/prerequisite
- https://developers.kakao.com/docs/ko/kakaologin/rest-api
- https://developers.kakao.com/docs/ko/kakaologin/common
- https://developers.kakao.com/docs/ko/kakaologin/faq
- https://developers.kakao.com/docs/ko/kakaologin/trouble-shooting
- https://developers.kakao.com/docs/ko/app-setting/app
- https://supabase.com/docs/guides/auth/social-login/auth-kakao
- https://supabase.com/docs/guides/auth/custom-oauth-providers
- https://supabase.com/docs/guides/auth/jwt-fields
- https://github.com/supabase/auth/blob/master/internal/api/provider/kakao.go (master c3348e8f, 2026-10-21)
- https://github.com/supabase/auth/blob/master/internal/api/external.go
- https://github.com/supabase/auth/blob/master/internal/conf/configuration.go
- https://github.com/supabase/auth/issues/2574, https://github.com/supabase/auth/pull/2579, https://github.com/supabase/auth/pull/2397
- https://github.com/supabase/cli (`apps/cli-go/pkg/config/auth.go`, `templates/config.toml`)
- https://github.com/supabase/supabase (`apps/docs/content/guides/auth/social-sign-in/auth-kakao.mdx`, 70fe3de0, 2026-10-22)
