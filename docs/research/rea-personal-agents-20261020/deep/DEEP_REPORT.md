# Meta Muse와 Instinct 상세 역공학

2026-10-20 · 공개 배포 코드·소스맵·호출 연결·합성 입력 실행

**첫 분석보다 깊게 들어가 세션 교체, VM 복구, 대화 재연결, 전송 여부가 불명확할 때의 처리, 승인 요청의 버전 검사를 복원했습니다.** 가장 큰 추가 자료는 Muse가 공개 배포한 소스맵입니다. Instinct에서는 압축 이름의 import/export를 연결하고, 요청 스키마와 실제 화면 코드를 따로 읽었습니다.

새로 확인한 핵심은 두 가지입니다. Muse의 클라이언트는 늦게 도착한 응답이 새 세션이나 새 VM 선택을 덮어쓰지 못하도록 여러 버전을 확인합니다. Instinct의 클라이언트는 대화 변경 알림을 받은 뒤 서버 이력을 다시 읽어 화면을 복구합니다. 이 코드들은 관측 가능한 클라이언트의 책임입니다. 서버의 장기 기억·계획·예약 실행·외부 효과 복구가 같은 방식으로 구현됐다고 확대할 수는 없습니다.

**이번에 확보한 근거**

| 근거 | 확보·분석 범위 | 한계 |
|---|---|---|
| Muse 소스맵 | 기존 스크립트의 `sourceMappingURL` 41개를 그대로 따라가 HTTP 200 응답을 받았습니다. `sourcesContent`에서 외부 라이브러리를 제외한 프로젝트 소스 385개를 복원했습니다. | 전체 저장소가 아닙니다. 같은 소스가 여러 맵에 들어 있어 출현 횟수는 401개입니다. 일부 원문은 여전히 축약되어 있습니다. |
| Instinct 배포물 | 진입 번들이 명시한 모듈을 포함해 96개 스크립트를 모았습니다. | 로그인·기능 플래그를 통과한 화면의 실제 실행과 구분합니다. |
| Instinct 계약 목록 | 정적인 GraphQL 문서 124개: query 45개, mutation 79개입니다. | 서버 전체 스키마나 호출 성공 횟수가 아닙니다. 이 요청들을 서버에 재생하지 않았습니다. |
| 큰 진입 번들 | Babel parser로 전체 구문 트리를 읽어 선언 바인딩 3,174개, export 196개, 다른 파일에서 main을 가져오는 import 755개를 연결했습니다. | 첫 분석에서 실패한 REA 전체 의미 분석을 성공시켰다는 뜻은 아닙니다. 구문·이름 연결을 별도로 복원했습니다. |
| REA 추가 분석 | Muse 핵심 소스 7개, Instinct 핵심 모듈 8개를 선택 분석했습니다. Muse privacy fetch의 정적 관계도 추적했습니다. | 미선택 소스·동적 호출·분석 상한 때문에 그래프는 부분 결과입니다. |
| 합성 입력 실행 | 배포 코드에서 추출한 일부 함수와 타입을 제거한 Muse 소스에 대해 14개 검사가 통과했습니다. | 브라우저·서버·Agent 모델을 포함한 검사가 아닙니다. 외부 요청은 실행하지 않았습니다. |

아래 `D01`~`D14`, `C01`~`C11`은 [코드 근거 색인](deep-source-index.json)의 항목입니다. 색인에 파일·SHA-256·원본 바이트 범위 또는 함수 위치, Muse 원본 소스맵과의 연결을 남겼습니다. [GraphQL 문서 목록](instinct-graphql-inventory.json)과 [main 이름 연결](instinct-main-ast-index.json)도 별도로 보존했습니다.

**첫 분석에서 정정한 부분**

Instinct의 풍부한 history 스키마를 곧바로 ‘도구 진행·승인 내역을 모두 표시하는 화면’으로 해석할 수 없습니다. 변환 코드는 도구·상호작용·오류 등을 만들지만, 현재 `/agent`의 최종 화면은 메시지·초안·두 종류의 데스크톱 실패 알림만 남깁니다. 일반 도구·승인 항목은 여기서 빠집니다. 이 필터를 원본 코드 그대로 합성 입력에 적용해 확인했습니다. `D07`

또한 `wakeId`는 메시지 응답 스키마에 있으나 현재 전송 hook은 이를 사용하지 않습니다. `pendingInteractionId`와 `pendingTurnStartedAt`도 조회된다는 사실만으로 사용자 승인 대기나 전송 제어에 사용된다고 볼 수 없습니다. 반면 `ingressEventId`는 실제 화면의 메시지 중복 제거에 쓰입니다. `D02`, `D03`, `D06`

**Instinct의 메시지 한 건이 지나가는 경로**

```mermaid
sequenceDiagram
    participant U as 사용자
    participant C as 웹 클라이언트
    participant G as GraphQL
    participant E as 이벤트 스트림
    C->>G: 지속 대화 가져오기 또는 생성
    C->>G: 대화 이력 조회
    U->>C: 메시지 입력
    C->>C: 임시 메시지 표시와 pendingText 보관
    C->>G: source APP · message · draftEdits
    G-->>C: chatId · wakeId · ingressEventId
    C->>C: 임시 메시지에 ingressEventId 연결
    E-->>C: chat.changed
    C->>G: 100 ms 묶음 처리 후 이력 재조회
    C->>C: ID로 병합하고 임시 메시지를 서버 메시지로 교체
```

이 그림은 클라이언트 코드에서 연결한 흐름입니다. GraphQL 서버가 실제로 어떤 Agent·큐·worker를 호출하는지는 포함하지 않습니다.

| 단계 | 복원한 구현 | 중요한 해석 |
|---|---|---|
| 접근 | 인증 후 `agent_chat` 또는 `mobile_chat` 기능 플래그를 확인합니다. 조건을 충족하지 못하면 workspace로 이동합니다. `D01` | 번들이 공개되어 있어도 해당 기능이 모든 계정에 열려 있다는 뜻은 아닙니다. 서버 권한 검사도 별도로 확인해야 합니다. |
| 대화 준비 | `getOrCreatePersistentChat(source: APP)`를 호출하고 15초 동안 기다립니다. 최초 history를 가져오기 전에는 메시지를 보내지 않습니다. `D02` | 대화 존재와 화면의 초기 데이터 준비를 구분합니다. |
| 전송 | 입력을 trim하고 직접 계산한 UTF-8 크기를 256 KiB로 제한합니다. 중복 클릭은 ref로 막습니다. 전송 input은 `source`, `message`, `draftEdits`입니다. `D03` | 이 input에는 chatId나 클라이언트 멱등 키가 없습니다. 이것만으로 서버의 중복 방지가 없다고 판단할 수는 없습니다. |
| 접수 확인 | 응답의 `ingressEventId`를 임시 메시지에 연결합니다. 같은 접수 ID가 서버 이력에 나타나면 임시 항목을 교체합니다. `D03`, `D06` | 접수와 도구 실행 완료는 다릅니다. |
| 실시간 갱신 | SSE에서 현재 대화의 `chat.changed`만 골라 100 ms 동안 묶고 history를 다시 요청합니다. `D04`, `D05` | 답변 토큰을 그대로 표시하는 스트림이 아닙니다. 서버 이력이 화면 복구의 기준입니다. |
| 재연결 | 일반 재연결은 1초, HTTP 429 뒤에는 30초를 기다립니다. 다시 연결되거나 탭이 보이면 history를 재조회합니다. `D05` | 서버 작업을 다시 실행하는 재시도가 아니라 조회·연결의 재시도입니다. |
| 스트림 정리 | ready-state 활동이 65초 동안 없으면 연결을 종료하는지 5초 간격으로 검사합니다. 응답 문자열이 262,144 UTF-16 코드 단위에 이르러도 정리합니다. `D04` | 앞의 메시지 입력 256 KiB 제한과 단위가 다릅니다. 이 값들은 Agent 실행 timeout이 아닙니다. |
| 이력 병합 | event ID로 Map을 갱신하고 ID 문자열 순서로 정렬합니다. 새 응답에서 빠진 기존 `readAt`은 유지합니다. `D06` | `createdAt` 정렬이 아닙니다. 서버 ID의 시간 순서 성질은 이번에 확인하지 못했습니다. |

전송 상태는 입력창에서도 따로 관리합니다. 저장 키에 API URL·사용자 ID·대화 ID를 넣고 `{text, editorState, pendingText}`를 보관합니다. 전송을 시작하면 원문을 `pendingText`에 옮깁니다. 실패하면 사용자가 새로 적은 글과 원문을 복구합니다. 페이지가 다시 열렸는데 `pendingText`가 남아 있으면 ‘전송 여부를 확인하지 못함’으로 처리하며 **자동 재전송하지 않습니다.** ACK를 잃었을 때 재전송이 중복 효과를 만들 수 있다는 문제를 클라이언트 수준에서 피하는 방식입니다. 서버의 실제 멱등성은 미확인입니다. `D09`

초안 편집도 두 상태로 나뉩니다. 필드를 바꾸면 400 ms 뒤 서버에 저장하고, 다음 메시지를 보낼 때 아직 전달하지 않은 편집을 `draftEdits`에 담습니다. 저장 성공한 편집만 별도 전달 기록에 넣습니다. 탭이 숨겨질 때의 keepalive 저장은 실패를 무시하므로 성공을 확인할 수 없습니다. **필드 저장과 Agent에게 편집을 전달하는 일은 같은 이벤트가 아닙니다.** `D08`

이력 변환의 `completed`도 주의해서 읽어야 합니다. tool response가 있으면 완료 형태로 만들면서 오류 여부를 별도 보관합니다. tool response가 없어도 사용자 상호작용 응답을 앞선 도구의 표시용 결과로 합성하는 분기가 있습니다. 합성 입력에서 사용자가 거절한 응답도 `completed`와 `isError:false`가 되는 것을 확인했습니다. 이는 UI 변환 규칙이며, 서버가 거절을 성공 처리한다는 증거가 아닙니다. 일반 도구 항목은 현재 `/agent`의 최종 화면에서 표시되지 않습니다.

**Instinct의 승인과 관계 변경**

| 대상 | 확인한 동작 | 아직 확인하지 못한 것 |
|---|---|---|
| Vault 요청의 신원 | token으로 요청을 조회하고 로그인 필요·다른 계정·찾을 수 없음을 나눕니다. 계정 전환 후 원래 경로로 돌아와 다시 조회합니다. `D10` | token의 난수성, 만료 시간, 서버의 단일 사용 강제 |
| Vault 승인 | 서버가 조회해 준 요청에 `token + decision`만 보냅니다. scope와 site를 승인 mutation에서 다시 지정하지 않습니다. `D10` | 일회 승인의 원자적 소모와 영구 승인의 철회 범위 |
| Vault 범위 | SITE는 사이트 사용, SANDBOX는 Agent 컴퓨터로 값 복사입니다. SITE는 일회 허용, SANDBOX는 계속 허용이 주 버튼입니다. `D10` | 복사된 값의 실제 소비·삭제·회수 |
| 승인 이후 | 승인 시 같은 자리에서 재개하고, 거부 시 다른 방법을 찾는다는 안내를 표시합니다. `D10` | 실제 재개·대안 탐색은 화면 문구만으로 입증되지 않습니다. |
| 신뢰 요청 | URL의 generation을 검사하고 현재 요청의 generation과 다르면 변경된 요청으로 표시합니다. `REQUEST_CHANGED` 오류도 따로 처리합니다. `D11` | 서버의 원자적 비교·갱신 여부 |
| 관계 변경 | accept·decline·remove·block은 `id + generation`, unblock은 `id + decisionGeneration`을 보냅니다. `D12` 및 관련 모듈 | Agent 간 실제 메시지 허용 범위 |
| 일시 중지된 연결 | Agent 간 연결이 paused이면 accept를 비활성화합니다. 연결을 켜는 mutation과 refresh가 필요하며 decline은 가능합니다. `D11` | 화면 밖 호출에서도 같은 정책을 강제하는지 |
| 그룹 신뢰 | 먼저 현재 요청을 확보한 뒤 반환받은 새 request ID와 generation으로 결정합니다. `D13` | 두 단계 사이 장애와 중복 재시도 처리 |

Vault 입력 페이지는 재조회 시 사용자가 쓰던 값을 덮지 않도록 ref에 입력 상태를 둡니다. 최초의 정상 응답에서만 초기값을 채우며, 이 경로에는 값의 localStorage 저장이 없습니다. 서버가 요청한 field key만 제출하고, 사이트 변경은 기존·선택 집합의 차이로 보냅니다. 이는 클라이언트 계약이며 서버 검증을 대체하지 않습니다.

현재 스키마에는 Vault token의 `expiresAt`이 없습니다. 다른 파일의 1시간 TTL은 1Password 복귀 목적지를 저장하는 기간이므로 Vault 요청 만료 시간으로 인용하면 안 됩니다.

추가로, 신뢰 링크의 알 수 없는 상태값은 `INVALID`로 바꾸지만 요청 결과의 알 수 없는 outcome은 `SENT`로 바꾸는 코드가 있습니다. 따라서 이 화면의 ‘전송됨’도 서버 결과와 대조해야 합니다. 이는 클라이언트 표시 규칙이며, 실제 잘못된 응답이 발생했다는 관측은 아닙니다. `D14`

**Muse의 세션·VM 교체·키 처리**

이 부분은 9월의 공식 소개를 재요약한 것이 아닙니다. 10월 20일 공개 소스맵에 포함된 함수의 실제 분기를 읽었습니다. 다만 **CVM 코드를 배포했다는 사실은 해당 계정에서 Confidential VM이 활성화됐다는 증거가 아닙니다.** 일반 VM과 confidential VM, rollout 설정과 진행 중인 전환을 나누는 코드가 있습니다.

| 메커니즘 | 복원한 코드의 동작 | 왜 필요한가 |
|---|---|---|
| 이전 세션의 늦은 응답 배제 | 요청 시 세션 객체를 캡처합니다. 인증 복구 결과가 돌아왔을 때 객체가 바뀌었으면 취소 결과로 바꿉니다. `C01` | 이전 계정의 오류가 새 로그인 상태를 종료하지 못하게 합니다. |
| 순서 있는 종료 | 보호된 React 화면을 먼저 내리고, 앞선 정리를 기다린 뒤 자격증명과 영속 상태를 정리합니다. logout 요청에는 session binding을 넣습니다. 409이면 새 쿠키로 다시 로그아웃하지 않고 reload합니다. `C01` | 화면·오래된 비동기 작업·현재 계정의 정리 순서를 맞춥니다. |
| 자격증명 세대 | owner 또는 session binding이 바뀌면 `credentialGeneration`을 올립니다. 서명 키와 lease를 정리하며, 정리 중에는 유효한 generation을 주지 않습니다. `C02` | 정리 전 캡처한 키·연결 문맥을 이후에 쓰지 못하게 합니다. |
| 원복구 비밀과 파생 키 분리 | 32바이트 복구 비밀을 WebCrypto의 비추출 HKDF 키로 가져옵니다. VM 식별자를 포함한 HKDF로 별도의 256비트 키를 파생합니다. `C03` | 원복구 비밀의 비추출 보관과 VM별 파생 키 생성은 다른 보장입니다. 파생 결과는 byte 배열로 반환됩니다. |
| CVM 흐름 조정 | 새 등록·기존 등록·unlock·reset switch·reconnect를 revision과 상태로 조정합니다. 서버가 전환을 접수했는지도 따로 둡니다. `C04` | 연결 해제 이벤트가 사용자가 진행하던 전환을 다른 흐름으로 덮어쓰지 못하게 합니다. |
| 최초 배정 pin | 선택한 chip ID 두 개와 nonce를 저장한 뒤 다시 읽어 확인합니다. 폐기할 때 삭제만 하지 않고 retired 표식을 남깁니다. `C05` | 늦은 callback이 끝난 배정 선택을 복원하지 못하게 합니다. |
| VM 교체 claim | `[ownerId, envId, attemptId]`로 claim을 저장합니다. 기존 claim을 우선 재사용하고 nonce와 disposition을 확인합니다. `C06` | 여러 탭이 같은 시도에서 서로 다른 VM 교체를 제안하는 일을 줄입니다. |
| 상태 되돌림 방지 | terminal 상태를 되돌리지 않고 `accepted → pending`도 금지합니다. 손상된 claim을 자동 삭제·재생성하지 않습니다. `C06` | 이전 요청이 이미 접수됐는데 새 요청을 만들 수 있기 때문입니다. |
| allowlist 재검증 | 저장된 marker는 `syntax_only`입니다. 검증 함수를 다시 거치며 새 claim은 재검증을 요구합니다. transaction에서도 검증한 artifact와 같은지 확인합니다. `C07` | 브라우저 저장소에 들어 있다는 사실만으로 신뢰하지 않습니다. 검증 함수 본체는 이번 소스 집합에 없습니다. |
| 키 전달 문맥 | owner·session binding·credential generation·identity revision을 결속합니다. 교체 중에는 inventory revision과 trust 객체도 확인합니다. `C08` | 오래된 handshake나 이전 effect의 cleanup이 새 시도를 간섭하지 못하게 합니다. |

```mermaid
flowchart LR
    A["현재 로그인과 VM 선택"] --> B["세션·자격증명·목록 버전 캡처"]
    B --> C["비동기 연결 또는 교체 요청"]
    C --> D{"응답 시에도 같은 문맥인가"}
    D -->|"예"| G{"nonce와 상태 전이 조건을 충족하는가"}
    D -->|"아니오"| F["취소 또는 오래된 결과로 처리"]
    G -->|"예"| E["현재 시도의 상태에 적용"]
    G -->|"아니오"| F
```

특히 VM 교체 claim의 손상 상태를 보존하는 설계가 주목할 만합니다. 손상된 로컬 기록을 지우면 깨끗해 보이지만, 이미 외부 요청이 접수됐다면 같은 효과를 다시 만들 수 있습니다. 이 코드에서는 불확실한 기록을 남겨 다음 처리를 제한합니다. Store OS의 응답 불명 주문·발주 복구를 검토할 때도 같은 질문을 적용할 수 있습니다. 이는 우리 제품에 대한 설계 제안이며 현재 발주 구현의 결함 판정은 아닙니다.

**Muse의 개인정보 전송과 telemetry 경계**

`createHatchPrivacyTransportFetch()`는 허용한 HTTPS URL과 GET/POST 조합을 정확히 비교합니다. 사용자정보·query·fragment가 붙은 URL을 거부하고, `credentials:"omit"`, `referrerPolicy:"no-referrer"`, `redirect:"error"`를 요구합니다. GET은 정해진 accept 헤더 하나, POST는 정해진 accept와 content-type 두 개만 받습니다. 검사를 마친 POST에 내부 VIP 헤더를 추가합니다. Sentry가 fetch를 계측하기 전에 원래 fetch를 보관하는 초기화도 있습니다. `C09`

이 함수를 복원한 그대로 합성 endpoint와 가짜 fetch에 연결했습니다. 정상 GET·POST는 가짜 fetch에 도달했고, 자격증명 포함·추가 query·다른 URL·추가 헤더·호출자가 미리 넣은 VIP 헤더는 도달 전에 거절됐습니다. **정해진 요청 계약이 실제 함수 분기에서 강제되는 것**을 확인한 검사입니다. OHTTP 암호화·relay 서버·전체 브라우저 동작을 확인한 검사는 아닙니다.

telemetry 정책은 별도로 읽어야 합니다. 현재 confidential VM, 기억된 confidential VM, 직전 연결이 confidential VM인 경우 등을 억제합니다. 그러나 그 이력이 없는 최초의 미확정 VM 상태까지 전부 차단하는 것은 아닙니다. 따라서 주석만 보고 ‘VM 종류가 미확정이면 모든 telemetry를 차단한다’고 쓰면 부정확합니다. 실제 분기가 주석보다 좁습니다. 이 내용은 정적 분석이며 데이터가 실제로 전송됐다는 관측은 아닙니다. `C10`

**로컬에서 실행한 14개 검사**

| 대상 | 확인한 내용 | 검사 수 |
|---|---|---:|
| Instinct 이력 | ID 정렬, 기존 읽음 시각 보존 | 2 |
| Instinct 접수 확인 | ingress ID에 따른 임시 메시지 교체, 아직 확인되지 않은 메시지 유지 | 2 |
| Instinct 표시 | 도구 오류 보존, 상호작용 응답의 표시용 변환, 실제 화면의 표시 항목 제한 | 3 |
| Muse privacy fetch | 정상 config·relay, 자격증명·query·외부 URL·추가 헤더·직접 지정한 VIP 헤더 거절 | 7 |
| 합계 | 모두 통과 | **14** |

결과는 [controlled-replay.json](controlled-replay.json), 실행 코드는 [replay-client-contracts.cjs](replay-client-contracts.cjs)에 있습니다. 원본 함수의 위치와 해시를 결과에 남겼습니다. Instinct는 선택한 원본 JS 함수를, Muse는 source map 코드에서 타입과 모듈 경계만 제거한 함수를 실행했습니다. 서버 응답은 없고 fetch는 대역입니다.

REA의 process capture는 이 Windows 환경에서 자식 프로세스 정리 보장 미지원으로 거절됐습니다. 같은 로컬 검사를 기존 Node.js v22.20.0으로 실행했습니다. 따라서 이 14개를 ‘REA가 기록한 실제 제품 runtime trace’라고 부르지 않습니다. 첫 검사 도구는 화면 투영에서 상수 참조를 놓쳐 실패했고, 실제 `flatMap` 함수와 상수 연결을 읽어 수정했습니다. 제품 코드나 기대 동작을 고쳐 통과시킨 것이 아닙니다.

**Store OS에 가져갈 구체적인 판단**

1. **오래된 결과를 버릴 기준을 실행 문맥에 넣습니다.** Muse의 세션 객체·generation·revision·nonce처럼, 현재 위임·계획·입력·시도와 응답이 여전히 맞는지 확인해야 합니다. 이름이나 파일 구조를 복제할 필요는 없습니다.
2. **전송 불명과 미전송을 구분합니다.** Instinct는 페이지 복구 시 전송을 자동 반복하지 않습니다. Store OS의 외부 효과는 원래 식별자로 조회·대사하고 나서 후속 행동을 선택해야 합니다.
3. **완료 표시의 근거를 분리합니다.** 접수 ACK, UI reducer의 completed, 공급자 수락, 업무 완료는 같은 사실이 아닙니다. 사용자 화면이 무엇을 근거로 완료라고 표시했는지 trace와 대조해야 합니다.
4. **손상된 기록을 지워 재시작하기 전에 외부 효과를 확인합니다.** Muse의 교체 claim처럼, 이전 요청이 접수됐을 가능성이 있으면 불확실성을 보존해야 합니다.
5. **정정·철회는 현재 상태와 늦은 응답까지 다룹니다.** 화면의 버튼 비활성화만으로 끝내지 않고 실제 실행 직전의 권한·버전 검사로 이어야 합니다.

이 제안은 [W의 제품 기억](<C:/Users/aquap/.codex/worktrees/plan70-phase6/내 가게 매니저/MEMORY.md>)과 연결할 검토 기준입니다. Store OS의 제품 코드·SPEC·운영 권한을 변경하지 않았습니다.

**남은 경계와 다음에 필요한 증거**

| 아직 모르는 것 | 공개 코드만으로 알 수 없는 이유 | 필요한 자료 |
|---|---|---|
| 장기 기억 추출·검색·정정·충돌 해결 | 확보한 파일은 브라우저에 전달되는 코드입니다. server memory 구현은 포함되지 않습니다. | 해당 기능의 실제 입력·사용된 기억 근거·출력, 또는 서버 배포물 |
| Agent 계획·재계획과 도구 선택 | GraphQL과 이력 소비 코드는 요청·결과의 표면입니다. 모델 실행 루프는 보이지 않습니다. | 로그인 계정의 대표 업무 관측과 연결 가능한 실행 기록 |
| 예약 실행·worker·업무 중복 방지 | `wakeId`와 예약 관련 이름은 구현 전체를 설명하지 않습니다. | 접수→깨우기→실행→효과 확인의 같은 ID 흐름 |
| 권한·token의 서버 강제 | UI의 generation·scope 검사는 서버 transaction을 증명하지 않습니다. | 허용된 시험 환경의 오래된 요청·동시성·철회 사례 |
| CVM 실제 활성화와 원격 검증 | 클라이언트 코드와 rollout 분기는 확보했지만 원격 handshake는 실행하지 않았습니다. | 해당 계정의 VM 유형과 검증 가능한 연결 기록 |
| 네이티브 앱 | Muse 공개 다운로드 경로는 HEAD·GET 모두 403이었습니다. Instinct 다운로드 화면은 계정의 기능 플래그를 검사합니다. | 정상 제공 경로로 확보한 앱 패키지 또는 연결 가능한 실행 환경 |

이 조사는 로그인 없이 확보한 코드 범위에서 수행했습니다. 비공개 API를 재생하거나 로그인·기능 플래그를 우회하지 않았습니다. 서버 구현을 보지 못한 곳은 추측으로 채우지 않았습니다. 이전 보고서의 약관 관련 범위도 유지합니다.

**재현에 사용할 파일**

| 파일 | 내용 |
|---|---|
| [muse-map-acquisition.json](muse-map-acquisition.json) | 실제 요청한 소스맵 URL·결과·해시 |
| [muse-source-provenance.json](muse-source-provenance.json) | 복원 소스와 source map section·source index의 연결 |
| [instinct-complete-acquisition.json](instinct-complete-acquisition.json) | 96개 스크립트의 최초·후속 취득 근거 |
| [deep-source-index.json](deep-source-index.json) | 이 보고서의 D/C 근거 25개 |
| [instinct-graphql-inventory.json](instinct-graphql-inventory.json) | 124개 정적 요청 문서 |
| [instinct-main-ast-index.json](instinct-main-ast-index.json) | main과 기능 모듈 사이의 압축 이름 연결 |
| [controlled-replay.json](controlled-replay.json) | 합성 입력 검사 14개와 원본 함수 위치 |
| [rea-deep-index.json](rea-deep-index.json) | REA 결과·미확인 질문·부분 분석 한계 |
| [rea-deep-evidence.json](rea-deep-evidence.json) | 이번 REA 원본 기록 6개와 미확인 질문 1개 |
| [deep-validation.json](deep-validation.json) | 파일 해시·소스맵 복원·발췌 위치·링크 확인 |

Muse 선택 분석의 부모 ID는 `ev_d5677c23ede06b6f39edc39c5e3a0f117bc5444c5751857b0044072aaeff31e3`, privacy fetch 관계 추적은 `ev_341d38f7eeb998bea281b9e2992e180d89d6c97a782f03e8f0c9efb98a13cde0`입니다. Instinct 선택 분석의 부모 ID는 `ev_0b24588332bebe0f78182896186daa355af44c312fbc20ec03caf69b460c6423`입니다. 서버의 기억·예약·복구 질문은 `unk_fa6b0a9bb1762ebe9e3d12aae13ce72da85d2840c460dca0bed6f21cec731fff`로 남겼습니다.
