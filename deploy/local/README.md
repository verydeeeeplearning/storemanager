# 로컬 지식 플레인 DB (PG16 + pgvector + Apache AGE)

OKF/RAG-Anything(PLAN_32) 로컬 개발용 Postgres. 운영 토폴로지는 `docs/plans/PLAN_34` A.12(GCE self-host) 참조 — 이 디렉터리는 **로컬 전용**이다.

## 왜 별도 DB인가
운영 state는 Supabase managed PG(`DATABASE_URL`, RLS 보호). 지식 플레인은 **Apache AGE**가 필요한데 Supabase 관리형은 AGE를 못 깔고 pooler와 비호환이라 **분리된 PG**(`KP_DATABASE_URL`)로 둔다. (PLAN_32 §1.3·§1.4)

## 기동
```bash
docker compose -f deploy/local/compose.yaml up -d --build   # 최초 빌드 ~5분
docker compose -f deploy/local/compose.yaml logs -f kp-db   # 기동 확인
```

`.env.local`:
```
KP_DATABASE_URL=postgresql://kp:kp@localhost:5432/kp
```

## 확장 활성화 확인
```bash
docker exec -it storeos-kp-db psql -U kp -d kp -c "\dx"
# vector, age 가 보이면 정상
docker exec -it storeos-kp-db psql -U kp -d kp -c "LOAD 'age'; SET search_path=ag_catalog,public; SELECT * FROM ag_catalog.create_graph('smoke');"
```

## 중지 / 초기화
```bash
docker compose -f deploy/local/compose.yaml down       # 컨테이너만 (데이터 유지)
docker compose -f deploy/local/compose.yaml down -v    # 데이터 볼륨까지 삭제
```

## 주의
- 포트 **5432 직접연결(session mode)** — AGE가 세션 GUC(`search_path=ag_catalog`)를 쓰기 때문. pooler(6543) 사용 금지.
- 비밀번호 `kp/kp`는 **로컬 전용**. 운영은 Secret Manager 런타임 주입(PLAN_34 §3.6).
- AGE 버전은 `kp-db/Dockerfile`에서 `release/PG16/1.5.0`로 핀. PLAN_32 P0 lockfile과 정합 확인 필요.
- 이 이미지는 임베딩/parser를 포함하지 않는다(별도 ingest worker). 1차 임베딩은 OpenAI API(`OPENAI_API_KEY`).
