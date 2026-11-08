> 2026-10-29 정리: 종료 고객과 폐쇄 환경의 식별정보를 제거했습니다. 아래 내용은 작성 당시의 기록입니다.

# PLAN_66 완료 판정 정정 이후 보강

전체 목표는 PLAN_66의 45개 작업과 8개 출시 게이트다. 2026-09-10 감사에서 철회한 17개 완료 표시는 유지한다. 이 기록의 국소 통과 수치로 작업 전체를 완료 처리하지 않는다.

이 보강 묶음 이후 통합한 본사 작성·지원·기존 동의 화면의 결과는 [HQ·지원 검증](hq-support-verification-20260910.md)을 따른다. 아래 7,700 통과를 후속 변경 전체의 회귀 결과로 재사용하지 않는다.

## 실제 수정 및 확인

| 영역 | 보강 | 실행 증거 |
|---|---|---|
| 원가 | 배부 버전 교체·이동·동시 상한, UTC 정규화, 단일 DB snapshot 보고서, 출처 버전/hash, 음수 공헌이익, 운영 입력/보고서 CLI | `cost-operator-linux-final.xml` 30 passed(명령 함수 직접 호출 포함). 이후 실제 파일 실행 결함을 수정하고 `cost-cli-subprocess-green.xml` 4 passed로 PostgreSQL 쓰기·조회·오류까지 subprocess 검증 |
| 배선 | 결제 CLI 이미지 포함, 파기 서비스에 별도 service connection 전달, env 소비자 검사에 신규 파일 포함 | `billing-governance-env-wiring-green.xml` 30 passed. 이후 추가한 원가 CLI 패키징은 위 Linux 묶음에 포함 |
| 결제 정책 | 한국 시간 효력일의 CLI 입력/저장 및 같은 시점 UTC 재전송 | `billing-policy-timezone-red.xml` 1 failed/1 passed → `billing-policy-timezone-green.xml` 2 passed |
| 제품 동의 | 실제 동의 API의 불변 이력 기록, 웹 입력/차단/조회 연결 | 초기 PG 27 passed에 이어 기존 고객 업그레이드/권한 소비자 37 passed, 실제 BFF→HTTP→PG 1 passed, fixture Chromium 10 passed |
| 파기 | 승인 manifest, 실제 삭제/부재 확인, 워커 결과 영수증, 실패 복구, 복원 행 조회 차단 | 초기 77 passed에 이어 집행 접수/보존 경합 62 passed, 부모 요청 범위와 SDK 부재 확인 회귀 88 passed |

JUnit은 `.omx/plan66/`에 있다. 이전 전체 백엔드 7,471 통과 수치는 이 변경 묶음의 증거가 아니다. 이 보강 묶음의 최종 전체 회귀는 아래 **7,700 passed**, 별도 보안 검사는 **845 passed**다. 이후 HQ/지원 후보 코드는 이 검사에 포함하지 않았다.

## 독립 검토에서 추가 발견한 항목

1. 결제 직전 폐점 경합, 오래된 오류 청구에 의한 처리 지연, 동시 정책 등록의 중복 기간. 행동 RED 5건과 KST 기간 재생성 결함을 재현한 뒤 수정했다. `bil-admission-final.xml` **56 passed**이며 실제 수금·환불/credit 인수는 남아 있다.
2. 기존 0117 동의 사건을 가진 고객의 업그레이드와 새 버전 철회 이후 이전 동의 ID를 사용하는 실행 경로를 수정했다. 기존 데이터와 권한 소비자를 포함한 `consent-consumers-final.xml` **37 passed**, 아래 실제 BFF/HTTP/PG 왕복 **1 passed**다.
3. 외부 파기 claim 이후 새 보존 요청이 들어오면 실제 효과와 영수증이 어긋나는 경합을 수정했다. 집행 접수 전 차단과 접수 이후 미확정 효과 표시·결과 영수증 보존을 구분한다. `purge-admission-green.xml` **62 passed**(admission·GOV·OKF·업로드 영향 회귀). 실제 외부 시스템의 인수는 남아 있다.
4. 미동의 상태 `objected`의 웹 표시·철회 버튼을 수정했다. `consent-objected-green.xml` **31 passed**. 웹 전체 회귀에서 찾은 새 창 링크 안내·로딩 접근성·디자인 토큰 오류 5건도 수정했고 관련 `consent-web-gates-green.xml` **65 passed**.

웹 전체 게이트 `repair-verify-web-final.log`는 타입·린트·웹 **2,311 passed / 5 skipped**·mock guard·기존 모바일 **61 passed**·OpenAPI 일치 검사까지 통과했다. 최신 동의 fixture 브라우저 실행 `consent-browser-root-final.xml`은 **10 passed**, 재시도 0이다. 실제 BFF→API→PG 관통 인수와 구별한다.

`repair-web-build.log`의 웹 프로덕션 빌드도 통과했다. `repair-mypy.log`는 설정된 **612개 소스** 타입 검사 통과이며 전체 백엔드 테스트를 대체하지 않는다.

`consent-bff-linux-first.xml` **1 passed**는 실제 Next BFF handler→FastAPI HTTP→PostgreSQL 경로다. 동의를 선행 시드하지 않고 필수 동의 3건·동일 명령 재전송·구버전 CAS 거절·철회·현재 진입 차단을 검증하며 마지막에 PG 사건 4개를 직접 확인한다. 로그인 세션/쿠키 바인딩만 대체하며 fetch는 실제다. 브라우저 실행은 포함하지 않는다.

프로그램 범위 `ruff check src test scripts` 통과, 부모 파기 범위 수정 후 format **1,596 files** 통과, 최종 mypy **612 source files** 통과다. 전체 `pnpm run verify:static`는 별도 미추적 주문앱 문서의 `제거된 고객 자료` E501 **25건**으로 실패했다. 해당 파일은 수정하지 않았으며 전체 명령 통과로 보고하지 않는다.

## 최신 보강 묶음의 전체 회귀

검사 대상은 `storeos-plan66-full-native-20260910`의 동결 후보이며, Python 3.12.13·고정 `uv.lock`·독립 State/KP PostgreSQL을 사용했다. 실제 provider 키가 있는 주변 env 파일은 로드하지 않았다. 실 PG 필수와 실제 BFF→HTTP→PG 검사를 켰다.

| 실행 | 확인한 결과 | 산출물 |
|---|---|---|
| 전체 backend + coverage | **7,700 passed / 39 skipped / 실패 0 / 오류 0 / 경고 10**, 2,113.42초. 커버리지 **89.6%** | `full-backend-native-final.xml`, `full-backend-native-final.log` |
| 별도 `pytest -m security` | **845 passed / skipped 0 / 실패 0 / 오류 0 / 경고 9**, 165.66초 | `security-backend-native.xml`, `security-backend-native.log` |
| 후보 동일성 | 검사 전후 **3,602개 파일 SHA256**, HEAD·refs·branch·index·working/staged diff 일치 | `repair-validated-snapshot/snapshot-manifest.json`, `snapshot-ready.json` |

3,602개 파일의 집계 해시는 `2dc247af31a98f34b167fd8e003098854e1228126fcdc34231fa033659dda7ee`다. HEAD는 `440817a6e8737261938f9e8890ef5fef90c7c167`이며 미커밋 변경까지 포함한 후보이므로 HEAD만으로 재현 후보를 식별하지 않는다. 위 문서를 갱신한 이후의 문서 변경이나 다음 HQ/지원 구현을 이 동일성 주장에 포함하지 않는다.

건너뛴 39건은 실 모델·외부 데이터 원천·Langfuse/Storage 인증이 필요한 37건과 기존 배포 파일을 유지하는 이행 센서 2건이다. 이들을 통과로 집계하지 않는다. 경고는 의존성 deprecation과 Pydantic alias metadata이며 로그를 보존했다.

첫 Linux bind 실행은 환경 이전을 위해 종료했고 `full-backend-linux-aborted.xml`에 **1 failed / 1,427 passed / 35 skipped**를 남겼다. 이후 첫 native 전체 실행은 `full-backend-native.xml`에 **4 failed / 7,684 passed / 39 skipped / 7 errors**를 남겼다. 설정된 DSN을 무시한 마이그레이션 시험, 허용 Langfuse env template의 미추적 상태, SDK fake의 삭제 후 부재 확인 누락, 신규 governance 기본 경로 분류를 수정했다. 이 실패 기록을 삭제하거나 통과 기록으로 덮어쓰지 않았다.

추가로 tenant 전체 파기 요청의 자식 문서 job이 부모의 범위를 잃어 매장별 보존을 놓치는 결함을 수정했다. tenant 전체 요청은 claim·집행 접수·미확정 효과 조회 모두 같은 부모 범위를 사용한다. 매장 B 전용 요청은 매장 A의 보존으로 차단하지 않는 양성 대조도 유지했다. `purge-parent-scope-red.xml`의 실패 후 `purge-parent-scope-green.xml` **88 passed**, 최종 후보의 기존 실패·신규 경계 묶음 `baseline-fixes-native.xml` **37 passed**와 위 전체 회귀로 확인했다.

전체 PLAN_66 또는 출시 게이트를 완료로 승격하지 않았다. 원가·동의·결제·파기의 실제 운영 인수와 HQ·도입·지원·관측의 남은 구현은 계속 진행한다.

## 환경 진단과 제한

Windows에서 Docker PostgreSQL로 새 연결을 여는 단계에 무작위 `ConnectionTimeout`이 발생했다. SQL/단언 실패와 구분해 실패 산출물을 남겼고, 같은 `uv.lock --frozen`의 Linux runner와 Docker 내부 loopback에서는 위 원가 30건 및 파기 77건이 통과했다. Windows 실패 결과를 전체 green으로 바꾸어 보고하지 않는다.

GCP 실제 배포, 실 결제, 시크릿 회전, 실제 고객/운영 자료 파기는 실행하지 않았다. 이들의 기존 보류와 외부 인수 조건을 유지한다. HQ·반복 도입·지원·관측·반환 등 미완료 구현도 실행 대장에서 계속 추적한다.
