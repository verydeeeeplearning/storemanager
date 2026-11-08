# F027 Agent 연결 전 확인

확인일은 2026-10-19입니다. W의 전체 검사 후보 `tax-private-w-candidate-v1.json`을 읽고 확인했습니다. 이 문서는 구현·실제 Agent 실행·수신 trace 인수 결과가 아닙니다. 전체 검사 중 W의 보호 소스는 수정하지 않았습니다.

## 현재 코드에서 확인한 것

| 확인한 사실 | 근거 | 구현에 미치는 영향 |
|---|---|---|
| 세무 원본의 HTTP 저장·보관 재시도·증빙·준비본·반환 경로를 W에 통합했습니다. | `tax-private-w-merge-v2.json`, W 관련 검사 398개와 웹·브라우저 근거 | 기존 원본 원장과 준비본 코드를 재사용합니다. 별도 세무 저장소·잡·파일 파서를 다시 만들지 않습니다. |
| Agent 도구 목록에는 세무 원본·준비본 도구가 없습니다. | `src/domain/services/manager_workload_catalog.py`, `src/infrastructure/composition/manager_agent.py` | API 구현과 Agent가 사용할 수 있는 행동을 구분해야 합니다. |
| 현재 native `F05` 경로는 `mon02`, `manager_margin_evidence`, `manager_margin_compute`이며 결과 사실은 `result:margin_assessment`입니다. | `src/domain/services/manager_workload_catalog.py` | API의 F05 이용 권한과 세무 업무의 실행 목적을 같은 것으로 취급하지 않습니다. 마진 업무가 세무 원본을 읽거나 세무 준비본을 마진 결과로 종결하지 않게 업무·결과 계약을 먼저 연결해야 합니다. |
| `TaxHandoffActor`는 테넌트·접수자·역할·선택 매장만 담습니다. | `src/domain/interfaces/ports/tax_handoff.py` | 현재 멤버십·유료 권한의 통과만으로 Case·lease·현재 위임의 통과를 주장할 수 없습니다. 모델이 Actor를 만들게 하지 않습니다. |
| native 재고 실행은 `PostgresManagerDerivedTasks.command` 안에서 현재 원천·Case·동결 runtime identity·lease를 대조합니다. | `src/infrastructure/persistence/manager_inventory.py`, `manager_derived_tasks.py` | 세무 실행도 이 검증 경로와 같은 transaction에서 현재 행동 위임을 검사해야 합니다. 실행 전에 한 번 검사하고 별도 transaction의 저장을 무조건 허용하는 방식은 충분하지 않습니다. |
| 원본 저장은 입력 커밋과 실제 보관 확인을 나누고 각 단계에서 현재 권한을 확인합니다. | `src/infrastructure/persistence/tax_handoff_packets.py` | Agent 경로도 저장 재시도 직전의 lease·현재 위임을 다시 확인해야 합니다. 중간 철회 뒤 새로운 보관·전달 효과를 만들지 않습니다. |
| DCM-006은 세무 문서와 위임된 세무 자료를 restricted로 분류하고 모델 전송을 deny로 고정합니다. | `docs/specs/data-classification.md` DCM-006 및 ModelGateway 강제 규칙 | 원본 본문·base64·ZIP을 도구 인자나 모델·trace 본문으로 보내지 않습니다. 파일명 등 메타데이터도 허용된 투영인지 별도로 확인해야 하며, 원본 API 응답 전체를 모델에게 반환하는 것으로 해결하지 않습니다. |

F027의 목표는 기간 증빙 확보·누락과 정정·불변 패킷·허용 수신자 전달·수령과 추가 요청·보완 및 종결입니다. 현재 준비본 저장을 수령 확인이나 전문가 검토의 완료로 바꾸지 않습니다. 기준은 `docs/design/store-os-autonomous-feature-contracts-20261015.md`의 F027입니다.

## 공식 문서와 설치 API 대조

[LangChain Tools 공식 문서](https://docs.langchain.com/oss/python/langchain/tools)는 `ToolRuntime`을 통해 문맥과 도구 호출 식별자를 주입하고 그 인자를 모델 스키마에서 감추는 방법을 설명합니다. 기존 Store OS 도구도 이 방식과 `StoreOsContext`를 사용합니다.

현재 설치본은 LangChain 1.3.15, core 1.5.4, LangGraph 1.2.11, Deep Agents 0.7.5입니다. `uv run`으로 `ToolRuntime`, `Runtime`, `StructuredTool.from_function`을 직접 확인했습니다. 합성 도구를 구성한 뒤 모델 스키마에 `reference`만 있고 `runtime`이 없는 것을 확인했습니다. 결과는 `tax-agent-runtime-probe-v1.json`입니다.

이는 스키마 구성 API의 확인입니다. 이 probe는 도구 호출·ToolNode 주입·Agent·모델·DB·수집기를 실행하지 않았습니다. 실제 제품 실행 검증으로 합산하지 않습니다. 별도 Agent loop·파서·checkpointer를 추가할 근거도 아닙니다.

## 다음 구현에서 함께 연결할 경계

1. **세무 업무의 정상 접수와 결과 계약.** 기간·세무 목적·수신자·기준 revision·허용 행동을 현재 업무에 결속합니다. 현행 마진 전용 F05 경로와 결과 검사부터 확인하고, 모델이 임의로 목적을 바꾸지 못하는 세무 경로를 추가합니다.
2. **위임 안의 자동 준비.** 자료 확보·누락 확인·새 준비본·현재 준비 상태 조회를 현재 위임으로 실행합니다. 이미 맡긴 일에 반복 사람 승인을 추가하지 않습니다. 실제 수신자·공유 범위를 새로 확대하는 선택은 기존 권한 경계를 유지합니다.
3. **같은 원본·같은 시도의 복구.** 서버의 실행·tool call 식별자로 재전송 신원을 정하고, 현재 transaction의 Case·lease·위임 검사와 원본 저장·준비본 receipt를 잇습니다. 저장 응답 유실을 이유로 새 준비본이나 외부 전달을 중복 실행하지 않습니다.
4. **허용된 모델 입출력.** 현재 개인정보 정책으로 허용된 상태·누락·결과 참조만 반환하는 투영을 먼저 정합니다. 원본 참조는 접근 권한을 만들지 않으며, 세무 자료의 restricted 분류를 internal로 바꾸어 모델에 보내지 않습니다.
5. **정확한 완료 상태.** 원본 접수·보관 확인·준비본 저장·전달 요청·공급자 수신·수신자 확인·전문가 검토를 각 증거로 표시합니다. 현재 없는 전달·수령 증거를 만들어 완료하지 않습니다.
6. **실제 실행 인수.** 합성 자료와 허용된 평가 DB에서 입력→현재 위임→판단→도구→저장→점주 조회를 연결합니다. 실제 모델 사용은 기존 누적 예산 7,387원/10,000원 안에서 별도 실행하며, 실행 중 관찰과 수신 trace 전체·파일·DB·화면을 대조합니다. 이 조사에서는 모델 호출과 외부 전달이 0회입니다.

권한 부족·구버전·실행 중 철회·lease 만료·중복 tool call·보관 응답 유실·손상 객체·자료 누락을 반례로 남겨야 합니다. 수신자·전문가·외부 공급자 조건과 큰 원본의 분할 반환·실제 파기, R3-B·R4·R5의 다른 잔여 범위는 계속 미완료입니다.
