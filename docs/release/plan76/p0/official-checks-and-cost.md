# PLAN76 P0 공식 문서 대조와 비용 추정

확인일: 2026-11-03 · 공개 문서와 설치본의 사실을 구분합니다.

> 후속으로 계정 API에서 Plus·무료 여력·trace 사용량을 확인한 뒤 무료 APAC Small 1개를 배포했습니다. 아래는 사전 문서 대조와 계산이며, 실제 실행·남은 한계는 [Cloud 검증 기록](CLOUD_verification_20261103.md)이 우선합니다. 무료 유형은 확인했지만 최종 청구 집계는 비어 있어 확정 청구서 확인으로 표시하지 않습니다.

## 0-A 확인

| 항목 | 문서·설치본 확인 | 실제 계정·Cloud 확인 |
|---|---|---|
| tenant 인가 | 공식 `Auth`의 자원 필터와 설치본의 thread 행동별 handler를 사용했습니다. 로컬 실제 HTTP 반례를 통과했습니다. | 미실행 |
| TTL | 전역 `default_ttl`·정리 주기와 thread별 `ttl`은 분 단위입니다. `delete`와 `keep_latest`의 갱신 동작은 다릅니다. 설치 SDK에도 thread별 인자가 있습니다. | 실제 삭제 미실행 |
| AES | `LANGGRAPH_AES_KEY`는 16·24·32바이트이며 checkpoint 암호화에 `pycryptodome`이 필요합니다. 선택 JSON 필드 암호화와 checkpoint 암호화는 별도입니다. | 미실행 |
| 사용자 정의 암호화 | 공식 문서는 tenant별 키와 인증 문맥 handler를 설명합니다. 운영 방식의 선택은 P2입니다. | 다른 tenant의 복호화 거절 미실행 |
| 지역 | Cloud 기능 문서 본문은 US·EU를 적으면서 APAC egress 목록도 제공합니다. 문서 불일치가 남아 있습니다. | APAC URL 화면만 확인, 실제 배포 가능 여부 미확인 |
| CLI 유형 | 최신 공식 문서는 0.4.37부터 기본 Serverless이며 구 `dev`와 다르다고 설명합니다. 별도 0.4.40 도움말도 이를 확인했습니다. | 배포 생성 전 |
| API 고정 | Cloud 기본 최신 버전을 사용하지 않도록 `api_version: 0.13.3`을 넣고 생성된 Dockerfile의 image tag를 확인했습니다. | image build·배포 미실행 |

근거: [자원 인가](https://docs.langchain.com/langsmith/resource-auth), [TTL](https://docs.langchain.com/langsmith/configure-ttl), [AES](https://docs.langchain.com/langsmith/aes-encryption), [사용자 정의 암호화](https://docs.langchain.com/langsmith/custom-encryption), [Cloud 구성](https://docs.langchain.com/langsmith/cloud-platform-features), [CLI](https://docs.langchain.com/langsmith/cli).

## 0-B P0 추정

공개 요금은 [Pricing](https://www.langchain.com/pricing)과 [Billing](https://docs.langchain.com/langsmith/billing)을 확인했습니다. 1 LSU는 1달러입니다. 아래는 계산 결과이며 계정 청구 확인이나 비용 승인이 아닙니다.

| 구분 | 가정 | 추정 |
|---|---|---|
| Plus 구독 | 사용자 결제 완료, 좌석 1개 | 공개 단가 월 39달러. P0 추가 비용에 다시 더하지 않습니다. |
| P0 배포 | Plus에 포함된 무료 Serverless Small 슬롯이 적용됨 | compute 추가 비용 0달러 |
| 무료 슬롯 미적용 시 참고 | Serverless Small 0.8 vCPU·2 GiB, 3시간 실행·유지 | 3 × (0.8 × 0.0675 + 2 × 0.009) = 0.216달러. 이 조건으로 자동 생성하지 않습니다. |
| trace | Plus 포함 base trace 10,000개 중 잔여분 사용 | 잔여량 확인 전입니다. P0는 42개 측정 run과 소수 반례 run을 계획하며, 실제 trace 수·보존 요금은 계정에서 확인합니다. |
| 모델·Engine·GCP | P0에서는 사용하지 않음 | 0달러 |

Serverless가 유료이면 요청이 끝난 뒤에도 scale-down까지 비용이 생깁니다. 기본 1주일 대신 1시간 설정을 제안합니다. 무료 슬롯 적용과 trace 잔여량을 확인한 뒤에만 시험 배포 생성 승인을 요청합니다.

## 0-B.2 Dedicated 월 비용

staging과 production을 각각 최소 Dedicated Small로 730시간 유지한다고 가정합니다. 한 배포의 최소 runtime은 API replica 2개와 worker 1개로 총 3 vCPU·6 GiB이며 DB는 1 vCPU·4 GiB입니다.

| 항목 | 계산 | 월 추정 |
|---|---|---|
| runtime | (3 × 0.0675 + 6 × 0.009) × 730 | 187.245달러 |
| DB | (1 × 0.177 + 4 × 0.025) × 730 | 202.210달러 |
| Small 1개 최소 합계 | 0.5335 × 730 | 389.455달러 |
| staging·production 2개 | 389.455 × 2 | 778.910달러 |

Plus 좌석, trace·평가·모델·Engine 사용량, autoscaling, 세금과 환율은 별도입니다. 현재 공식 Billing은 DB disk와 shared Serverless DB를 별도로 청구하지 않는다고 설명합니다. 옛 설계의 약 200달러는 DB만의 추정이므로 전체 배포 월 비용으로 쓰지 않습니다. Dedicated는 P0에서 만들지 않습니다.

## 0-A.5 지원 문의 목록

공개 문서에서 확정하지 못한 사항입니다. 이번 작업에서 문의 메시지를 발송하지 않았습니다.

1. APAC 조직에서 Serverless·Dedicated 배포를 각각 사용할 수 있는지, 실제 리전이 Sydney인지 확인합니다.
2. Dedicated DB의 자동 백업 보관 기간, PITR 복구 가능 기간, 복구 요청 절차·예상 시간·RPO/RTO와 추가 요금을 확인합니다.
3. custom-auth 배포에서도 workspace 운영자가 Studio로 모든 tenant의 thread·run·checkpoint를 읽을 수 있는지와 제한 방법을 확인합니다.
4. 장기 background run·stream·대기열의 실행 상한과 중단·재개 조건을 확인합니다.
5. tenant별 암호화 context가 잘못된 tenant의 복호화를 차단하는지, 인증 필터와 운영자 접근의 관계를 확인합니다.

답변이나 실제 시험이 없으면 이 항목들을 확인 완료로 표시하지 않습니다.
