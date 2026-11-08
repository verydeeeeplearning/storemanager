> 2026-10-29 정리: 종료 고객과 폐쇄 환경의 식별정보를 제거했습니다. 아래 내용은 작성 당시의 기록입니다.

# 프로덕션 진입 전수 감사 · 2026-09-03

읽기 전용 감사 4건의 원문이다. 각 감사는 상태를 바꾸는 명령을 금지당했고, 모든 발견에
`파일:줄` 또는 실행한 조회 명령을 근거로 붙이도록 요구받았으며, **확인하지 못한 것**을 따로
적도록 요구받았다.

| 영역 | 원문 | 치명적 | 높음 | 중간 |
|---|---|---|---|---|
| 인프라 운영 | [infra.md](infra.md) | 7 | 8 | 12 |
| 데이터 이전 | [migration.md](migration.md) | 2 | 6 | 6 |
| 보안 | [security.md](security.md) | 1 | 6 | 13 |
| 웹 표면 | [web.md](web.md) | 1 | 2 | 5 |
| **합계** | | **11** | **22** | **36** |

총 69건이다. 종합과 조치 순서는 `docs/operations/PRODUCTION_READINESS_20260903.md` 에 있다.

---

## 🔒 이 보고서를 어떻게 읽을 것인가

**근거가 붙은 발견만 신뢰한다.** 위임한 검증은 증거를 지어내는 경향이 있으므로, 각 감사에
인용을 강제하고 확인하지 못한 것을 따로 적게 했다. 그럼에도 **판단은 사람이 한다.**

아래 셋은 내가 직접 실측해 사실임을 확인했다. 나머지는 인용된 자리를 확인한 뒤 조치한다.

```
① 알림 토픽 구독자 0
   gcloud pubsub topics list-subscriptions storeos-ops-alerts → 0개

② api 에 invoker 바인딩 없음
   gcloud run services get-iam-policy store-os-api → {"etag": "ACAB"} (바인딩 0개)

③ Cloud Scheduler 7개 부재
   gcloud scheduler jobs list --location=asia-northeast3 → 빈 목록
```

## ⚠️ 감사 도구 자체의 한계

각 감사는 **자기 최종 메시지만** 호출자에게 전달된다. 첫 회차에 넷 모두 한 줄짜리 응답만
보내 90여 번의 도구 호출 결과를 통째로 잃었다. 그래서 두 번째 요청에서 **파일로도 쓰게**
했고, 이 디렉터리의 원문이 그 결과다. 같은 하네스를 다시 쓸 때 이 함정을 기억한다.

---

## 검증 기록

감사 발견을 조치하기 전에 실측한 것을 여기 남긴다. **틀린 발견도 함께 적는다** — 무엇이
틀렸는지 적어 두지 않으면 다음 사람이 같은 것을 다시 확인한다.

| 발견 | 실측 명령 | 결과 |
|---|---|---|
| 알림 토픽 구독자 0 | `gcloud pubsub topics list-subscriptions storeos-ops-alerts` | ✅ 사실 (0개) |
| api invoker 바인딩 없음 | `gcloud run services get-iam-policy store-os-api` | ✅ 사실 (`{"etag"}` 뿐) |
| Cloud Scheduler 7개 부재 | `gcloud scheduler jobs list --location=asia-northeast3` | ✅ 사실 (빈 목록) |
| Cloud SQL API 삭제 보호 꺼짐 | `gcloud sql instances describe --format="value(settings.deletionProtectionEnabled)"` | ✅ 사실 (`False`) |
| 빈 원본이 성공으로 끝난다 | 코드 경로를 직접 추적 | ✅ 사실 |
| **Terraform state 버킷 버전 관리 없음** | `gcloud storage buckets describe gs://retired-state-bucket` | 🔴 **틀렸다** (`True`) |

⚠️ 마지막 줄이 이 문서가 존재하는 이유다. 여섯 중 하나가 틀렸다. 근거가 붙은 보고서도
그대로 실행하면 안 되고, 조치 전에 그 자리를 직접 봐야 한다.

🔒 **Cloud SQL 삭제 보호는 이름이 비슷한 장치가 둘이라 헷갈린다.** Terraform 의
`deletion_protection = true` 는 이미 있었고 그것은 `terraform destroy` 만 막는다. 감사가
지적한 것은 **API 쪽** `settings.deletion_protection_enabled` 로, 콘솔과 `gcloud` 경로를
막는다. 하나만 켜 두고 보호된다고 읽기 쉬운 자리다.
