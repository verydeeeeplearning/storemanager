export type SurfaceDefinition = {
  title: string;
  eyebrow: string;
  summary: string;
  metrics: readonly { label: string; value: string; tone?: 'good' | 'warn' | 'risk' }[];
  sections: readonly { title: string; body: string; status: string }[];
  primary: string;
  secondary?: string;
  guardrail?: string;
};

export const surfaces = {
  owner: {
    title: '오늘, 가게는 잘 돌고 있어요', eyebrow: '본사 · 전 매장',
    summary: '주의가 필요한 것부터 보고 제안 검토와 업무 요청을 처리하세요.',
    metrics: [
      { label: '정상 매장', value: '2', tone: 'good' }, { label: '확인 필요', value: '3', tone: 'warn' },
      { label: '이번 주 마진', value: '18.4%' }, { label: '제안 검토', value: '2', tone: 'risk' },
    ],
    sections: [
      { title: '성수점 마감 체크 누락', body: '어제 22:10 사진이 제출되지 않았어요.', status: '확인 필요' },
      { title: '주휴 지급의무 예정', body: '김직원 이번 주 예상 16.5시간', status: '2일 전' },
      { title: '지원사업 새 매칭', body: '소상공인 디지털 전환 지원 · 적합도 87%', status: '초안 가능' },
    ], primary: '제안 검토함 열기', secondary: '업무 지시',
  },
  hq: {
    title: '본사 운영 대시보드', eyebrow: '브랜드 전체',
    summary: '매장별 위험·실행·비용을 같은 기준으로 비교합니다.',
    metrics: [
      { label: '운영 건강도', value: '91', tone: 'good' }, { label: '매뉴얼 이행', value: '94%' },
      { label: '인건비율', value: '27.1%', tone: 'warn' }, { label: '자동화 성공', value: '98.6%' },
    ],
    sections: [
      { title: '성수점', body: '매출 +8.2% · 체크 누락 1건', status: '주의' },
      { title: '연남점', body: '매출 +3.1% · 이상 없음', status: '정상' },
      { title: '잠실점', body: '품절 위험 SKU 2개', status: '확인 필요' },
    ], primary: '매장 비교', secondary: '주간 리포트',
  },
  policies: {
    title: '자동 처리 권한', eyebrow: '본사 설정',
    summary: '본사·매장·기능 단위로 설정한 값을 합쳐 지금 실제로 적용되는 권한을 보여줍니다.',
    metrics: [], sections: [], primary: '새 정책 저장',
    guardrail: '정책을 바꾸면 그때부터 시작되는 일에만 적용됩니다. 금지는 허용보다 항상 우선합니다.',
  },
  schedule: {
    title: 'AI 근무표', eyebrow: '근무표',
    // 🔴 `shift`·`projection` 은 계약 어휘다. 화면 설명은 점주가 읽는 문장이다.
    summary: '확정된 근무와 제약 근거가 있는 초안을 서버가 계산한 그대로 보여줍니다.',
    metrics: [], sections: [], primary: '새로고침',
    guardrail: '초안 채택·확정·직원 연락은 별도 승인 계약 없이 실행하지 않습니다.',
  },
  labor: {
    title: '인건비·노무 요약', eyebrow: '인건비',
    summary: '독립 전문가 서명과 근태 근거가 충족된 범위만 급여 검토 초안으로 표시합니다.',
    metrics: [], sections: [], primary: '새로고침',
    guardrail: '전문가 검수 전 금액을 노출하지 않으며 신고·지급·법률 확정은 자동화하지 않습니다.',
  },
  margin: {
    title: '상품 마진 가드', eyebrow: '마진',
    summary: '메뉴 판매가에서 입력된 직접 원재료비를 뺀 상품 마진과 파킹 적립 참고값입니다. 인건비·임차료·수수료·세금·정산 차이는 포함하지 않습니다.',
    metrics: [], sections: [], primary: '새로고침',
  },
  grants: {
    title: '지원사업 매칭', eyebrow: '지원사업',
    summary: '업종·지역·직원 수가 맞는 공고만 근거와 함께 보여줍니다.',
    metrics: [], sections: [], primary: '새로고침',
    guardrail: '준비실은 질문·문서 후보·citation artifact만 다루며 외부 제출 버튼은 제공하지 않습니다.',
  },
  reviews: {
    title: '고객 케이스', eyebrow: '고객 응대', summary: '수신된 고객 케이스의 상태·SLA·초안 수를 서버 기록 그대로 표시합니다.',
    metrics: [], sections: [], primary: '새로고침',
    guardrail: '자동 게시·환불·교환은 제공하지 않습니다. 수동 조치는 attestation과 provider receipt를 구분합니다.',
  },
  incidents: {
    title: '매장 사건 현황', eyebrow: '현장 보고',
    summary: '직원 보고와 내부 신호를 사실·미확인·분쟁 상태로 나누고 다음 사람 확인 시각을 추적합니다.',
    metrics: [], sections: [], primary: '새로고침',
    guardrail: '외부 연락·물리 조치·의료·법률·기관 판단은 자동 실행하지 않습니다.',
  },
  social: {
    title: 'SNS 콘텐츠', eyebrow: '마케팅', summary: '브랜드 보이스와 행사 정보를 바탕으로 게시물 초안을 예약합니다.',
    metrics: [{ label: '예약', value: '3' }, { label: '이번 주 게시', value: '2', tone: 'good' }],
    sections: [{ title: '여름 콜드브루', body: 'Instagram · 사진 2장 · 금요일 18:00', status: '승인 대기' }, { title: '성수점 오픈 1주년', body: 'Instagram · 다음 화요일', status: '초안' }],
    primary: '새 초안', secondary: '예약 보기', guardrail: '채널 동의와 승인 없이 게시되지 않습니다.',
  },
  campaigns: {
    title: '고객 캠페인', eyebrow: '단골 관리', summary: '재고·수요·동의 근거로 추천·관찰·금지 판정을 만들고 preview만 표시합니다.',
    metrics: [], sections: [], primary: '새로고침',
    guardrail: 'do-not-campaign을 우선하며 발송하지 않습니다. 수동 결과는 인과 효과 또는 provider receipt가 아닙니다.',
  },
  monitoring: {
    title: '매장 모니터링', eyebrow: '매출 관찰', summary: '매출·객단가·회전·날씨 신호를 시간대별로 비교합니다.',
    metrics: [{ label: '오늘 매출', value: '₩2.84M', tone: 'good' }, { label: '객단가', value: '₩9,420' }],
    sections: [{ title: '14–16시', body: '전주 대비 매출 -12% · 강수 영향', status: '주의' }, { title: '아이스 메뉴', body: '기온 상승으로 수요 +18%', status: '기회' }],
    primary: '시간대 분석', secondary: '알림 설정',
  },
  forecast: {
    title: '수요·인력 예측', eyebrow: '수요 예측', summary: 'POS 시계열 품질이 충분할 때만 예측을 내고 부족하면 입력을 요청합니다.',
    metrics: [{ label: '데이터 품질', value: '0.91', tone: 'good' }, { label: '7일 오차', value: '8.4%' }],
    sections: [{ title: '금요일 18–21시', body: '평균 대비 주문 +22%', status: '인력 +1 추천' }, { title: '우유', body: '토요일 오후 소진 예상', status: '발주 +12L' }],
    primary: '예측 새로고침', secondary: '수동 입력', guardrail: '품질 임계 미달 시 숫자 예측 대신 USER-INPUT으로 전환합니다.',
  },
  location: {
    title: '상권·입지 브리프', eyebrow: '출점 검토', summary: '공식 상권·국토 데이터와 출처 시점을 묶어 시나리오를 비교합니다.',
    metrics: [{ label: '유동인구', value: '+14%' }, { label: '임대료 지수', value: '상위 31%' }],
    sections: [{ title: '평일 점심형', body: '직장인 유동 강함 · 주말 약함', status: '적합 82' }, { title: '주말 체류형', body: '20대 방문 강함 · 경쟁 11곳', status: '적합 76' }],
    primary: '시나리오 비교', secondary: '출처 보기', guardrail: '리서치 subagent는 읽기 전용이며 외부 제출·계약을 실행하지 않습니다.',
  },
  orders: {
    title: '재고·발주 추천', eyebrow: '재고', summary: '최신 재고 snapshot과 정책 version으로 계산한 제안만 표시합니다.',
    metrics: [], sections: [], primary: '새로고침',
    guardrail: '자동발주는 제공하지 않습니다. 내보내기와 수동 주문 attestation은 supplier provider receipt가 아닙니다.',
  },
  franchise: {
    title: '프랜차이즈 로드맵', eyebrow: '가맹 확장', summary: '입지 브리프를 바탕으로 표준화·2호점·가맹 준비 단계를 점검합니다.',
    metrics: [{ label: '현재 단계', value: '표준화' }, { label: '완료', value: '7 / 12' }],
    sections: [{ title: '운영 매뉴얼', body: '핵심 8개 프로세스 중 7개 완료', status: '진행 중' }, { title: '입지 체크리스트', body: '후보지 3곳 비교', status: '준비됨' }],
    primary: '다음 단계 보기', secondary: '체크리스트',
  },
} as const satisfies Record<string, SurfaceDefinition>;

export type SurfaceKey = keyof typeof surfaces;
