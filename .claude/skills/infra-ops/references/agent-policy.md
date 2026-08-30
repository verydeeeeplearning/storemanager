# 에이전트 권한 정책

**AI에게 무엇을 맡기고 무엇을 막을지가 인프라 설계의 일부다.**
`.claude/settings.local.json`을 프로젝트 성숙도와 환경에 맞춰 만든다.

---

## 1. 기본 형태

```json
{
  "permissions": {
    "deny": [
      "Bash(kubectl delete *)",
      "Bash(terraform destroy *)"
    ],
    "ask": [
      "Bash(kubectl apply * --context *prod*)"
    ]
  }
}
```

---

## 2. ★ 가장 중요한 주의 — `ask`가 후속 작업을 막는다

**`ask` 목록에 이후 작업에 꼭 필요한 명령을 넣지 않는다.**

세션이 규칙을 캐시하기 때문에, 정책 파일을 지운 뒤에도 그 명령이 **승인 대기 상태로
무기한 멈출 수 있다.** 그러면 그 뒤의 모든 작업이 조용히 정지한다.

특히 위험한 후보:
- 패키지·차트 설치 명령 (`helm install/upgrade` 계열)
- 빌드·푸시 명령
- 상태 조회 명령

**정책을 만든 뒤 반드시 후속 작업 명령과 대조한다.**

```
정책 검증
  - [ ] deny 목록이 앞으로 할 작업을 막지 않는가
  - [ ] ask 목록에 반복 실행이 필요한 명령이 없는가
  - [ ] JSON 문법이 유효한가 (문법 오류면 정책이 통째로 무시된다)
```

문법 오류가 나면 정책이 **적용되지 않은 채로 조용히 넘어간다.** 반드시 파싱 검증을 한다.

---

## 3. 성숙도별 권장

### 초기 (혼자·dev만)
정책을 만들지 않는다. 마찰만 는다.
다만 파괴적 명령 한 줄만 막아둔다.

```json
{ "permissions": { "deny": ["Bash(terraform destroy *)"] } }
```

### 팀 도입 후 (dev + stg)
```json
{
  "permissions": {
    "deny": [
      "Bash(terraform destroy *)",
      "Bash(kubectl delete namespace *)"
    ],
    "ask": [
      "Bash(*node-pool* delete *)"
    ]
  }
}
```

### 프로덕션 운영
prod 컨텍스트를 대상으로 하는 변경 명령을 전부 막고, 변경은 GitOps로만 흐르게 한다.

```json
{
  "permissions": {
    "deny": [
      "Bash(kubectl * --context *prod* delete *)",
      "Bash(kubectl * --context *prod* apply *)",
      "Bash(terraform * -var-file=*prod*)"
    ],
    "ask": [
      "Bash(*node-pool* delete *)"
    ]
  }
}
```

---

## 4. GitOps 환경에서의 안전망

`control_plane: gitops`면 **정책이 뚫려도 컨트롤러가 되돌린다.** 이게 실질적인 안전망이다.
다만 되돌아오기까지 시간이 걸리고, 그 사이 서비스에 영향이 갈 수 있으므로 정책은 여전히 필요하다.

정책을 만들 때 이 순서로 생각한다.

```
1차 방어  정책 (deny/ask)        — 즉시, 그러나 우회 가능
2차 방어  GitOps selfHeal        — 수 분, 확실
3차 방어  삭제 보호·백업          — 데이터에만, 최후
```

**세 층이 다 있어야 한다.** 정책만 믿지 않는다.

---

## 5. 정책에 넣지 않는 것

- **조회 명령** — 막아서 얻는 게 없다. 오히려 진단이 느려진다
- **너무 넓은 와일드카드** — `Bash(kubectl *)`처럼 막으면 아무것도 못 한다
- **되돌릴 수 있는 작업** — 마찰만 늘고 안전은 안 는다

---

## 6. 정책 되돌리기

체험·테스트로 정책을 만들었다면 **되돌린 것까지 확인한다.**

```
- [ ] settings.local.json을 지웠는가
- [ ] 백업 파일(.bak 등)이 남아 있지 않은가
- [ ] 지운 뒤 실제로 명령이 다시 동작하는가  ← 캐시 때문에 안 될 수 있다
```

세 번째가 핵심이다. 파일을 지워도 세션이 규칙을 기억하고 있으면 여전히 막힌다.
그럴 땐 세션을 새로 시작해야 한다.
