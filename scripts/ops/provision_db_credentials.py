"""Cloud SQL 역할 비밀번호를 발급하고 DSN 을 Secret Manager 에 넣는다.

## 🔴 왜 이 단계가 필요한가

`0002_rls.sql` 과 `0002_okf_rls.sql` 은 역할을 **추측 가능한 평문 비밀번호**로 만든다.

    CREATE ROLE app    LOGIN PASSWORD 'app'    NOSUPERUSER NOBYPASSRLS ...
    CREATE ROLE kp_app LOGIN PASSWORD 'kp_app' NOSUPERUSER NOBYPASSRLS ...

그 마이그레이션의 주석이 대응을 이미 규정해 두었다.

> **운영 필수(PLAN_34 배포 사인오프)**: 배포 시 강한 랜덤 비밀번호를 Secret Manager 에서
> `ALTER ROLE app PASSWORD :env_pw` 로 주입(SCRAM-SHA-256)

⚠️ 이것이 단순한 위생 문제가 아닌 이유를 같은 주석이 설명한다. `app` 역할은 RLS 를
우회하지 못하지만, `set_config('app.tenant_id', ...)` 는 **권한 관문이 아니다.** 따라서
`app` 자격증명을 쥔 자는 테넌트 식별자를 임의로 설정해 전체 테넌트를 읽고 쓸 수 있다.
비밀번호가 `app` 이면 테넌트 경계 전체가 무너진다.

## 🔒 비밀번호가 Terraform 상태에 들어가지 않는다

`random_password` 나 `google_secret_manager_secret_version` 을 선언하면 값이 상태 파일에
평문으로 남고, 그 파일은 GCS 버킷에 있다. 그래서 발급을 Terraform 밖에서 한다. 같은 이유로
값을 화면에도 로그에도 파일에도 쓰지 않는다.

## 단계가 둘로 나뉘는 이유

`app` 과 `kp_app` 은 **마이그레이션이 만든다.** 따라서 마이그레이션 전에는 그 역할이 없어
비밀번호를 설정할 수 없다. 반면 `postgres` 는 인스턴스와 함께 존재하고, 마이그레이션이
그것으로 접속하므로 먼저 필요하다.

    uv run python scripts/ops/provision_db_credentials.py pre    # Cloud SQL · 마이그레이션 전
    uv run python scripts/ops/provision_db_credentials.py kp     # 지식 플레인 VM · 전부

## 🔴 `kp` 단계는 다른 데이터베이스, 다른 경로다 (2026-09-04)

지식 플레인은 Cloud SQL 이 아니라 **GCE 자체 호스팅**이다(Cloud SQL 은 Apache AGE 를
지원하지 않는다 · PLAN_34 D34-9). 처음 판은 이것을 잊고 Cloud SQL 에 `kp` 데이터베이스를
만들어 `kp-database-url` 을 거기 가리켰다 — 그 DSN 으로는 `CREATE EXTENSION age` 가 영원히
실패한다. `pre` 단계에서 그 두 줄을 걷어냈고, Cloud SQL 의 `kp` 는 따로 지운다.

VM 에는 Admin API 가 없으므로 경로가 다르다. IAP SSH 터널로 5432 를 로컬에 끌어오고,
superuser 비밀번호는 VM 의 데이터 디스크(root 전용 파일)에서 **SSH 로 읽어 이 프로세스
안에서만** 쓴다. 그 VM 의 신원에는 역할이 하나도 없어 Secret Manager 에 스스로 쓸 수 없고,
그것이 의도다(감사 치명적 #10). 이 단계가 하는 일은 넷이다.

1. `kp_migrations/` 4개를 적용한다(`scripts/db/migrate_kp.py`) — 대상에 `age`·`vector` 가
   있는지 먼저 확인하므로 Cloud SQL 을 가리키면 아무것도 쓰기 전에 멈춘다.
2. 마이그레이션이 평문 `'kp_app'` 으로 만든 역할의 비밀번호를 교체한다.
3. `kp-database-url`(소유자 · 인입 쓰기)과 `kp-app-database-url`(리더)을 넣는다.
4. 터널을 닫는다.

⚠️ `--tunnel-through-iap` 는 `roles/iap.tunnelResourceAccessor` 와 OS Login sudo
(`roles/compute.osAdminLogin`)가 있어야 한다. 프로젝트 소유자는 둘 다 갖는다.

⚠️ 다시 돌리면 비밀번호가 **바뀐다.** 그 단계가 쓰는 DSN 시크릿을 같은 실행에서 함께
갱신하므로 정합성은 유지되지만, 이미 뜬 컨테이너는 새 revision 이 나올 때까지 옛 DSN 을
들고 있다.
"""

from __future__ import annotations

import json
import os
import secrets
import string
import subprocess
import sys
from urllib.parse import quote

PROJECT = os.environ.get("GCP_PROJECT_ID", "").strip()
INSTANCE = "store-os-primary"

#: `app` 역할이 사는 데이터베이스. 마이그레이션 106개가 여기에 적용된다.
STOREOS_DB = "storeos"

#: OKF(외부 지식) LightRAG 4-store 가 사는 데이터베이스. `kp_migrations/` 가 여기에 간다.
KP_DB = "kp"


def gcloud(args: list[str], *, stdin: str | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["gcloud", *args, f"--project={PROJECT}"],
        input=stdin,
        capture_output=True,
        text=True,
        shell=True,
        encoding="utf-8",
        errors="replace",
    )


def fail(message: str) -> None:
    raise SystemExit(f"🔴 {message}")


def private_ip() -> str:
    """인스턴스의 사설 IP 를 실측한다. 하드코딩하면 재생성 때 조용히 어긋난다."""
    result = gcloud(
        ["sql", "instances", "describe", INSTANCE, "--format=json"],
    )
    if result.returncode != 0:
        fail(f"인스턴스를 읽지 못했다: {result.stderr.strip()[:200]}")
    addresses = json.loads(result.stdout).get("ipAddresses", [])
    for entry in addresses:
        if entry.get("type") == "PRIVATE":
            return str(entry["ipAddress"])
    fail("사설 IP 가 없다. 인스턴스가 사설 IP 전용인지 확인한다")
    raise AssertionError("unreachable")


#: URL 예약문자가 아닌 구두점. `-._~` 는 URI 명세의 unreserved 집합이고 그중 `-` 와 `_` 는
#: `string.punctuation` 에도 있어서 아래 두 요구를 동시에 만족한다.
_SAFE_PUNCTUATION = "-_"


def new_password(length: int = 40) -> str:
    """네 가지 문자 종류를 **보장하는** 비밀번호를 만든다.

    🔴 **`secrets.token_urlsafe` 로는 안 된다.** `migrate_storeos.py` 의
    `production_app_password` 가 소문자·대문자·숫자·구두점을 **각각 하나 이상** 요구하는데
    (`all(classes)`), 무작위 생성은 그것을 보장하지 않는다. 확률이 낮을 뿐 0 이 아니므로,
    언젠가 한 번 실패하고 그때 원인을 찾기 어렵다. 그래서 종류마다 하나씩 먼저 넣는다.

    ⚠️ DSN 은 URL 이므로 `@` `:` `/` `?` `#` 가 들어가면 파싱이 어긋난다. 그래서 구두점을
    URI unreserved 집합으로 제한한다. 백분율 인코딩을 피하면 psycopg 의 `conninfo_to_dict`
    가 되읽을 때 값이 달라질 여지도 함께 사라진다.
    """
    alphabet = string.ascii_lowercase + string.ascii_uppercase + string.digits + _SAFE_PUNCTUATION
    required = [
        secrets.choice(string.ascii_lowercase),
        secrets.choice(string.ascii_uppercase),
        secrets.choice(string.digits),
        secrets.choice(_SAFE_PUNCTUATION),
    ]
    rest = [secrets.choice(alphabet) for _ in range(length - len(required))]
    chars = required + rest
    # 필수 문자가 항상 앞 네 자리에 오면 위치가 예측된다. 무작위로 섞는다.
    secrets.SystemRandom().shuffle(chars)
    password = "".join(chars)
    # 자기 점검. 소비하는 쪽과 같은 검사를 여기서 한 번 돌린다.
    assert len(password) >= 24
    assert any(c.islower() for c in password)
    assert any(c.isupper() for c in password)
    assert any(c.isdigit() for c in password)
    assert any(c in string.punctuation for c in password)
    return password


def access_token() -> str:
    result = gcloud(["auth", "print-access-token"])
    if result.returncode != 0:
        fail(f"액세스 토큰을 얻지 못했다: {result.stderr.strip()[:200]}")
    return result.stdout.strip()


def set_password(role: str, password: str, *, token: str) -> None:
    """Cloud SQL Admin API 로 역할 비밀번호를 바꾼다.

    🔒 DB 에 접속하지 않는다. 인스턴스가 사설 IP 전용이라 로컬에서 SQL 을 못 돌리는데,
    Admin API 는 인터넷에서 닿으므로 이 경로만 로컬에서 실행할 수 있다.

    🔴 **gcloud 를 쓰지 않고 REST 를 직접 부르는 이유가 있다.** `gcloud sql users
    set-password` 가 비밀번호를 받는 방법은 둘뿐인데 둘 다 문제가 있다.
    `--password=` 는 값을 **명령줄에 싣는다** — 프로세스 목록에 노출된다.
    `--prompt-for-password` 는 단말을 기대하므로 표준입력으로 밀어 넣는 것이 보장되지
    않는다. REST 본문은 둘 다 피한다.
    """
    import httpx

    response = httpx.put(
        f"https://sqladmin.googleapis.com/v1/projects/{PROJECT}/instances/{INSTANCE}/users",
        params={"name": role},
        headers={"Authorization": f"Bearer {token}"},
        json={"name": role, "project": PROJECT, "instance": INSTANCE, "password": password},
        timeout=60.0,
    )
    if response.status_code >= 400:
        # ⚠️ 본문을 그대로 싣지 않는다. 오류 응답이 요청을 되비추면 비밀번호가 로그에 남는다.
        fail(f"{role} 비밀번호를 바꾸지 못했다: HTTP {response.status_code}")


def put_secret(name: str, value: str) -> None:
    result = subprocess.run(
        ["gcloud", "secrets", "versions", "add", name, f"--project={PROJECT}", "--data-file=-"],
        input=value.encode("utf-8"),
        capture_output=True,
        shell=True,
    )
    if result.returncode != 0:
        detail = result.stderr.decode("utf-8", errors="replace")[:300]
        fail(f"{name} 을 넣지 못했다: {detail}")


def dsn(*, role: str, password: str, host: str, database: str) -> str:
    """`sslmode=require` 를 붙인다. 인스턴스가 `ENCRYPTED_ONLY` 이므로 없으면 거부된다."""
    return (
        f"postgresql://{quote(role, safe='')}:{quote(password, safe='')}"
        f"@{host}:5432/{database}?sslmode=require"
    )


def ensure_database(name: str) -> None:
    listed = gcloud(["sql", "databases", "list", f"--instance={INSTANCE}", "--format=value(name)"])
    if listed.returncode != 0:
        fail(f"데이터베이스 목록을 읽지 못했다: {listed.stderr.strip()[:200]}")
    if name in listed.stdout.split():
        print(f"  {name:10s} 이미 있다")
        return
    created = gcloud(["sql", "databases", "create", name, f"--instance={INSTANCE}"])
    if created.returncode != 0:
        fail(f"{name} 을 만들지 못했다: {created.stderr.strip()[:300]}")
    print(f"  {name:10s} 만들었다")


def stage_pre(host: str, token: str) -> None:
    """마이그레이션이 쓸 관리 자격증명을 세운다.

    `postgres` 는 Cloud SQL 이 주는 가장 높은 역할이다. 마이그레이션은 표를 만들고 RLS 를
    걸어야 하므로 이 역할이 필요하다. 같은 자격증명이 `kp-database-url`(OKF 색인 쓰기)에도
    쓰인다. OKF 행은 테넌트 전역이라 `kp_app` 의 RLS 가 막기 때문이다.
    """
    print("── 데이터베이스 ──")
    ensure_database(STOREOS_DB)
    # 🔴 `kp` 는 여기서 만들지 않는다. 지식 플레인은 GCE 자체 호스팅이고(AGE), Cloud SQL 에
    #    만든 `kp` 는 그 확장을 영원히 갖지 못한다. 그 실수를 한 번 했다(2026-09-03).

    print("\n── postgres 비밀번호 ──")
    password = new_password()
    set_password("postgres", password, token=token)
    print("  바꿨다")

    print("\n── DSN ──")
    put_secret(
        "storeos-migration-dsn",
        dsn(role="postgres", password=password, host=host, database=STOREOS_DB),
    )
    print(f"  storeos-migration-dsn   postgres@{STOREOS_DB}")
    # `kp-database-url` 은 `kp` 단계가 VM 을 가리켜 넣는다. 여기서 넣으면 Cloud SQL 을 가리킨다.

    # 🔴 `app` 역할의 비밀번호는 **여기서 정하고 마이그레이션이 그것을 적용한다.**
    #    `migrate_storeos.py` 의 `provision_production_app_role` 이 이 DSN 에서 비밀번호를
    #    꺼내 `CREATE ROLE app ... PASSWORD` 로 넣고, SCRAM 검증자와 무권한(NOSUPERUSER·
    #    NOBYPASSRLS·NOCREATEDB·NOCREATEROLE·NOREPLICATION)을 되읽어 확인한다.
    #    따라서 이 시크릿은 마이그레이션의 **입력**이지 결과가 아니다.
    app_password = new_password()
    put_secret(
        "storeos-app-dsn",
        dsn(role="app", password=app_password, host=host, database=STOREOS_DB),
    )
    print(f"  storeos-app-dsn         app@{STOREOS_DB}  (마이그레이션이 이 값으로 역할을 만든다)")
    workspace_password = new_password()
    put_secret(
        "storeos-workspace-provisioning-dsn",
        dsn(
            role="workspace_bootstrap", password=workspace_password, host=host, database=STOREOS_DB
        ),
    )
    print(f"  storeos-workspace-provisioning-dsn workspace_bootstrap@{STOREOS_DB}")


# ── 지식 플레인 VM ───────────────────────────────────────────────────────────
KP_INSTANCE = "storeos-kp-db"
KP_ZONE = "asia-northeast3-a"
KP_SUPERUSER_PASSWORD_PATH = "/mnt/kp-data/secrets/superuser_password"
KP_TUNNEL_PORT = 15432


def kp_private_ip() -> str:
    result = gcloud(
        [
            "compute",
            "instances",
            "describe",
            KP_INSTANCE,
            f"--zone={KP_ZONE}",
            "--format=value(networkInterfaces[0].networkIP)",
        ]
    )
    if result.returncode != 0 or not result.stdout.strip():
        fail(f"{KP_INSTANCE} 의 사설 IP 를 읽지 못했다: {result.stderr.strip()[:200]}")
    return result.stdout.strip()


def kp_superuser_password() -> str:
    """VM 의 데이터 디스크에서 superuser 비밀번호를 읽는다. **이 프로세스 안에서만** 산다.

    🔒 시작 스크립트가 첫 부팅에 만들어 root 전용 파일에 둔 값이다. 인스턴스 메타데이터나
    Secret Manager 를 거치지 않는 이유는 `kp_startup.sh.tftpl` 머리말에 있다.
    """
    # ⚠️ Windows 의 gcloud 는 PuTTY(plink)로 SSH 를 열고, 처음 보는 호스트 키에 대해
    #    *"Store key in cache? (y/n)"* 를 **표준입력에서** 기다린다. 이 프로세스는 TTY 가 없으므로
    #    그 자리에서 영원히 멈춘다. IAP 터널 안이라 중간자 위험이 없으므로 검사를 끈다.
    result = gcloud(
        [
            "compute",
            "ssh",
            KP_INSTANCE,
            f"--zone={KP_ZONE}",
            "--tunnel-through-iap",
            "--quiet",
            "--strict-host-key-checking=no",
            "--command",
            f"sudo cat {KP_SUPERUSER_PASSWORD_PATH}",
        ]
    )
    if result.returncode != 0:
        fail(f"VM 에서 superuser 비밀번호를 읽지 못했다: {result.stderr.strip()[-300:]}")
    password = result.stdout.strip()
    if len(password) < 32:
        fail("읽은 superuser 비밀번호가 너무 짧다 — 시작 스크립트가 아직 돌지 않았을 수 있다")
    return password


class _IapTunnel:
    """`gcloud compute start-iap-tunnel` 을 열고 닫는다. 로컬 5432 대신 15432 를 쓴다."""

    def __init__(self) -> None:
        self._proc: subprocess.Popen[bytes] | None = None

    def __enter__(self) -> str:
        import socket
        import time

        self._proc = subprocess.Popen(
            [
                "gcloud",
                "compute",
                "start-iap-tunnel",
                KP_INSTANCE,
                "5432",
                f"--local-host-port=localhost:{KP_TUNNEL_PORT}",
                f"--zone={KP_ZONE}",
                f"--project={PROJECT}",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            shell=True,
        )
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            if self._proc.poll() is not None:
                detail = (self._proc.stderr.read() if self._proc.stderr else b"").decode(
                    "utf-8", errors="replace"
                )
                fail(f"IAP 터널이 바로 죽었다: {detail[-300:]}")
            try:
                with socket.create_connection(("127.0.0.1", KP_TUNNEL_PORT), timeout=1):
                    return f"127.0.0.1:{KP_TUNNEL_PORT}"
            except OSError:
                time.sleep(1)
        fail("IAP 터널이 30초 안에 열리지 않았다")
        raise AssertionError("unreachable")

    def __exit__(self, *_: object) -> None:
        if self._proc and self._proc.poll() is None:
            self._proc.terminate()
            try:
                self._proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self._proc.kill()


def stage_kp() -> None:
    """지식 플레인 VM 의 스키마를 적용하고 역할 비밀번호를 발급한다. 머리말 §kp 참조."""
    sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[2]))
    import psycopg
    from scripts.db.migrate_kp import apply_migrations, assert_knowledge_plane_target

    host = kp_private_ip()
    print(f"지식 플레인 VM {KP_INSTANCE} · 사설 IP {host}\n")

    superuser_password = kp_superuser_password()
    print("── IAP 터널 ──")
    with _IapTunnel() as local:
        # 터널 안에서는 자체 서명 인증서라 검증 없이 암호화만 한다. 컨테이너가 TLS 를 켜므로
        # `sslmode=require` 가 붙는다.
        local_host, local_port = local.split(":")
        admin_local = (
            f"postgresql://postgres:{quote(superuser_password, safe='')}"
            f"@{local_host}:{local_port}/{KP_DB}?sslmode=require"
        )
        print("  열렸다")

        print("\n── 대상 확인 ──")
        assert_knowledge_plane_target(admin_local)
        print("  age · vector 확장이 있다 — 지식 플레인이 맞다")

        print("\n── 마이그레이션 ──")
        applied, skipped = apply_migrations(admin_local)
        print(f"  applied={len(applied)} skipped={len(skipped)}")

        print("\n── kp_app 비밀번호 교체 ──")
        app_password = new_password()
        with psycopg.connect(admin_local, autocommit=True) as conn:
            exists = conn.execute("SELECT 1 FROM pg_roles WHERE rolname = 'kp_app'").fetchone()
            if exists is None:
                fail("kp_app 역할이 없다 — 0002_okf_rls.sql 이 적용되지 않았다")
            # 🔒 비밀번호를 SQL 문자열에 끼워 넣지 않는다. 서버 로그에 문장이 남는다.
            #    `ALTER ROLE` 은 매개변수 바인딩을 받지 않으므로 psycopg 의 sql 모듈로 리터럴을
            #    안전하게 만든다(서버 로그에는 여전히 남을 수 있어 `log_statement` 를 켜지 않는다).
            from psycopg import sql

            conn.execute(sql.SQL("ALTER ROLE kp_app PASSWORD {}").format(sql.Literal(app_password)))
            verifier = conn.execute(
                "SELECT rolpassword LIKE 'SCRAM-SHA-256$%' FROM pg_authid WHERE rolname='kp_app'"
            ).fetchone()
            if not verifier or not verifier[0]:
                fail("kp_app 비밀번호가 SCRAM 검증자로 저장되지 않았다")
        print("  바꿨다 (SCRAM-SHA-256 확인)")

    print("\n── DSN ──")
    put_secret(
        "kp-database-url",
        dsn(role="postgres", password=superuser_password, host=host, database=KP_DB),
    )
    print(f"  kp-database-url         postgres@{KP_DB}  (인입 · 소유자)")
    put_secret(
        "kp-app-database-url",
        dsn(role="kp_app", password=app_password, host=host, database=KP_DB),
    )
    print(f"  kp-app-database-url     kp_app@{KP_DB}  (리더 · RLS 적용)")


def main(argv: list[str]) -> int:
    if not PROJECT:
        raise SystemExit("GCP_PROJECT_ID must name an approved deployment project")
    if len(argv) != 2 or argv[1] not in {"pre", "kp"}:
        print(__doc__, file=sys.stderr)
        return 2
    if argv[1] == "kp":
        stage_kp()
    else:
        host = private_ip()
        token = access_token()
        print(f"인스턴스 {INSTANCE} · 사설 IP {host}\n")
        stage_pre(host, token)
    print("\n비밀번호를 한 번도 출력하지 않았다.", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
