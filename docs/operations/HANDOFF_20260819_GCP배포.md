# 인수인계 — GCP 배포 (2026-08-19)

> **대상**: 이 레포를 이어받아 production 배포를 수행할 개발자.
> **성격**: 상태 보고가 아니라 **작업 지시서**다. §1 을 읽지 않고 §3 을 실행하면 다친다.
> **정본 관계**: 이 문서는 **집계**다. 충돌하면 `docs/HARNESS_PROTOCOL.md §0` 위계가 이긴다
> (SPEC·TESTING.md > ports > PLAN_27/28/29 > 개별 PLAN > 본 문서). 실행 절차의 정본은
> `docs/operations/AGENT_RUNTIME_PRODUCTION_ROLLOUT.md`, 활성 상태의 정본은
> `docs/plans/PLAN_00_index.md §1.1` 이다.

---

## 0. 30초 요약

**코드는 배포할 수 있는 상태다. 배포해도 되는 상태는 아니다.**

| | 상태 |
|---|---|
| 백엔드 테스트 | ✅ **4,403 passed · 23 skipped · exit 0** (CI 등가 상태, §2.1) |
| CI (`main`) | 🔴 **`6c10fd3` 에서 red 였다 → 2026-08-19 수리 완료** (§1.4) |
| ruff / ruff format / mypy | ✅ 전부 통과 (1,106 파일 · 436 소스) |
| 웹 typecheck / 유닛 / node | ✅ 631 passed · 6 passed |
| readiness 게이트 | 🟡 39개 중 **37 통과 · 2 차단** (둘 다 LAB-01 사람 서명) |
| 배포 파이프라인 | ✅ **서비스 2 + 잡 9 + 스케줄 7 정의됨** (2026-09-03 재확인). 인입·파기 워커 잡도 있다 |
| 시크릿 | 🔴 **실제로 쓰는 키 15개가 git 에 커밋돼 origin/main 에 있다** |

착수 순서는 §3 이다. 그 전에 §1 세 건을 읽어라.

---

## 1. 🔴 먼저 알아야 할 것 3건

### 1.1 실 시크릿 15개가 git 히스토리에 있다 — 회전 없이 배포하지 마라

`.env.bak.20260815` 이 **추적 파일**로 `461b1ae` 에 커밋됐고 `origin/main` 에 올라가 있다
(`git ls-tree origin/main` 으로 확인). 값이 채워진 키 144개 중 **15개가 현행 `.env` 와 해시가
동일**하다 — 즉 백업이 아니라 **지금 쓰는 키**다.

동일한 것으로 확인된 키 (값은 적지 않는다 · 이름만):

```
SUPABASE_SECRET_KEY       SUPABASE_SERVICE_ROLE_KEY   SUPABASE_ANON_KEY
SUPABASE_PUBLISHABLE_KEY  DEEPSEEK_API_KEY            OPENAI_API_KEY
TAVILY_API_KEY            DATABASE_URL                TICK_SHARED_SECRET
DISCORD_WEBHOOK_URL       TOOL_RECEIPT_HMAC_KEY       OUTBOX_DISPATCH_HMAC_KEY
CODEF_ACCESS_TOKEN        TOSSPLACE_ACCESS_TOKEN      STOREOS_APP_DSN
```

레포는 private 이라 노출 범위가 인터넷 전체는 아니다. 그러나 **범위는 레포 접근자 전원 +
모든 클론·포크·CI 아티팩트**이고, 파일을 지워도 **히스토리에는 남는다.** 인수인계 자체가
접근자를 한 명 늘리는 행위다.

**이것은 이미 알려진 사실이고 결정도 내려져 있다** — `PLAN_49 §0.6.1`:

> **재확인 결과 (2026-08-16)**: *"3번은 그냥 그대로 진행하고 나중에 어차피 supabase는
> 폐기할꺼야."* → `git rm --cached` 미적용. 폐기는 Supabase 자체를 걷어낼 때 함께 한다.

그리고 그 "나중" 의 목적지가 **바로 이 배포**다. 같은 문서의 표가 이미 지정하고 있다:

| GCP 마이그레이션 시 필수 | 이유 |
|---|---|
| Supabase service role 키 폐기·재발급 | 현재 키는 RLS 를 전면 우회한다 |
| Secret Manager 로 이관 — 파일 기반 env 종료 | `composition.py` 가 이미 *"prod 면 `.env` 를 읽지 않는다"* 로 설계돼 있다 |
| 모든 외부 토큰 재발급 | 노출 범위가 Supabase 하나가 아니다 |

`AGENT_RUNTIME_PRODUCTION_ROLLOUT.md §2` 도 같은 말을 한다: *"채팅이나 git에 노출된 키는
사용하지 않는다. 반드시 폐기 후 새 값을 Secret Manager에 넣는다."*

**즉 이것은 새 판단이 아니라 예정된 작업이다.** 배포 전에 실행하라.

🔒 **구멍 자체는 2026-08-19 에 막았다.** `.gitignore` 가 `.env`·`.env.local` 만 열거하고
있어서 이름을 한 글자 바꾼 `.env.bak.*` 가 통과했다. 이제 `.env.*` 포괄 + `!.env.example`
이고, `test/security/test_no_secret_files_tracked.py` 가 실판정(`git check-ignore`)으로
지킨다. 기존 파일은 **결정대로 그대로 두되 예외로 등재**했으므로, 지우는 날 그 테스트가
*"목록에서도 지우고 키 폐기가 끝났는지 확인하라"* 고 말한다.

### 1.2 ✅ 해소됨 (2026-09-03): 인입·파기 워커에 운영 잡이 생겼다

> 🔴 **아래 본문은 2026-08-19 시점의 진단이고 지금은 틀렸다. 차단 사유로 읽지 마라.**
>
> `backend-deploy.yml`이 `store-os-okf-ingest`·`store-os-okf-purge` 두 Job과 각각의 Cloud
> Scheduler를 만든다(`:74-75`·`:899-935`). 워커 이미지도 `store-os-okf-worker`로 Artifact
> Registry에 push된다(`:366`). 즉 이 절이 지목한 침묵은 더 이상 존재하지 않는다.
>
> 이 사실은 이제 `test/unit/deploy/test_infra_spec_freshness.py`가
> `.infra/ledger.yaml`의 `production_jobs`와 대조해 지킨다. Job을 지우면 그 센서가 빨개진다.
>
> 🥇 **이 절이 넉 주 동안 틀린 채로 차단 사유 자리에 앉아 있었다.** 인계 문서가 사실을
> 주장해도 그 주장을 검사하는 것이 없으면, 다음 사람은 그것을 측정으로 읽는다. 그것이
> PLAN_62 Phase 0에서 센서를 먼저 세운 이유다.
>
> 배포 전체의 현행 상태는 `docs/plans/PLAN_62_production_platform_v2.md` §2가 소유한다.

<details>
<summary>2026-08-19 당시 진단 원문 (보존)</summary>


`.github/workflows/backend-deploy.yml` 이 만드는 Cloud Run 대상은 **정확히 5개**다
(`:43-47`): `store-os-api`(서비스) · `store-os-migrate` · `store-os-checkpointer-setup` ·
`store-os-runtime-bootstrap` · `store-os-tick`.

**OKF 인입 워커도 파기 워커도 여기 없다.** 게다가 워커 이미지는 어디에도 push 되지 않는다 —
`ingest-worker-smoke.yml` 은 `docker build` 후 그 자리에서 `docker run` 만 하고
(`docker push`·`configure-docker`·`pkg.dev` 0건), Artifact Registry 로 밀어 넣는 워크플로는
`backend-deploy.yml`(api) 과 `web-deploy.yml`(web) 둘뿐이다.

결과: **지금 배포하면 문서 업로드가 `okf_ingest_jobs` 에 쌓이고 아무도 소비하지 않는다.**
파기(`DELETE /v1/knowledge/documents/{docId}`)도 마찬가지로 표시만 되고 KP 인덱스는 남는다.
**실패가 아니라 침묵이라 대시보드에 아무것도 안 뜬다.**

필요한 것은 `PLAN_34 §A.12` 에 이미 스케치돼 있고, 이미지 자체는 두 워커를 다 담고 있다
(`deploy/local/ingest-worker/Dockerfile:106-113`):

```
ENTRYPOINT ["python", "/app/scripts/workers/run_okf_purge_worker.py"]   # 기본 = 파기
--command python --args /app/scripts/workers/run_okf_ingest_worker.py   # 인입은 command 덮어쓰기
```

> 🔒 둘을 한 프로세스로 합치지 마라. 인입은 모델을 부르고 분 단위로 걸리는데 그 뒤에 파기가
> 줄 서면 **GDPR 파기 요청이 임베딩을 기다린다.**

⚠️ 디렉터리 이름이 `deploy/local/` 이지만 **이것이 운영 워커 이미지다.** local 전용이 아니다.

**이 공백은 이제 테스트가 등재한다** — `test/unit/deploy/test_backend_deploy_workflow.py` 의
`test_okf_workers_have_no_production_job_yet` · `test_worker_image_is_never_pushed_to_a_registry_yet`.
잡을 만드는 순간 빨개지며, docstring 이 함께 갱신할 3곳(이 목록 · PLAN_34 A.12 · PLAN_00
레지스터)을 지목한다.

</details>

> **위 두 센서는 예고대로 동작했다.** 2026-08-29에 잡이 생기면서 빨개졌고,
> `test_the_okf_workers_have_production_jobs_and_a_schedule`로 **교체**됐다(지운 것이 아니라
> 옮겨 적었다). 공백을 등재한 센서가 공백이 메워질 때 반대 사실을 고정하도록 바뀐 정상 경로다.
>
> ⚠️ 그런데 **이 인계 문서는 그때 함께 갱신되지 않았다.** 센서는 자기 파일과 `PLAN_34`·
> `PLAN_00`을 지목했지만 이 문서는 그 목록에 없었다. 그 결과 차단 사유 하나가 닷새 동안
> 해소된 채로 남아 있었다.

### 1.3 LAB-01 게이트 2건은 사람 서명 — 코딩 에이전트가 대신하면 안 된다

readiness 39개 중 차단 2개는 전부 `PLAN_36`(owner=taehwan):

- `test_lab01_calc_accuracy_blocks_release_until_signoff`
- `test_lab01_eligibility_exposure_blocks_release_until_signoff`

2026 실 요율·공휴일·5인 분기 계산과 연차/퇴직금 자격 임계·점주 노출을, **maker 와 독립된**
노무 전문가가 승인하고 Ed25519 로 서명해야 한다. 서명 대상 다이제스트는:

```bash
uv run python scripts/checks/check_readiness_manifest.py --print-lab01-review-target
```

현재 값 `9a1a129fc9cf66a6fcf69a3725acf43bbec48f294e476ad8b1cf52d8cdb4ebba`.
서명 도구는 `scripts/tools/sign_lab01_approval.py`, 절차는 `docs/release/lab01/README.md`.

🔒 **readiness 값을 손으로 바꾸거나 이 게이트를 우회하지 마라.** 노무사법 이슈이며,
게이트가 막고 있는 것은 테스트가 아니라 **잘못된 급여·퇴직금 계산이 점주에게 보이는 것**이다.

### 1.4 🔴 CI 가 `main` 에서 빨갰다 — 수리했다. 왜 몰랐는지가 더 중요하다

`backend-tests` 가 `6c10fd3`(2026-08-19 push)에서 **7건 실패**했다. 같은 커밋의 **로컬
full run 은 4,390 passed · exit 0** 이었다. 배포 파이프라인은 `backend-tests` 통과를
전제하므로, 이 상태로는 §3 의 4번이 아예 시작되지 않았을 것이다.

```
FAILED test/integration/test_okf_at_rest_wiring.py  (5건)
  psycopg.errors.UndefinedTable: relation "lightrag_doc_status" does not exist
FAILED test/security/test_okf_kp_rls.py             (2건)
  UndefinedTable: relation "ag_catalog.lightrag_doc_full" does not exist
  AssertionError: lightrag 테이블이 하나도 없다 — 이 검사가 아무것도 안 본다
```

**원인**: `lightrag_*` 테이블을 **우리 마이그레이션이 만들지 않는다.** LightRAG 가 첫 인입
때 런타임에 직접 만든다. 그래서 그 테이블에 의존하는 테스트는 *"이 기계에서 예전에 실
인입이 돌았는가"* 라는 **주변 상태**를 탔다:

| 환경 | `lightrag_*` | 결과 |
|---|---|---|
| 개발자 로컬 (PLAN_52 인입을 돌린 뒤) | 22개 | 🟢 통과 |
| CI (fresh kp-db) | **0개** | 🔴 실패 |

**수리**: 테스트가 자기 전제를 스스로 세운다(`test/okf_lightrag_stub.py`). RLS 쪽은 오히려
**더 강해졌다** — 이제 테이블을 만들고 `0002` 가 만들었던 **과거 노출을 재현한 뒤** 실제
`0004_lightrag_reader_scope.sql` 을 돌려 회수가 *실제로 무언가를 회수하는지* 본다. 예전엔
갓 만든 테이블에 권한이 없어 "줄 것이 없었다" 로도 통과할 수 있었다.

**검증**: 로컬 kp-db 의 lightrag 테이블 22개를 **드롭해 CI 상태를 재현**하고 17/17 통과를
확인했다. 뮤테이션 2종(대역 생성 제거)이 CI 와 **같은 `UndefinedTable`** 로 빨개진다.

> 🔒 **배울 것**: 로컬 초록이 CI 초록이 아니다. kp-db 는 **누적 상태**를 갖고, 개발자
> 기계는 실 인입을 돌린 적이 있다. `lightrag_*` 를 만지는 테스트를 쓸 때는 **드롭하고 한 번
> 돌려라** — 그것이 CI 의 조건이다:
>
> ```bash
> docker exec storeos-kp-db psql -U kp -d kp -c "DROP TABLE IF EXISTS ag_catalog.lightrag_doc_status CASCADE"
> ```

---

## 2. 지금 어디까지 왔나

### 2.1 측정된 사실 (2026-08-19 clean full run)

```bash
STOREOS_REQUIRE_PG=1 uv run pytest           # 4,403 passed · 23 skipped (kp-db 드롭 후 — §1.4)
uv run ruff check src test scripts           # All checks passed
uv run ruff format --check src test scripts  # 1,106 files already formatted
uv run mypy src                              # no issues in 436 source files
pnpm typecheck && pnpm --dir web test:unit   # 631 passed · 5 skipped
node --test web/lib/e2e-mock.test.mjs        # 6 passed
```

> **수치 대조**: 인수인계 직전 baseline 이 4,390 이었고 이번 작업이 테스트 **13개**를
> 더했다(시크릿 센서 4 · 배포 공백 3 · 계획 등재 3 · 보안 게이트 3). 4,390 + 13 = 4,403 —
> **삭제된 테스트 0개**. 지워진 테스트는 실패하지 않으므로 exit 0 은 삭제에 대해 아무 말도
> 하지 않는다. 합계를 맞춰 봐야 안다.

🔒 **`STOREOS_REQUIRE_PG=1` 을 붙여라.** 없으면 PG·kp-db 가 없을 때 관련 테스트가 조용히
**skip** 되고, 그 skip 이 초록으로 보인다. 이 플래그는 skip 을 **실패로 바꾼다** —
"통과했다" 와 "돌지 않았다" 를 구별하는 것이 이 플래그의 전부다.

🔒 **`pytest` 에 `-q` 를 더하지 마라.** `pyproject.toml` 의 `addopts` 에 이미 `-q` 가 있어
`-qq` 가 되고, 그러면 pytest 가 **`N passed` 줄을 지운다.** 그 줄은 장식이 아니라 *테스트가
사라진 것을 알아채는 유일한 신호*다 — 지워진 테스트는 실패하지 않는다.
⚠️ 파이프로 받지도 마라(`pytest | tail` 은 tail 의 종료코드를 돌려준다). 파일로 받고
`PYTEST_EXIT=$?` 를 따로 찍어라.

### 2.2 직전 세션이 한 일 (PLAN_52 — OKF 인입 파이프라인)

업로드된 문서가 지식 그래프가 되는 경로가 **한 번도 돈 적이 없었다**(`okf_ingest_jobs` 전
기간 0행). 실 워커 이미지 + 실 kp-db + 실 DeepSeek/OpenAI 로 통과시키며 **벽 9개**를 찾아
전부 고쳤다. 최종 실측: `doc_status=processed` · `lightrag_vdb_entity=24` ·
`lightrag_vdb_relation=24`, 한국어 엔티티(청춘로 커피·김태환·서울 성수동)와 관계가 정상 추출.

특히 배포와 관련해 알아 둘 것:

| 고친 것 | 왜 배포에 중요한가 |
|---|---|
| `system_prompt` 이 모델에 도달한 적이 없었다 (`fe0eef8`) | 형식 지시도 인젝션 격리도 안 걸려 있었다 |
| 한 숫자가 두 질문에 답해 **런당 모델 호출이 1회** (`69978ba`) | `max_output_tokens_per_call` 신설. 옛 스냅샷 재개용 폴백 포함(`72e6d97`) |
| LightRAG 리더 롤이 문서 원문을 통째로 읽을 수 있었다 (`130bbc9`) | **실 문서 유입 전 필수**. `ag_catalog` GRANT 부수효과였다 |
| 저장된 테넌트 정책의 레거시 모델 별칭 (`dd8c1b1`) | `deepseek-chat`/`deepseek-reasoner` → `deepseek-v4-flash` 마이그레이션 `0085` |
| MinerU 모델을 이미지에 굽는다 (`f8e5714`) | 런타임 다운로드 제거 → `--network none` 파싱 19.6s. pull 0.64→2.68 GB |

상세는 `docs/plans/PLAN_52_okf_ingest_pipeline_assembly.md`.

---

## 3. 배포까지 남은 것 (착수 순서)

> 순서에 이유가 있다. 1·2 를 건너뛰면 3 이 실패하거나 — 더 나쁘게 — 조용히 성공한다.

| # | 무엇 | 성격 | 막는 것 |
|---|---|---|---|
| 1 | **시크릿 폐기·재발급 + Secret Manager 이관** (§1.1) | 사람(콘솔) | 배포 전체. 노출된 키로 운영을 띄우면 되돌릴 수 없다 |
| 2 | **LAB-01 독립 노무 검수 + Ed25519 서명** (§1.3) | 사람(외부 전문가) | readiness 게이트 2건 → `backend-deploy` |
| 3 | **GCP/GitHub 멱등 bootstrap** (`deploy/gcp/bootstrap-production.sh`) | 사람+스크립트 | WIF·Artifact Registry·service account·Secret Manager 컨테이너 |
| 4 | **`backend-deploy.yml` workflow_dispatch 실행** | 자동 | API 서비스 + 잡 4개 + Scheduler OIDC |
| 5 | **인입·파기 워커 Cloud Run Job 정의** (§1.2 · PLAN_34 A.12) | 코드+배포 | 지식 플레인이 실제로 도는 것 |
| 6 | **운영 Langfuse 인스턴스 배포** (PLAN_34 A.13) | 사람+배포 | 트레이스 싱크. 로컬 스택은 GREEN, 잔여는 in-region 호스팅 |
| 7 | **kp-db(PG16+AGE+pgvector) GCE 배포** (PLAN_34 A.12) | 사람+배포 | 지식 플레인 저장소 |

**5·6·7 은 4 없이도 착수할 수 있다** — 서로 독립이다. 1·2 만 순서가 강제된다.

> 🔴 **2026-08-23 추가 — 4번의 전제가 하나 늘었다 (PLAN_54 C9 Phase 7).**
>
> 공고 인입(`scripts/workers/run_grants_ingest.py`)에 Cloud Run Job + Scheduler 를 붙이면서
> `BIZINFO_CRTFC_KEY` 를 런타임 시크릿 목록에 넣었다. `GCP_RUNTIME_SECRET_MAP` 은
> **정확 일치**(개수까지 본다)라, 그 시크릿을 Secret Manager 에 만들고 map 에 넣기 전에는
> `backend-deploy.yml` 이 *"Validate immutable production configuration"* 에서 죽는다.
>
> `deploy/gcp/bootstrap-production.sh` 는 이미 그 컨테이너를 만들도록 갱신했으므로,
> **3번(bootstrap)을 다시 돌리면 자동으로 생긴다.** 그 뒤 콘솔에서 실제 키 값을 넣으면
> 된다(bootstrap 은 빈 시크릿만 만든다 — 값은 사람이 넣는다).
>
> 🔒 **왜 옵션으로 두지 않았나.** 키가 없으면 인입 Job 은 실패하지 않고 **매일 0건**을
> 수집한다. 그리고 0건은 이 배치에서 정상이다(공고가 없는 날이 있다). 두 사실이 겹치면
> 아무 신호도 남지 않고, F06 은 *"지금 맞는 공고가 없습니다"* 라는 정상 화면을 계속
> 띄운다. 배포가 큰 소리로 죽는 편이 낫다고 판단했다.
>
> ⚠️ 인입 Job 은 **migration SA** 로 돈다(`grants_catalog` 가 전역 행이라 소유자 롤이
> 필요하다). bootstrap 의 시크릿 접근 루프는 api SA 에게만 열어 주므로 이 키에는
> `grant_secret_access "$BIZINFO_SECRET_ID" "$migration_email"` 한 줄이 따로 있다 —
> 지우면 위의 "매일 0건" 상태가 그대로 재현된다.
>
> 위 표의 5번(인입·파기 워커)과는 **다른 워커**다. 5번은 OKF 지식 플레인이고 이것은
> 지원사업 공고다. 5번을 등재한 센서(`test_backend_deploy_workflow.py`)는 그대로 유효하다.

### 3.1 그 밖의 차단 항목 (배포와 별개, 참고)

`PLAN_00 §1.1` 레지스터 기준 `Blocking` 13건. 배포 자체를 막지 않는 것들:

- **카카오 알림톡** — 비즈니스 채널·템플릿 사전심사(사람, 리드타임 수일). 정책 계층은 완료,
  심사 통과 시 `send()` 본문만 붙이면 된다
- **PIPA 동의 문구** — 수집 항목·목적 제한·보유/파기 정책 확정(법무)
- **B1 과금·PG** — 사업 결정
- **PLAN_41 정산** — settlement provider/source contract

상세·최신은 `docs/HUMAN_ACTIONS.md` 와 `PLAN_00 §1.1` 을 보라.

### 3.2 ⚠️ 실행 전 반드시 알아 둘 순서 함정

`scripts/db/migrate_storeos.py` 는 **마이그레이션을 먼저 적용하고 그 다음** LAB-01 규칙을
프로비저닝한다:

```python
result = apply_migrations(dsn)          # 먼저 적용된다
if production:
    provision_reviewed_lab01_rules(...) # 여기서 서명이 없으면 죽는다
```

즉 LAB-01 서명이 없을 때 *"73개 마이그레이션이 전부 막힌다"* 가 아니라 **마이그레이션은
적용되고 잡이 죽어 half-applied 배포가 남는다.** §3 순서에서 2번이 4번보다 앞인 이유다.

---

## 4. 이 인수인계에서 고친 것 (2026-08-19)

전부 문서·센서이며 production 코드 경로는 건드리지 않았다.

| 파일 | 무엇 | 왜 |
|---|---|---|
| `test/okf_lightrag_stub.py` **(신규)** · `test_okf_at_rest_wiring.py` · `test_okf_kp_rls.py` | 🔴 **CI red 수리** — 테스트가 LightRAG 런타임 테이블을 스스로 세운다 | 로컬은 초록, CI 는 빨강이었다 (§1.4). 유일한 production 코드 인접 변경 |
| `.gitignore` | `.env.local` 열거 → `.env.*` 포괄 + `!.env.example` | 이름 한 글자 바꾸면 통과하던 구멍 (§1.1) |
| `test/harness/test_plans_are_registered.py` **(신규)** | 계획서 ↔ 레지스트리 행 대조 | `PLAN_52` 가 6 Phase 를 끝내고도 레지스트리에 없었다. **두 번째 재발**이라 주의 대신 센서로 막는다 |
| `docs/plans/PLAN_00_index.md` | `PLAN_52` 행 신설 · "번호상 PLAN_51까지" → 52 | 레지스트리에 없으면 `AGENTS.md` 4단계가 그 계획을 못 찾는다 |
| `docs/HUMAN_ACTIONS.md` | 헤더 날짜 `2026-06-25` → `2026-08-19` + 본 문서 포인터 | 본문은 08-16 까지 갱신됐는데 헤더만 두 달 낡아 **문서 전체가 낡은 것처럼** 보였다 |
| `test/security/test_no_secret_files_tracked.py` **(신규)** | 추적되는 `.env*` 파일 금지 + 알려진 예외 등재 + gitignore 실판정 | 규칙 부재가 원인이었으므로 규칙을 코드로 세운다 |
| `test/unit/deploy/test_backend_deploy_workflow.py` | 워커 배포 공백 3단언 추가 | 공백이 Dockerfile 주석·감사 문서에만 있어 아무것도 막지 않았다 (§1.2) |
| `docs/operations/AGENT_RUNTIME_PRODUCTION_ROLLOUT.md` | `NVIDIA` → `DeepSeek` (살아있는 지시 2줄) | PLAN_44 가 텍스트 모델을 옮겼는데 §3 env 블록만 2026-08-17 에 고쳐지고 산문이 남았다 |
| `docs/specs/TECH_SPEC.md` | LLM 텍스트·`nvidia_provider.py`·관측성 3행 | `nvidia_provider.py` 도 `langchain-nvidia` 의존도 레포에 없다 |
| `docs/plans/PLAN_52_okf_ingest_pipeline_assembly.md` | `Draft (승인 대기)` → `Phase 1–6 Complete` + 배포 공백 경고 | 구현·push 가 끝났는데 헤더가 낡아 있었다 |

### 4.1 남겨 둔 발견 — 보안 게이트가 12개를 안 돈다 (판정 필요)

`pytest -m security` 는 `AGENTS.md` 가 **침투·회귀 게이트**로 광고하는 명령이다. 실측하니
`test/security/` 의 **77개 중 65개만** 수집한다 — 12개는 마커가 없어 이 게이트가 한 번도
실행하지 않는다(전체 `pytest` 로는 돌기 때문에 아무도 몰랐다).

```
test_automation_service_identity.py        test_dossier_document_purpose.py
test_automation_unattended_guardrails.py   test_dossier_safe_fact_extraction.py
test_campaign_consent_recheck.py           test_f07_inventory_proposal_security.py
test_campaign_direct_dispatch_forbidden.py test_okf_cypher_static_guard.py
test_deploy_surface.py                     test_schedule_subject_scope.py
test_tick_google_oidc.py                   test_unknown_capability_fail_closed.py
```

⚠️ **고치지 않고 등재만 했다.** 각각이 보안 게이트에 들어가야 하는지는 *범위 판단*이고,
`test_deploy_surface.py` 처럼 `@pytest.mark.readiness` 를 달고 있어 의도적일 수 있는 것도
섞여 있다. 마커를 임의로 붙이면 게이트가 무엇을 보증하는지가 조용히 바뀐다.
`test/harness/test_security_skip_guard.py::_NOT_IN_SECURITY_GATE` 에 *"아직 판정하지 않았다"*
로 등재했고, **새로 추가되는 파일은 즉시 빨개진다.**

> 이 센서는 검출 규칙이 `pytest -m security` 의 실제 수집과 **일치함을 실측 대조**했다
> (77/65/12, 집합 동일). 모듈 `pytestmark` 와 함수 `@pytest.mark.security` 를 둘 다 본다 —
> 처음엔 앞의 것만 봐서 3건을 거짓 양성으로 잡았다.

🔒 **`AGENT_RUNTIME_PRODUCTION_ROLLOUT.md:112` 의 NVIDIA 언급은 일부러 두었다** — 그것은
*"이 블록은 NVIDIA_API_KEY 를 싣고 있었다"* 라고 적은 **정정 노트**이고, 옛 이름을 인용하는
것이 그 문장의 일이다. 문자열 일괄 치환이 이런 것을 먹는다.

---

## 5. 이 레포에서 실제로 당한 함정

> 전부 이 레포에서 한 번 이상 시간을 쓴 것들이다. 읽는 데 2분, 안 읽으면 반나절.

**테스트·DB**

- 🔒 **백엔드 pytest 세션을 동시에 두 개 돌리지 마라.** 공유 DB(`storeos`) 이고 `pg_migrated`
  가 `DROP SCHEMA public CASCADE` 를 실행한다. 로컬 개발은 `storeos_dev` 를 따로 써라.
- `pytest -q` 금지 · `pytest | tail` 금지 (§2.1).
- 🔴 **로컬 초록이 CI 초록이 아니다.** kp-db 는 **누적 상태**를 갖고 `lightrag_*` 는 LightRAG 가
  런타임에 만든다. 실 인입을 한 번이라도 돌린 기계에서는 통과하고 fresh CI 에서는 죽는다 —
  2026-08-19 에 정확히 그래서 7건이 빨갰다(§1.4). `lightrag_*` 를 만지면 **드롭하고 한 번 돌려라.**
- **skip 은 초록으로 보인다.** PG·kp-db 가 없으면 관련 테스트가 조용히 skip 된다.
  `STOREOS_REQUIRE_PG=1` 이 그 skip 을 실패로 바꾼다.
- **`web/` 를 만졌으면 웹 스위트를 돌려라.** 백엔드 pytest 는 그것을 대신하지 않는다.
  마지막 것(`node --test ... .mjs`)은 vitest 가 안 집으므로 따로 불러야 한다.

**열거·검증**

- **`app.routes` 로 엔드포인트를 세지 마라** — 176개가 11개로 보인다. 정본은 `GET /openapi.json`.
  그리고 메서드·파라미터 위치까지 확인하라(`preview` 는 `GET ?token=`, `accept` 는 `POST ?token=`).
- **`422` 가 `401` 보다 먼저 나오는 것은 이 앱 전체의 FastAPI 기본 동작**이다. 새 라우트에서
  그걸 보고 인가 결함으로 세지 마라 — 파라미터를 채우고 다시 찔러야 옳은 검사다.
- **실패 중인 단계 *뒤* 는 "통과 못 함" 이 아니라 "실행된 적 없음" 이다.** 잡 결과에서 구별이
  안 된다. 무관한 가드를 진짜 검증 앞에 두지 마라.

**환경**

- **Next 는 레포 루트 `.env` 를 읽지 않는다.** `web/.env.local` 이 필요하다(gitignore 대상).
- `.env` 파서가 셋이다. `KEY=  # 설명` 을 python-dotenv/pydantic 은 **주석을 값으로** 읽고
  uv 는 빈 값으로 읽는다. 둘 다 에러 없이 fail-open.
- 버전 확인은 **반드시 `uv run`** 으로. 맨 `python` 은 다른 인터프리터일 수 있다.
- `E2E_MOCK=1` 은 fixture 스위치가 **아니다** — 테스트 표면을 여는 스위치이고, fixture 를
  낼지는 `storeos_e2e_branch` 갈래 쿠키가 정한다. 그 쿠키는 `httpOnly` 라 콘솔에서 못 지운다
  (해제는 `POST /api/test/seed` 에 `{"branch": null}`).

---

## 6. 어디서부터 읽나

| 목적 | 문서 |
|---|---|
| 배포 실행 절차 (정본) | `docs/operations/AGENT_RUNTIME_PRODUCTION_ROLLOUT.md` |
| 배포 토폴로지·결정 | `docs/plans/PLAN_34_production_runtime_deployment.md` (특히 A.12·A.13) |
| 지금 무엇을 할지 (정본) | `docs/plans/PLAN_00_index.md §1.1` → `PLAN_25` 상단 포인터 |
| 작업 규약 (TDD·Clean Arch·문서 위계) | `docs/HARNESS_PROTOCOL.md` |
| 테스트 운영 | 루트 `TESTING.md` (백엔드) · `e2e/SSOT.md` (웹) |
| 사람이 해야 할 일 | `docs/HUMAN_ACTIONS.md` |
| 공통 지침 | `AGENTS.md` (= `CLAUDE.md` 가 import) |
