# 흐름 l5social 보고서: Google 리뷰 답글 게시 포트(F037)와 Meta 게시 포트(F039) 계약

작업 트리: C:/Users/aquap/.codex/worktrees/p71-l5social / DB: storeos_p71_l5social / migration 배정: 0267~0268 (사용하지 않음)
환경 스크립트: scratchpad/l5social-env.sh
상태: 구현과 검증 완료. 새 표와 새 라우트가 없어 PG 시험, 생성 타입, 등록부 갱신은 해당 없음. 남은 일은 '미완료·위험' 절을 따른다.

## 목표
승인 대기 중인 외부 게시 기능(Google 리뷰 답글, Instagram·Facebook 게시)의 계약을 먼저 닫는다. 실제 공급자 호출, OAuth 앱 등록, 실 토큰 저장은 하지 않는다.
- 도메인 포트와 DTO: (a) Google 리뷰 답글 포트(게시, 수정, 삭제, 영수증), (b) OAuth 토큰 보관·회수 포트(불투명 `cred://` 참조만), (c) Meta 공통 게시 포트(게시, 공급자 예약, 취소, 영수증). 내부 예약과 공급자 예약과 실제 게시를 구분하는 상태 값을 계약에 둔다.
- 규칙을 시험으로 고정: 점주가 승인한 본문 버전만 나감, 승인 뒤 본문이 바뀌면 재승인, 같은 승인으로 두 번 게시 안 함, 결과 불명확하면 '확인 필요'로 남고 자동 재게시 안 함, 연결 해제나 토큰 회수 시 게시 안 함.
- 고정 응답 대역 어댑터와 그 위의 use case.
- `/settings/connections`에서 Google·Meta 승인 대기와 '직접 게시' 대체 경로 안내를 확인하고, 없어서 최소 범위로 보완.

## 설계 결정
### 1. 구조 (모듈 6개, 공용 파일 변경 없음)
| 층 | 파일 | 내용 |
|---|---|---|
| 포트·DTO | `src/domain/interfaces/ports/channel_publishing.py` (새 모듈. `ports/__init__.py`는 건드리지 않음) | 상태·채널·결과 어휘, `ProviderPublishRequest/WithdrawRequest/Receipt`, `TokenGrant`, `ChannelConnection`, 포트 7개(`GoogleReviewReplyPort`, `MetaPublishingPort`, `ChannelTokenVaultPort`, `PublishingConnectionPort`, `ContentSourcePort`, `PublicationLedgerPort`) |
| 규칙 | `src/domain/entities/channel_publication.py` | 본문 버전과 해시, 승인 범위, 게시 상태 전이표, 영수증 해석, 연결·토큰 차단 사유, 도메인 오류 |
| use case | `src/application/use_cases/channel_publishing.py` | `ChannelPublishing`: approve, publish, release_due, cancel, withdraw, resolve_unknown, recover_stale_sending |
| 대역 | `src/infrastructure/drivers/channel_publishing_stub.py` | 고정 응답 어댑터 둘, 메모리 토큰 보관·저장소·연결·본문 원천. 생성 시점에 `APP_ENV=prod` 거부(`onboarding_mock.py` 선례) |

### 2. 규칙 (모두 공급자 포트를 부르기 전에 use case에서 끝난다)
- **승인 범위**: 승인은 (테넌트, 매장, 채널, 콘텐츠, 본문 번호, 본문 해시) 전부를 묶는다. 한 가지라도 다르면 덮지 못한다. 본문 번호까지 묶어서, 고쳤다가 처음 문장으로 되돌린 경우도 새 버전으로 다시 승인하게 한다. 승인을 기록할 때(`approve`)도 점주가 화면에서 본 번호와 해시가 지금 본문과 같아야 한다(본 적 없는 본문 승인 방지).
- **멱등**: 키는 `publish:<approval_ref>`. 같은 승인으로 이미 기록이 있으면 상태가 무엇이든 그 기록을 그대로 돌려주고 공급자를 부르지 않는다(`replayed=True`). 동시 두 요청은 저장소의 `insert_publication`(키 충돌 시 기존 기록과 False)에서 한쪽만 보낸다.
- **결과 불명확 -> `needs_check`**: 공급자 호출 예외(타임아웃, 연결 끊김, 임의 예외), `unknown` 영수증, 영수증이 보낸 본문 해시나 `client_token`을 되돌리지 못함, 공급자 쪽 번호 없음, 예약 요청에 게시 영수증(또는 반대)이면 전부 `needs_check`. 이 상태에서 `sending`으로 가는 전이가 없고, 같은 승인의 재호출은 기록을 돌려줄 뿐이다. 같은 콘텐츠에 확인 안 된 이전 게시가 있으면 새 승인으로도 게시하지 않는다(`PreviousOutcomeUnresolved`). `needs_check`를 벗어나는 길은 점주가 플랫폼에서 직접 확인한 결과 기록(`resolve_unknown`, 공급자를 부르지 않음) 하나다. 보낸 뒤 기록하기 전에 죽어 `sending`에 멈춘 건은 `recover_stale_sending`이 `needs_check`로 옮긴다(다시 보내지 않음).
- **요청이 나가지 않았음이 확실할 때만** 어댑터가 `ProviderNotReached`를 내고, 상태는 `rejected`(사유 `not_sent`)다. 같은 승인으로 재시도하지 않는다(새 승인 필요).
- **연결·토큰**: 연결이 없거나 `pending/error/revoked`이면 `not_connected`/`connection_<상태>`. 토큰 기록이 없거나 회수/만료/채널 권한 범위 부족이면 `token_missing/token_revoked/token_expired/scope_missing`. 연결이 `active`여도 토큰이 회수되었으면 막는다. 막힌 요청은 기록을 남기지 않으므로 재연결 뒤 같은 승인으로 다시 시도할 수 있다. 권한 범위 이름은 공급자 중립 두 개(`review_reply_write`, `post_publish`)이고 실제 범위 이름과의 대응은 어댑터가 맡는다.
- **세 가지 다른 상태**: `internal_scheduled`(우리 서비스 안의 예약, 공급자에게 간 것 없음), `provider_scheduled`(공급자가 예약 접수 영수증을 줌), `published`(게시 영수증). 앞의 둘은 게시가 아니다(`is_published`는 `published` 하나). 내부 예약은 `release_due`가 나가는 시각에 승인, 본문, 연결, 토큰을 다시 확인하고 하나라도 어긋나면 보내지 않고 `cancelled`(사유 코드 `approval_stale`, `connection_*`, `token_*`)로 닫는다. 공급자 예약(`provider_side=True`)은 Meta 채널만 가능하다.
- **한 콘텐츠에 한 번만**: Meta 게시물은 이미 게시된 콘텐츠에 새 승인으로 다시 게시할 수 없다(`already_published`). Google 답글은 새 버전 승인이면 `update_reply`로 고친다(`operation=update`, `previous_external_ref`). 예약 중인 건이 있으면 새 게시를 막는다(`already_scheduled`).
- **취소·삭제**: 내부 예약 취소는 공급자를 부르지 않는다. 공급자 예약 취소는 `MetaPublishingPort.cancel`을 부르고, 확인되지 않으면 `needs_check`다. Google 답글 삭제(`withdraw`)는 거절되면 `WithdrawRejected`로 알리고 게시 상태는 그대로이며, 불명확하면 `needs_check`다. Meta 게시물 삭제는 이 계약에 없다(`UnsupportedOperation`).
- **역할**: 승인, 게시, 취소, 삭제, 확인 기록은 `owner`와 `hq_admin`만(`PUBLICATION_ROLES`). 나머지는 `PermissionDenied`이고 아무것도 기록하지 않는다.
- **토큰 값 비노출**: 요청과 값 객체에는 `credential_ref`(`cred://`만 허용, 아니면 `InvalidValue`)뿐이다. 토큰 값이나 `*token*/*secret*` 필드가 값 객체에 생기면 센서가 잡는다(공급자 중복 방지 키 `client_token`만 예외).

### 3. 설정 화면
- 연결 화면에는 구글 리뷰 연결 카드(연결 대기 문구)만 있었고, 답글·게시 승인 대기와 직접 게시 안내는 없었으며 Meta는 연결 종류 자체가 없다(L2의 `ConnectorKind`는 `pos`, `review`).
- 그래서 연결 목록 상태와 무관하게 항상 보이는 안내 구획 `PublishingChannelsNotice`를 추가했다. 구글 리뷰 답글, 인스타그램 게시물, 페이스북 게시물 세 줄 모두 '승인 대기 중' 배지, 기다리는 것(구글 사업 프로필 접근 승인, Meta 앱 심사), '이 서비스가 대신 올리지 않습니다', '초안을 확인한 뒤 ○○에서 직접 게시해 주세요'를 적는다. 리뷰를 받는 연결이 '사용 중'이어도 답글 게시는 별도 승인이 필요하다는 한 줄을 붙였다.
- 안내만 한다(버튼, 입력 칸, 링크 없음). 이 표는 서버가 증명한 사실이 아니라 제품 상태 선언이며, 승인 뒤 서버 값으로 바꾼다고 `web/lib/publishing-channels.ts` 머리말에 적었다. 기존 시험의 금지 문구('연결됨', '미연결', '정상 연결')를 새 문구도 쓰지 않는다.

### 4. 하지 않은 것과 근거
- HTTP 라우트, BFF, 영속 저장소, 작업 실행기에 연결하지 않았다. 공급자 승인 전에 대역이 '게시됨'을 기록하는 길이 열리면 점주가 올라가지 않은 글을 올라갔다고 믿는다. 이 사유로 `test_declared_surface_has_a_runtime_path.py`의 `_UNWIRED_USE_CASES`에 ③(게이트) 항목으로 등재했다(센서가 요구한 조치이며, 사유는 '공급자 승인 대기').
- 새 표와 migration이 없다(0267~0268 미사용). 저장소는 포트와 메모리 구현만 있다.

## 변경 파일
신규(백엔드)
- `src/domain/interfaces/ports/channel_publishing.py`
- `src/domain/entities/channel_publication.py`
- `src/application/use_cases/channel_publishing.py`
- `src/infrastructure/drivers/channel_publishing_stub.py`
신규(시험)
- `test/unit/domain/test_channel_publication.py` (53)
- `test/unit/application/test_channel_publishing.py` (93)
- `test/unit/drivers/test_channel_publishing_stub.py` (21)
- `test/harness/test_channel_publishing_contract.py` (센서 5 + 양성 대조 4 = 9)
신규(웹)
- `web/lib/publishing-channels.ts` (+ `.test.ts`), `web/components/PublishingChannelsNotice.tsx` (+ `.test.tsx`)
수정
- `web/components/ConnectionsBoard.tsx`: import 1줄, 안내 구획 1줄(`<PublishingChannelsNotice />`), 머리말 주석 한 문단
- `web/components/ConnectionsBoard.test.tsx`: `describe('게시 채널 안내 (F037, F039)')` 2개 추가
- `test/harness/test_declared_surface_has_a_runtime_path.py`: `_UNWIRED_USE_CASES`에 `channel_publishing` 1항목(③, 사유 포함)과 머리말 개수 문구 2곳

공용 파일 `ports/__init__.py`, `composition/*.py`, `runtime.py`, `web/lib/api/generated.ts`, 폰트 서브셋은 건드리지 않았다(라우트가 없어 생성 타입은 변하지 않았고, `font-subset.test.ts`는 재생성 없이 통과).

## RED 증거
- 백엔드 (모듈 없음으로 수집 실패): `uv run --frozen --no-sync pytest test/unit/domain/test_channel_publication.py test/unit/application/test_channel_publishing.py test/unit/drivers/test_channel_publishing_stub.py --tb=line` -> EXIT=2, `ModuleNotFoundError: No module named 'src.domain.entities.channel_publication'`, 3 errors during collection (scratchpad/l5social-red1.log).
- 웹 (구현 전): `pnpm exec vitest run lib/publishing-channels.test.ts components/PublishingChannelsNotice.test.tsx components/ConnectionsBoard.test.tsx` -> EXIT=1, 3 files failed, 새 모듈 2개는 import 실패, `ConnectionsBoard.test.tsx`의 새 시험 2개 실패(기존 32개는 통과) (scratchpad/l5social-red-web.log).
- 하네스 센서가 조치를 요구함: 전체 `test/harness` 실행에서 `test_no_new_use_case_is_left_without_a_caller`가 `['channel_publishing']`으로 빨개졌고, `_UNWIRED_USE_CASES` 등재 뒤 통과(아래).
- 변이 확인 19개 전부 KILLED (scratchpad/l5social_mutate.py, 결과 l5social-mutation-final.log). 규칙 하나를 끄면 시험이 빨개진다: 승인 범위 검사 끔, 멱등 재생 끔, 저장소 키 충돌 무시, `approve`의 해시 확인 끔, 역할 확인 끔, 연결 상태 무시, 토큰 회수 무시, 권한 범위 무시, 영수증 해시 되돌림 확인 끔, 호출 예외를 `rejected`로 처리, `is_published`에 내부 예약 포함, `needs_check -> sending` 전이 추가, 내부 예약 방출 때 연결·토큰 재확인 끔, 방출 때 본문 재확인 끔, Meta 중복 게시 허용, 확인 안 된 이전 게시 무시, `cred://` 검사 끔, 저장소 테넌트 필터 끔, 과거 예약 허용. 처음 시도한 변이 하나('release skips gate')는 변이 자체를 잘못 써서 생존으로 나왔고, 올바르게 다시 쓴 뒤 KILLED였다(두 결과 모두 l5social-mutation1.log).
- 센서 양성 대조: 임시 파일 `src/infrastructure/api/_l5_probe.py`에 `MetaPublishingPort` 직접 참조, 대역 import, `publish_instagram` 정의를 심어 센서 3개가 실패함을 확인하고 파일을 지웠다(scratchpad/l5social-sensor-mut.log).

## GREEN 증거
모든 명령은 `source scratchpad/l5social-env.sh`(트리 루트로 이동, UV_PROJECT_ENVIRONMENT, PYTHONUTF8, STOREOS_* DSN 설정) 뒤 실행했다.
- 새 시험: `uv run --frozen --no-sync pytest test/unit/domain/test_channel_publication.py test/unit/application/test_channel_publishing.py test/unit/drivers/test_channel_publishing_stub.py` -> EXIT=0, 167 passed (53 + 93 + 21). 센서 `test/harness/test_channel_publishing_contract.py` -> 9 passed.
- 규칙이 시험으로 고정된 곳 (`test_channel_publishing.py`): 승인한 버전만 그대로 나감(3채널), 승인 뒤 수정/같은 문장 새 번호/되돌림은 `ApprovalStale`이고 공급자 호출 0, 재승인하면 고친 본문이 나감, 같은 승인 재호출은 `replayed`이며 공급자 호출 1회, 동시 충돌에서 호출 0, 불명확 결과 7종(`unknown`, 해시 불일치, 번호 없음, 예상 밖 예약, 타임아웃, 연결 끊김, 임의 예외)이 `needs_check`이고 재호출해도 호출 수 불변, 연결 상태 3종과 연결 없음, 토큰 회수/만료/없음/권한 부족, 내부 예약과 방출 재확인(본문, 연결 2종, 토큰 2종), 공급자 예약, 취소, Google 수정과 삭제, 확인 기록, 역할 3종(store_manager, staff, auditor)이 승인/게시/취소/삭제/확인 기록에서 거절.
- 인접 단위 시험: `pytest test/unit/domain test/unit/application test/unit/drivers test/unit/phase2 test/unit/growth` -> EXIT=0, 2672 passed, 1 xfailed (scratchpad/l5social-unit-wide.log).
- 하네스 선별: `pytest test/harness/test_clean_arch_boundaries.py test/harness/test_domain_import_order.py test/harness/test_no_gateway_bypass.py test/harness/test_bff_backend_path_parity.py test/harness/test_external_effect_registry.py test/harness/test_contract_enum_label_parity.py test/harness/test_web_label_tables_are_registered.py` -> EXIT=0, 208 passed (scratchpad/l5social-harness1.log).
- 하네스 전체: `pytest test/harness` -> 6 failed, 884 passed, 2 skipped (545s, scratchpad/l5social-harness-full.log). 실패 6개 중 1개(`test_declared_surface_has_a_runtime_path.py::test_no_new_use_case_is_left_without_a_caller`)는 내 변경 때문이었고 등재 뒤 같은 파일 21 passed (scratchpad/l5social-declared2.log). 나머지 5개는 `test_memory_citations_resolve.py` 5개이며, 이 트리의 기반 후보(base-m23)에 없는 `src/application/use_cases/manager_instruction_conflicts.py`를 읽으려다 `FileNotFoundError`가 난다. 내 변경과 무관한 기존 실패다(p8c 삭제와 문서 인용의 불일치로 보이며 이 흐름에서 고치지 않음).
- 마지막 통합 실행(코드 확정 뒤): 새 시험 3개 + 센서 + `test_clean_arch_boundaries`, `test_domain_import_order`, `test_no_gateway_bypass`, `test_bff_backend_path_parity`, `test_declared_surface_has_a_runtime_path` -> EXIT=0, 352 passed (scratchpad/l5social-final-py.log).
- 정적 검사: 변경한 Python 9개 `ruff check` 통과, `ruff format --check` 통과(9 files already formatted), 새 소스 4개 `mypy` Success: no issues found (scratchpad/l5social-static-final.log).
- 웹: `pnpm exec vitest run lib/publishing-channels.test.ts components/PublishingChannelsNotice.test.tsx components/ConnectionsBoard.test.tsx` -> EXIT=0, 3 files 44 tests passed. 넓은 회귀 `pnpm exec vitest run lib app/settings components` -> EXIT=0, 271 files 3529 tests passed (scratchpad/l5social-web-wide.log). `pnpm --dir web run typecheck` -> EXIT=0. 변경한 web 파일 6개 `eslint` -> EXIT=0. `lib/font-subset.test.ts` -> 5 passed(재생성 없이).

## 미완료·위험
1. **영속 저장소 없음.** 승인과 게시 기록은 메모리 구현뿐이다. 실제로 연결하려면 PG 어댑터가 필요하다: 승인 표와 게시 표, `(tenant_id, idempotency_key)` UNIQUE, 상태 비교 갱신(`save_publication`의 `expected_state`), RLS 등재, `test/conftest.py`의 `_DB_TABLES`. 배정받은 0267~0268을 쓰지 않았으므로 필요하면 그 번호로 만든다. PG 시험은 이번에 실행하지 않았다(새 표가 없음).
2. **어디에도 연결하지 않았다.** HTTP 라우트, BFF, 작업 실행기, `release_due`와 `recover_stale_sending`을 부르는 주기 작업이 없다. 하네스 등재는 '공급자 승인 대기' 사유다. 연결하는 사람은 등재 항목을 지워야 한다(센서 `test_the_unwired_list_does_not_outlive_the_problem`이 강제).
3. **승인 기록이 레포의 승인 체계와 아직 이어지지 않았다.** 이 계약의 승인은 `PublicationLedgerPort`의 자체 기록이다. AGENTS.md의 '외부 행동은 승인된 outbox와 ToolPolicyGateway를 지난다'를 충족하려면 실제 연결 때 이 승인을 승인 대기열과 outbox 분배에 매핑하고, 에이전트 도구로 노출하면 외부 효과 등록부(`test_external_effect_registry.py`)에 `publish` 분류로 등록해야 한다. 이번 범위(계약과 대역)에서는 하지 않았다.
4. **매장 범위 확인이 use case에 없다.** 테넌트 분리는 저장소 수준(조회가 테넌트로 걸러짐)이고, 소유자가 테넌트 안의 어느 매장 콘텐츠든 승인할 수 있다. 실제 어댑터는 l2conn의 선례(`require_store_in_scope`)처럼 매장 범위를 확인해야 한다.
5. **Meta 연결을 만드는 제품 경로가 없다.** L2의 `ConnectorKind`는 `pos`, `review`이고 `REVIEW_PLATFORMS`는 `google, naver, kakao, baemin`이다. Instagram·Facebook 연결 종류와 그 표(또는 0257 CHECK 확장)는 L2 후속이다. `PublishingConnectionPort`의 실제 구현은 구글은 `review_connections`(`status='active'`)를, Meta는 새 연결 종류를 읽어야 한다. 구글 리뷰 연결이 `active`(수신 중)여도 답글 쓰기 권한이 있다는 뜻이 아니므로, 어댑터는 토큰 권한 범위(`review_reply_write`)를 따로 확인한다(use case가 이미 그렇게 한다).
6. **연결 해제가 토큰을 회수하지 않는다.** L2의 해제는 수신만 멈추고 공급자 권한을 회수하지 않는다(F055). 이 계약은 연결 상태와 토큰 상태를 각각 확인하므로 안전하지만, 해제 시 `ChannelTokenVaultPort.revoke`를 함께 부르는 연결은 만들지 않았다.
7. **공급자 쪽 대사가 없다.** 결과 불명확 건은 점주의 수동 확인(`resolve_unknown`)으로만 풀린다. 공급자에게 '이 `client_token`으로 올라간 글이 있는가'를 묻는 조회 포트는 계약에 없다. 공급자 API가 확정되면 조회를 추가해 자동 대사를 열 수 있다(그래도 자동 재게시는 하지 않는다).
8. **임의로 정한 값이 있다.** 본문 길이 상한(구글 4000, 인스타 2200, 페이스북 5000자)은 서비스 안 상한이며 공급자 상한이 아니다. 권한 범위 이름 두 개, `PUBLICATION_ROLES`(owner, hq_admin), `not_sent`를 `rejected`로 닫고 재시도에 새 승인을 요구하는 정책, Meta 삭제 미지원, 수동 확인 시 공급자 번호 필수는 설계 판단이며 기획 확인이 필요하다.
9. **화면 문구는 임시다.** 안내 구획 제목('답글과 게시물 올리기'), 승인 대기 설명, '직접 게시' 문장은 기획 확인이 필요하다. 승인 상태는 서버 값이 아니라 `web/lib/publishing-channels.ts`의 고정 선언이다. 이 구획은 안내일 뿐이고 초안 화면으로 가는 링크를 넣지 않았다(리뷰 답글 초안 화면이 없다).
10. **실행하지 않은 것.** Playwright 시험(작성하지 않음, `e2e/tests/settings-connections.spec.ts`에 안내 구획 단언을 더하는 일은 통합 담당 몫), 전체 vitest(넓은 회귀 271개 파일만), `pnpm build`, PG 시험 전체, `test/unit/api` 전체. 하네스 전체는 실행했고 위 기존 실패 5건만 남았다.
11. 실제 Google, Meta 호출, OAuth 앱 등록, 실 토큰 저장은 하지 않았다. 외부 발송, 네트워크 설치, git commit/push도 하지 않았다.

## 통합 시 주의
### migration / 공용 파일
- migration 없음. 0267~0268은 비어 있다. 생성 타입(`generated.ts`)과 `api:check`는 라우트가 없어 영향 없음. 폰트 서브셋도 재생성 불필요(`font-subset.test.ts` 통과).
- `src/domain/interfaces/ports/__init__.py`, `src/infrastructure/composition/*.py`, `runtime.py`는 변경하지 않았다. p8c의 `parts.py`/`runtime.py` 변경과 충돌하지 않는다. 포트는 모듈 경로(`src.domain.interfaces.ports.channel_publishing`)로 직접 import한다.
### 겹칠 수 있는 파일 (파일, 변경 구간)
- `test/harness/test_declared_surface_has_a_runtime_path.py`: `_UNWIRED_USE_CASES`의 ③ 구간에 `"channel_publishing"` 항목 추가와 같은 파일 머리말 두 문장('③ 게이트에 막혀 있다(2)', '③2'). 다른 흐름이 같은 사전에 항목을 더하거나 줄이면 병합 충돌이 나지만 의미 충돌은 없다. 다른 흐름이 `channel_publishing`을 배선하면 항목을 지운다.
- `web/components/ConnectionsBoard.tsx`: import 1줄, `notice` 단락 바로 아래 `<PublishingChannelsNotice />` 1줄, 머리말 주석 한 문단. l2conn이 만든 파일이므로 l1import나 후속 L2 수정과 같은 줄이 겹치면 충돌한다. `ConnectionsBoard.test.tsx`는 파일 끝 쪽(좁은 화면 보호 describe 바로 위)에 describe 하나를 추가했다.
### 다른 흐름과의 연결
- 후속 F049(Meta 연결 종류): 새 연결 종류가 생기면 `PUBLISHING_CHANNELS`의 Meta 두 줄을 서버가 내려주는 연결 상태로 바꾸고, `PublishingConnectionPort`의 Meta 구현을 붙인다. 채널 키(`google_review_reply`, `instagram_post`, `facebook_post`)는 백엔드 `PublicationChannel`과 같게 유지한다(웹 시험이 순서와 값을 고정한다).
- F039 초안 버전화(`social_post_versions`, 편집 API): `ContentSourcePort.current`의 실제 구현이 된다. 버전 번호와 `content_hash`(본문, 해시태그, 미디어 참조의 정규 JSON sha256) 계산을 거기서 다시 만들지 말고 `ContentVersion.content_hash`를 쓴다. 그래야 승인 해시가 같은 정의로 계산된다.
- F037 리뷰 답글 초안(`review_replies`)과 고객 사건 초안: 둘 중 어느 쪽이 `content_ref`의 원천인지는 F037 후속에서 정한다. `content_ref`는 불투명 문자열(예 `review_reply:<id>`)이다.
- 실행체 digest 핀을 쓰는 시험/리허설(`test_agent_run_factory_pg` 등)은 이번에 실행하지 않았다. `src/` 파일이 늘었으므로 통합 때 확인이 필요하다.
- `test_memory_citations_resolve.py` 5개 실패는 이 흐름과 무관한 기존 실패이므로, 통합 후에도 남아 있으면 `manager_instruction_conflicts.py` 인용을 정리하는 쪽(p8c)의 문제다.
