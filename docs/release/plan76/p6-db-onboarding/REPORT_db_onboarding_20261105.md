# PLAN76 관리형 DB 설치·신규 매장 등록 권한 수정

기준일: 2026-11-05 · 상태: 로컬 수정·실제 검증 완료, 표준 검사 명령 exit 0·생성 타입 1건 추가 검증, Cloud 운영 미인수

## 1. 수정한 문제

이전 서울 시험에서 `0156`의 함수 소유권 이전이 schema CREATE 권한 부족으로 멈췄고, 새 tenant의 기억 정리 상태를 만드는 trigger도 FORCE RLS에 막혔습니다. 이번 작업은 두 문제와 신규 가입→매장 등록의 실제 연결을 수정합니다. 종료된 Cloud 시험을 다시 생성하지 않습니다.

| 문제 | 변경 |
|---|---|
| 제한된 관리자의 함수 소유권 이전 실패 | 기존 두 NOLOGIN 함수 소유자에 필요한 CREATE만 migration 트랜잭션 안에서 임시 부여하고 회수합니다. 실패하면 DDL·권한·설치 기록이 함께 rollback됩니다. 예상하지 않은 관리자 속성은 거절합니다. |
| 과거 checkpoint 설치기의 관리자 특권 요구 | `0028`의 새 설치 실행에서는 app의 NOBYPASSRLS를 확인합니다. 관리자만 가능한 속성 재설정을 하지 않습니다. 이미 설치된 DB는 새 `0387`이 같은 계약으로 갱신합니다. |
| 옛 표 삭제 전 행 검사가 superuser를 가정함 | 원본 7개 파일의 삭제 전 검사와 비어 있지 않으면 거절하는 조건을 유지합니다. 대상 표만 읽는 임시 NOLOGIN 역할·정책을 같은 트랜잭션에서 만들고 제거합니다. 배타 잠금으로 검사 후 새 행 유입도 막습니다. FORCE RLS를 해제하지 않습니다. PUBLIC의 제한 정책이나 이름 충돌은 거절합니다. |
| 새 tenant 생성·기억 정리 상태 갱신 실패 | `0385`의 제한된 함수 소유자가 초기 상태 생성·worker 기록·전역 준비 여부 집계를 수행합니다. app에는 역할 membership이나 직접 쓰기를 주지 않습니다. 누락 행만 채우고 기존 실패·성공 기록은 보존합니다. actor/role 누락도 거절하도록 NULL 비교를 보완했습니다. |
| 가입자의 기존 소속 조회와 생성에 범위가 없음 | `0386`의 서비스 전용 권한으로 기존 소속을 확인하고, 서버가 정한 tenant 범위를 같은 생성 트랜잭션에 적용합니다. 일반 app 연결은 코드에서 먼저 거절합니다. 소속·회원 권한·외부 인증 정보의 재동기화와 실패 시 DB rollback을 유지합니다. |

원본 migration **324개는 변경하지 않습니다**. 새 migration 3개를 추가합니다. `schema_migrations.checksum`은 원본 파일 해시이고, 새 `execution_checksum`은 실제 실행한 호환 SQL 해시입니다. 호환 처리는 파일명·원본 SHA256이 고정된 8개에만 적용합니다. 원본이나 이미 기록한 실행 해시가 달라지면 중단합니다. 이전 설치 기록의 NULL 실행 해시는 원본 실행의 이력으로 인정하며 재실행하지 않습니다.

설치 이력 JSON은 `.gitattributes`에서 LF로 고정합니다. [Git 변환 확인](evidence/manifest-eol.json)에서 CRLF 입력도 같은 LF blob으로 정리되고, 원본 SHA256이 유지됨을 확인했습니다. 운영 환경의 실행 코드와 설치 전용 자료를 함께 고정합니다.

`0386`은 migration 실행 계정에 `workspace_provisioner`를 부여합니다. 검증한 서비스 연결도 이 계정을 사용했습니다. 운영에서 별도 DB 서비스 계정을 쓰면 관리자가 그 신원을 확인하고 이 역할을 명시적으로 부여해야 합니다. 일반 app 연결을 서비스 연결로 대체하지 않습니다. 실제 운영 계정·인증 조립은 아래 미인수 범위에 남깁니다.

## 2. 실제 실행 근거

W의 미커밋 소스, HEAD `c87dc5a99ac2b3d7e78eb6ff5e8bd5374ffac0c5`를 사용했습니다. P2 독립 Python 환경을 재사용했습니다. 공유 가상 환경·root lock은 변경하지 않습니다.

실제 PostgreSQL **16.15**, Docker 이미지 `sha256:1a6ab3f5345eb6dbe04a1349529caabdb0ab09293a09590fad07b2246bfa4b54`를 loopback 임시 포트·tmpfs에서 사용했습니다. 플랫폼 관리자는 시험 DB·로그인 역할 준비와 격리 반례용 합성 자료의 배치·조회에 사용했습니다. 최종 새 DB의 migration **327개 전부**는 `SUPERUSER=false`, `BYPASSRLS=false`, `CREATEROLE=true`인 migrator로 실행했습니다. 초기의 `0028` 플랫폼 대행 우회 시험과 구분합니다. 최종 시험에는 그 우회가 없습니다.

| 검사 | 실제 결과·근거 |
|---|---|
| 관리형 권한 설치·재실행·HTTP·보안·업그레이드 7개 | [최종 실제 PG 기록](evidence/managed-final-v2.log): 327개 최초 적용, 재실행 추가 0개. 신규 가입→토큰 갱신 요청→매장 생성→목록 조회, 두 tenant 격리, 직접 app 가입 거절, 인증 디렉터리 실패 rollback, 기억 정리 권한·전역 실패 감지, 숨겨진 옛 데이터의 삭제 거부, CREATE 권한 rollback, 설치 해시 변조 거부, 기존 실패 기록 보존 통과입니다. |
| 기존 가입·claim 동기화·온보딩·지도·결제 schema 회귀 78개 | [별도 실제 PG 기록](evidence/onboarding-legacy-final.log). 기존 superuser 기반 fixture의 회귀이며 위 제한 관리자 7개와 구분합니다. |
| 실행 이미지에서 신규 설치와 재실행 | [실제 컨테이너 기록](evidence/image-migrations-final.log): `applied=327 skipped=0`, 다음 실행 `applied=0 skipped=327`. dev schema 설치 경로입니다. |
| 관련 웹 화면 | [Playwright 기록](evidence/e2e.log): 29 passed, retry 0. 온보딩·매장 상세·매장 전환의 fixture 화면 검사입니다. 실제 DB를 잇는 브라우저 검사는 아닙니다. |
| 정적 타입 검사 | [mypy](evidence/mypy.log): 1,072개 소스 통과입니다. 관련 migration·실행 해시 단위 검사와 Ruff도 통과했습니다. |

최종 API 이미지: `codex/storeos-plan76-api:20261105-db-fix2`, ID `sha256:fcef6567ebf244756de96478131519a3afe5f3b6dffc037b7ed952c02da81e39`. [최종 빌드](evidence/image-build-final.log), [이미지 내부 실행 코드 해시](evidence/image-digest-final.log)는 `sha256:61b15cb032870bea1178097361a10d33ad8eb127c3e542663c634c6eac3ba642`입니다. 새 호환 모듈도 Docker COPY와 실행 해시 목록에 포함합니다. 설치 전용 목록을 분리한 뒤 [실제 PG 7개](evidence/managed-final-v2.log)와 [이미지의 327개 설치·재실행](evidence/image-migrations-final.log)을 다시 확인했습니다. 이전 API·인입 이미지를 이 코드의 검증 이미지로 세지 않습니다.

인입 이미지도 `codex/storeos-plan76-ingest:20261105-db-fix1`로 다시 빌드했습니다. ID는 `sha256:44d09f783414dac2012b47a25c62bb3d1d43bbcccbeabf883887af8771142143`이며, [실제 이미지 확인](evidence/ingest-image.json)에서 API·현재 소스와 같은 `61b15cb0…` 실행 해시를 확인했습니다. [빌드](evidence/ingest-build-final.log)는 parser 모델 파일을 내려받았으며 유료 모델 추론을 실행하지 않았습니다. 네트워크를 차단한 기본 기동은 DSN 미설정을 종료 코드 2로 거절했습니다. 두 이미지의 코드 묶음 일치와 SDK 환경·실제 인입 업무 인수를 구분합니다.

첫 검사에서는 실제 `0156` 오류를 재현했습니다. 이어 `0177`의 비관리자 행 검사와, 상속된 app의 제한 정책 때문에 `0291`이 거절되는 것을 확인해 임시 읽기 역할을 분리했습니다. HTTP 반례 검사의 첫 실패는 존재하지 않는 GET 경로를 시험한 오류였습니다. 실제 map-search 경로의 본인 접근 성공과 타 tenant 거절을 함께 확인했습니다. 초기 vanilla PG의 `0028` 속성 재설정 거절도 보존합니다. 비밀번호는 로그 저장 전에 제거했습니다.

## 3. 묶음 종료 검사와 제한

최종 `pnpm run verify:full` 명령은 exit 0입니다. [전체 기록](evidence/full-gate.log)과 [입력 고정 결과 원본](evidence/full-gate.json)을 보존합니다. 최종 기록 시각은 **2026-11-05 18:15:31 KST**입니다. 백엔드는 `12906 passed, 5084 skipped, 1 xfailed, 342 warnings, 79 subtests passed in 2347.24s (0:39:07)`, 보안은 `1125 passed, 1052 skipped, 15814 deselected, 1 warning in 186.44s (0:03:06)`입니다. 웹은 4,682 passed·6 skipped, Node 14개·모바일 61개이며, 정적 검사·타입·OpenAPI·웹 빌드도 통과했습니다. 일반 검사에서는 DB/KP를 loopback 9번 포트로 차단하고 live flag·provider key를 제거했습니다. 별도 실제 PG 85개와 일반 suite의 skip을 구분합니다.

입력 고정 검사의 엄격한 판정은 **failed**입니다. 사람이 코드를 바꾼 것은 아니며, Next 빌드가 `web/next-env.d.ts`의 참조 한 줄을 `.next/dev/types/routes.d.ts`에서 `.next/types/routes.d.ts`로 재생성했습니다. 나머지 소스·설정 **10,336개**와 Markdown **735개**는 검사 전후 같습니다. 이 원본 판정을 통과로 덮어쓰지 않았습니다. 설치된 Next **16.2.10**의 생성 코드와 [공식 타입 가이드](https://nextjs.org/docs/app/api-reference/config/typescript#next-envdts)에서 이 파일이 프레임워크가 관리하는 생성 파일임을 확인했습니다.

[생성 파일 대조](evidence/generated-type-refresh.json)에서 한 줄을 되돌려 계산한 해시가 검사 전 원본과 정확히 같음을 증명했습니다. 최종 빌드 형태를 유지한 뒤 [전체 웹·모바일·E2E 타입 검사](evidence/postbuild-typecheck.log)를 다시 실행해 exit 0을 확인했습니다. 그 뒤 소스 **10,337개 전부**가 빌드 종료 시점의 `source_after`와 같고, 실제 실행 코드 해시와 두 이미지도 여전히 같습니다. 입력 고정 판정과 검사 명령 성공을 구분합니다. 다음 묶음에서는 브라우저 검사 뒤 최종 빌드 타입을 먼저 생성한 다음 고정 검사를 시작합니다. 최종 결과 문서 갱신은 검사 종료 뒤에 했습니다.

기존 전체 검사에도 있던 DB pool 종료 시 `I/O operation on closed file` 로그, 웹 린트 35 warnings와 테스트 DOM의 navigation 경고는 남아 있습니다. 이 로그를 새 DB 권한 수정의 제품 Agent 실행 실패로 세지 않았으며, 실제 운영 종료·모니터링 인수의 근거로 쓰지 않습니다.

첫 전체 검사는 [제거한 표 이름의 잔존 검사](evidence/full-gate-first.log)에서 중단됐습니다(909 passed·37 skipped 뒤 1 failed). 호환 처리의 옛 표 목록이 Python 코드 안에 있었기 때문입니다. 검사를 완화하지 않고 목록을 설치 이력 폴더의 해시 고정 `managed-pg-v1.json`으로 분리했습니다. 시험은 기존 제거 객체 목록의 역할 이름을 재사용합니다. [관련 규약 14개](evidence/removed-object-checks.json)를 같은 단언과 한 번의 파일 열거로 확인했고, [327개 실행 SQL의 해시가 분리 전과 전부 같음](evidence/compatibility-equivalence.json)을 대조했습니다. 그 뒤 표준 전체 pytest에서도 이 구간을 통과했습니다. 이는 제품 Agent 실행 실패나 DB 저장 실패가 아닙니다.

두 번째 전체 검사는 [인입 이미지의 공통 코드 묶음 검사](evidence/full-gate-second.log)에서 중단됐습니다(5,693 passed·5,082 skipped·39 subtests 뒤 1 failed). API 이미지에 추가한 설치 모듈의 COPY가 인입 Dockerfile에는 없었습니다. 인입 이미지에도 같은 모듈을 포함하도록 수정했습니다. 배포 단위 검사 묶음과 실행 해시 회귀가 [통과](evidence/deploy-unit-final.log)했고, 실제 인입 이미지의 실행 해시도 대조했습니다. 이후 `.gitattributes`를 포함한 표준 전체 명령에서 위 결과를 얻었습니다. DB 설치·매장 등록 소스와 SQL 327개의 실행 내용은 이 구성 수정으로 바뀌지 않았습니다.

이번 검증은 합성 자료의 실제 SQL·라우터/서비스·Docker 실행입니다. HTTP 검사는 TestClient의 ASGI 호출이며 실제 Cloud TCP 서버의 인수가 아닙니다. 인증 JWT 확인과 외부 디렉터리·지도·결제는 대역입니다. 새 모델 요청·Agent 업무 실행·외부 발송·Cloud 생성·배포·커밋·푸시는 없습니다. 따라서 새 제품 Agent trace나 사업 결과 인수를 주장하지 않습니다. 전체 suite의 DB skip과 별도 실제 PG 통과를 구분합니다.

남은 운영 조건은 노무 규칙의 독립 검토 서명·공개키, 운영 manifest/version·인증·adapter·실제 Cloud SQL 계정/네트워크 재검증, API·Dedicated·배포된 사용자 결과·P7입니다. 사용자가 서명 자료가 없다고 답한 상태를 유지합니다. 서명 없이 노무 규칙을 활성화하지 않습니다. Cloud 재시험은 종료된 프로젝트·결제·시험 창을 재사용하지 않고 별도 대상·비용 경계를 정해야 합니다. 이전 프로젝트의 영구 삭제·내부 네트워크 정리는 미확인 상태입니다.

검사 프로세스와 합성 PG 컨테이너는 종료했습니다. Docker 엔진과 로컬 이미지는 유지합니다. 원본 SQL 324개·root lock·실행 해시·정리 상태는 [최종 재조회](evidence/closeout.json)를 따릅니다. 커밋·푸시와 기본 폴더로의 복사는 하지 않았으며, 실제 수정은 W 작업 트리에 있습니다.
