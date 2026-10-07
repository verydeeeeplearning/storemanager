/**
 * 재고·발주 화면의 경계 문구 (PLAN_70 Phase 2 선행 P4).
 *
 * 🔴 **이 문구의 정본은 구 `[surface]` 의 `orders` 키였다**(`web/lib/surfaces.ts` 의 `guardrail`).
 *    그 레지스트리를 걷어내면 문구도 함께 사라지는데, 이 문구를 단언하는 시험은 e2e 한 곳
 *    (`phase2-surfaces.spec.ts`)뿐이었다. 발주가 자동으로 공급사에 나간다고 오해하면 점주는
 *    확인하지 않고 넘어가므로, 새 재고 화면(`/store/inventory`)이 문구를 소유한다.
 *    시험: `InventoryBoundaryNote.test.tsx`(문구), `app/store/inventory/page.test.tsx`(화면 연결).
 *
 * 🔒 제품 근거는 `docs/specs/내가게매니저_제품SPEC_v1.0.md` §12.3 EXE-02 의 Output 줄이다 —
 *    *"자동발주는 금지하며 supplier 주문은 … provider receipt 가 있을 때만 완료로 표현한다."*
 *    이 제품에는 공급사 접수증이 없으므로(`provider_receipt = false`) 어떤 기록도 *"공급사가
 *    접수했다"* 는 증거가 되지 못한다.
 *
 * 구 문구의 둘째 문장(*"내보내기와 수동 주문 attestation 은 supplier provider receipt 가
 * 아닙니다"*)은 점주가 읽는 말로 옮겼다. 뜻은 같다.
 */

/** 시험이 이 문구를 직접 본다. 바꾸면 `InventoryBoundaryNote.test.tsx` 와 SPEC F07 절을 함께 본다. */
export const AUTO_ORDER_BOUNDARY = '자동발주는 제공하지 않습니다.';

const RECEIPT_BOUNDARY =
  '발주서 내보내기와 직접 주문했다는 기록은 공급사가 접수했다는 증거가 아닙니다.';

export function InventoryBoundaryNote() {
  return (
    <p className="reg-hint" role="note">
      {AUTO_ORDER_BOUNDARY} {RECEIPT_BOUNDARY}
    </p>
  );
}
