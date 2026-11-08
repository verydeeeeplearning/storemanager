# 마진 첫 업무(숫자 2개 입력) 실현 가능성 조사 메모

2026-10-25 · W 작업 트리 읽기 전용 조사(에이전트 보고 요약) · [V]=직접 코드 확인

## 결론
현재 코드로는 '숫자 2개 입력 → 결과 → 예약 저장' 첫 업무가 그대로 되지 않는다. 예약·실행·결과 골격은 재사용 가능.

## 사실
- [V] 업무 흐름 읽기 자료는 store_margin 하나 (store_workflow.py:36). 실행 시 margins_from_cursor 호출 (store_workflow_engine.py:820-829).
- 마진 계산은 menu_costs(메뉴 원가)와 sales(메뉴별 판매 수량)로 메뉴 줄별 합산 (finance.py:565-595, :1042-1065, :1108-1113). sales.amount는 합계에 안 쓰고 경고만.
- 판매·가격 행이 없으면 blocked → 결과 보류 (finance.py:1143-1154, engine.py:111-130). 신선도 24시간.
- [V] 영업일은 항상 전날: 수동 KST 오늘-1 (engine.py:379), 예약 날짜-1 (store_workflow_schedule.py:74). 테스트가 고정.
- 숫자 2개 입력은 모의 실행(StoreWorkflowSimulation.tsx:22-24, trials API)에만 있고 저장 안 됨, 실제 실행이 안 읽음.
- 검증의 합성 입력 = 가상 메뉴(판매가 10,000, 원가 3,000) + 판매 10개, 제품 API(/v1/finance/menu-costs, sales-entries) 사용 (workflow_live_check-first.py.txt:153-162).
- 대화 숫자를 저장하는 매니저 도구 없음. 마진 도구는 읽기 전용. manager_workflow trial은 가정 시험(simulation_only).
- 예약: daily 트리거(HH:MM, 요일, 금요일 별도 시각), 화면 기본 18:00, activate API. scheduling_configured 필요. 별도 worker(run_store_workflow_worker.py, 테넌트당 1프로세스, 로컬 PC). 클라우드 배포·경보 미완 (operations.md:57).
- [V] F05 판정: 자료 읽기·쓰기에서 require_store_feature(F05) (finance.py:549-562, 쓰기 :1645,:1726,:1776,:1820). 저작·모의·활성화는 판정 없음.
- 결제 전 실행 시 화면 문구 미확인. 엔진이 PermissionDenied를 잡지 않음.

## 새로 필요
하루 합계 저장소+쓰기 API(+반환·보존 대장), 업무 흐름 합계 읽기 경로(margin_projection 호환), 영업일 규칙(당일/전날), 가입 직후 2칸 입력→결과→예약 제안 화면, 자료 없을 때 입력 요청 단계, 상시 worker 운영. 선택: 대화 입력 저장 도구(+테넌트 정책 등록).

## 임시 방법(권하지 않음)
가상 메뉴 1개로 판매가=매출 합계, 원가=재료비 합계, 수량=1. 가짜 메뉴 잔존, 같은 날 정정 409, 입력 5칸, 영업일 불일치.
