# OpenAI Decisions API 요약 (2026-10-10 확인)

출처: https://developers.openai.com/api/docs/guides/decisions (사용자가 지정한 공식 문서. 2026-10-10 통합 담당이 읽어 요약했습니다. 구현 전 설치본 SDK로 다시 확인하십시오.)

- 상태: public beta. 모델은 `gpt-6-luna` 하나만 지원합니다.
- 엔드포인트: `POST /v1/decisions`. Python SDK `client.decisions.create(...)`(openai Python 3.26.0 이상). W의 설치본은 openai 3.28.0이며 `OpenAI(...).decisions`가 있습니다.
- 요청 필드
  - `model`: `gpt-6-luna`
  - `input`: 공유 근거. 문자열, 또는 `input_text`/`input_image` 부분을 가진 user 메시지 배열. 이미지는 inline base64 data URL만 됩니다(HTTP URL, file_id 불가).
  - `questions`: 질문 배열. 각 질문은 `type`, 고유 `name`, `instructions`를 가집니다.
    - `predicate`: 조건이 참일 확률. 응답 `probability`(0~1).
    - `choice`: `choices`(각 `value`, `description`) 중 하나. 응답 `choice`, `probabilities`([{value, probability}]), `confidence`. 'other' 같은 대비 선택지를 두라고 권합니다.
    - `score`: `levels`(각 `label`, `description`, 낮은 것부터 높은 순). 응답 `score`(레벨 인덱스의 확률 가중 평균, 0부터, 레벨 사이 값 가능), `probabilities`([{value, label, probability}]), `confidence`.
  - 응답 답은 질문의 `name`을 되돌려 줍니다. 답 형식에 `refusal`이 있으므로 다른 필드를 읽기 전에 먼저 확인해야 합니다.
- 서로 독립인 질문은 한 요청에 묶어 같은 입력을 공유합니다. 앞 답에 따라 다음 질문이 달라지면 요청을 나눕니다.
- 임계값은 자기 앱의 라벨 예시로 정하고, 거짓 양성과 거짓 음성의 비용을 따져 정합니다.
- 속도: Responses API보다 약 10배 빠르다고 문서가 적습니다.
- 가격: 입력 100만 토큰당 $0.10. cache 읽기·쓰기와 출력 토큰은 무료. 지역 처리 할증과 긴 문맥 배수는 적용됩니다.
- 데이터 보존: Zero Data Retention, HIPAA는 자격 있는 고객에게 제공. 미국과 EU(EEA+스위스) 지역 처리 지원.
- 권장 용도: 분류(choice), 라우팅(choice), 채점·평가(score), 이미지 탐지(predicate). 쓰지 말 것: 임의 JSON 객체(Responses API Structured Outputs를 쓰라고 함), 도구 호출(function calling).

## 이 레포에서의 적용 원칙 (사용자 결정 D2-2, 전략)
- 평가·채점·분류·라우팅은 Decisions API를 적극 사용해 속도·성능·비용을 줄입니다.
- 모델 호출은 레포 규칙대로 Store OS 경계(`ModelGatewayPort` 계열, 예산·감사·privacy)를 지나야 합니다. LangChain에 Decisions 통합이 없으므로 새 포트와 어댑터로 감쌉니다(AGENTS.md '경계는 우리 것, 메커니즘은 생태계 것').
- 키는 `OPENAI_API_KEY`(개발 `.env`). 시험은 네트워크 없이 대역으로 하고, 실제 호출 확인은 통합 담당이 합니다.
