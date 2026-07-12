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
  consent: {
    title: '빠른 동의', eyebrow: '직원 시작',
    summary: '근태·위치·사진·알림의 목적과 보관 범위를 확인하고 항목별로 선택합니다.',
    metrics: [{ label: '필수 확인', value: '4항목' }, { label: '예상 시간', value: '1분' }],
    sections: [
      { title: '근무시간·출퇴근', body: '급여 기초자료와 출퇴근 상태 확인에만 사용', status: '필수' },
      { title: '위치', body: '출퇴근 버튼을 누르는 순간에만 매장 반경 확인', status: '선택' },
      { title: '사진 증빙', body: '체크리스트 이행 확인 후 보존기간에 따라 파기', status: '선택' },
      { title: '알림', body: '근무·업무지시 알림, 언제든 철회 가능', status: '선택' },
    ], primary: '선택 저장', secondary: '나중에', guardrail: '미동의 항목은 관련 기능만 제한되며 문의 경로는 항상 열려 있습니다.',
  },
  staff: {
    title: '오늘 할 일', eyebrow: '성수점 · 김직원',
    summary: '지금 필요한 체크와 출퇴근만 한 화면에서 끝냅니다.',
    metrics: [{ label: '완료', value: '2 / 4', tone: 'good' }, { label: '근무 상태', value: '미출근', tone: 'warn' }],
    sections: [
      { title: '오픈 냉장고 온도', body: '10:00까지 · 사진 필요', status: '미시작' },
      { title: '에스프레소 머신 세척', body: '체크만 하면 완료', status: '미시작' },
      { title: '배달 포장재 확인', body: '12:00까지', status: '완료' },
    ], primary: '출근 찍기', secondary: '문의하기', guardrail: '본인 업무와 본인 근무기록만 표시됩니다.',
  },
  owner: {
    title: '오늘, 가게는 잘 돌고 있어요', eyebrow: '내 가게 매니저',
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
    title: '본사 운영 대시보드', eyebrow: '브랜드 전체 · 3개 매장',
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
  approvals: {
    title: '제안 검토함', eyebrow: '사람이 검토할 일',
    summary: '실행 없는 운영 제안의 근거와 적용 매장을 확인한 뒤 채택하거나 반려합니다.',
    metrics: [], sections: [], primary: '제안 채택', secondary: '제안 반려',
    guardrail: '실제 실행 승인은 승인 기록과 실행 대기열이 안전하게 연결될 때까지 차단됩니다.',
  },
  onboarding: {
    title: '매장 온보딩', eyebrow: '첫 결과까지 10분',
    summary: '사업자·매장·직원·연동을 순서대로 설정합니다.',
    metrics: [{ label: '진행률', value: '3 / 5' }, { label: '연결', value: 'POS 대기', tone: 'warn' }],
    sections: [
      { title: '사업자 확인', body: '국세청 진위 확인 완료', status: '완료' },
      { title: '매장과 역할', body: '성수점 · 점주 1 · 매니저 1', status: '완료' },
      { title: 'POS 연결', body: '가맹점 동의 후 토스플레이스 연결', status: '진행 중' },
      { title: '직원 초대', body: '매직링크로 초대', status: '다음' },
    ], primary: '연결 계속', secondary: '나중에',
  },
  schedule: {
    title: 'AI 근무표', eyebrow: 'PEO-01',
    summary: '희망시간과 법정 제약을 반영한 초안을 검토하고 한 번에 확정합니다.',
    metrics: [{ label: '법정 위반', value: '0', tone: 'good' }, { label: '요청 반영', value: '92%' }],
    sections: [
      { title: '월–수', body: '오픈 김직원 · 마감 박매니저', status: '충족' },
      { title: '목–금', body: '피크 2인 배치 · 휴게 30분', status: '충족' },
      { title: '주말', body: '토요일 17–20시 인력 1명 부족', status: '확인 필요' },
    ], primary: '근무표 확정', secondary: '조건 수정', guardrail: '확정 전에는 직원에게 발송되지 않습니다.',
  },
  labor: {
    title: '인건비·노무 요약', eyebrow: 'LAB-01',
    summary: '승인된 법정값과 실제 근무기록으로 계산한 참고 초안입니다.',
    metrics: [{ label: '예상 인건비', value: '₩8,420,000' }, { label: '지급의무 예정', value: '1', tone: 'warn' }],
    sections: [
      { title: '주휴수당 예정', body: '김직원 · 이번 주 예상 16.5시간', status: '2일 전' },
      { title: '최저임금 점검', body: '승인 요율셋 2026-01-01 기준', status: '이상 없음' },
      { title: '자격 분쟁', body: '근로자성·퇴직금 분쟁은 노무사에게 위임', status: 'HITL' },
    ], primary: '급여 초안 보기', secondary: '노무사 문의', guardrail: '신고·제출·법률 확정은 자동화하지 않습니다.',
  },
  margin: {
    title: '순마진 계산기', eyebrow: 'MON-02',
    summary: '메뉴 원가와 판매량을 바꾸면 순마진과 파킹 적립액이 즉시 갱신됩니다.',
    metrics: [{ label: '순마진', value: '18.4%', tone: 'good' }, { label: '입력 신뢰도', value: '0.92' }],
    sections: [
      { title: '아메리카노', body: '판매 412 · 단위원가 1,120원', status: '24.1%' },
      { title: '라테', body: '판매 238 · 단위원가 1,860원', status: '17.6%' },
      { title: '로스', body: '재료 폐기·할인 추정', status: '₩286,000' },
    ], primary: '다시 계산', secondary: 'CSV 내보내기',
  },
  grants: {
    title: '지원사업 매칭', eyebrow: 'MON-03',
    summary: '업종·지역·직원 수가 맞는 공고만 근거와 함께 보여줍니다.',
    metrics: [{ label: '신규 매칭', value: '4' }, { label: '마감 임박', value: '1', tone: 'warn' }],
    sections: [
      { title: '소상공인 디지털 전환', body: '서울 · 음식점 · 상시근로자 5인 미만', status: '87% 적합' },
      { title: '고용장려금', body: '신규채용 3개월 요건 확인 필요', status: '확인 필요' },
      { title: '시설개선 지원', body: '마감 D-12', status: '72% 적합' },
    ], primary: '신청서 초안', secondary: '조건 수정', guardrail: '신청·제출 버튼은 제공하지 않으며 최종 제출은 사용자가 직접 합니다.',
  },
  reviews: {
    title: '리뷰 응대', eyebrow: 'GRO-01', summary: '리뷰를 모으고 브랜드 말투로 답변 초안을 만듭니다.',
    metrics: [{ label: '미응답', value: '6', tone: 'warn' }, { label: '평균 평점', value: '4.7', tone: 'good' }],
    sections: [{ title: 'Google · ★★★★★', body: '직원이 친절하고 커피가 맛있어요.', status: '초안 준비' }, { title: '네이버 · ★★★', body: '주말에는 대기가 길어요.', status: '확인 필요' }],
    primary: '답변 초안 만들기', secondary: 'Google 게시', guardrail: 'Google만 L2 승인 후 게시하며 다른 플랫폼은 초안까지만 제공합니다.',
  },
  social: {
    title: 'SNS 콘텐츠', eyebrow: 'GRO-02', summary: '브랜드 보이스와 행사 정보를 바탕으로 게시물 초안을 예약합니다.',
    metrics: [{ label: '예약', value: '3' }, { label: '이번 주 게시', value: '2', tone: 'good' }],
    sections: [{ title: '여름 콜드브루', body: 'Instagram · 사진 2장 · 금요일 18:00', status: '승인 대기' }, { title: '성수점 오픈 1주년', body: 'Instagram · 다음 화요일', status: '초안' }],
    primary: '새 초안', secondary: '예약 보기', guardrail: '채널 동의와 승인 없이 게시되지 않습니다.',
  },
  campaigns: {
    title: '고객 캠페인', eyebrow: 'GRO-03', summary: '목적 동의 고객만 세그먼트하고 빈도·비용 상한을 지킵니다.',
    metrics: [{ label: '동의 고객', value: '184' }, { label: '예상 비용', value: '₩4,600' }],
    sections: [{ title: '30일 미방문 고객', body: '친구톡 · 쿠폰 10% · 184명', status: 'L3 승인 대기' }, { title: '수신 거부', body: '실시간 제외', status: '12명' }],
    primary: '승인 요청', secondary: '미리보기', guardrail: '옵트아웃·빈도·예산 상한 중 하나라도 실패하면 발송 전체를 차단합니다.',
  },
  monitoring: {
    title: '매장 모니터링', eyebrow: 'INT-01', summary: '매출·객단가·회전·날씨 신호를 시간대별로 비교합니다.',
    metrics: [{ label: '오늘 매출', value: '₩2.84M', tone: 'good' }, { label: '객단가', value: '₩9,420' }],
    sections: [{ title: '14–16시', body: '전주 대비 매출 -12% · 강수 영향', status: '주의' }, { title: '아이스 메뉴', body: '기온 상승으로 수요 +18%', status: '기회' }],
    primary: '시간대 분석', secondary: '알림 설정',
  },
  forecast: {
    title: '수요·인력 예측', eyebrow: 'INT-02', summary: 'POS 시계열 품질이 충분할 때만 예측을 내고 부족하면 입력을 요청합니다.',
    metrics: [{ label: '데이터 품질', value: '0.91', tone: 'good' }, { label: '7일 오차', value: '8.4%' }],
    sections: [{ title: '금요일 18–21시', body: '평균 대비 주문 +22%', status: '인력 +1 추천' }, { title: '우유', body: '토요일 오후 소진 예상', status: '발주 +12L' }],
    primary: '예측 새로고침', secondary: '수동 입력', guardrail: '품질 임계 미달 시 숫자 예측 대신 USER-INPUT으로 전환합니다.',
  },
  location: {
    title: '상권·입지 브리프', eyebrow: 'INT-03', summary: '공식 상권·국토 데이터와 출처 시점을 묶어 시나리오를 비교합니다.',
    metrics: [{ label: '유동인구', value: '+14%' }, { label: '임대료 지수', value: '상위 31%' }],
    sections: [{ title: '평일 점심형', body: '직장인 유동 강함 · 주말 약함', status: '적합 82' }, { title: '주말 체류형', body: '20대 방문 강함 · 경쟁 11곳', status: '적합 76' }],
    primary: '시나리오 비교', secondary: '출처 보기', guardrail: '리서치 subagent는 읽기 전용이며 외부 제출·계약을 실행하지 않습니다.',
  },
  orders: {
    title: '재고·발주 추천', eyebrow: 'EXE-02', summary: '현재고와 예측 소진일을 바탕으로 필요한 수량만 추천합니다.',
    metrics: [{ label: '품절 위험', value: '2', tone: 'risk' }, { label: '추천 금액', value: '₩318,000' }],
    sections: [{ title: '원두 A', body: '1.8일 후 소진 · 리드타임 2일', status: '오늘 발주' }, { title: '우유 1L', body: '2.4일 후 소진', status: '12개 추천' }],
    primary: '발주 승인', secondary: '수량 수정', guardrail: '자동발주는 kill switch·금액 상한·승인·rollback이 모두 유효할 때만 실행됩니다.',
  },
  franchise: {
    title: '프랜차이즈 로드맵', eyebrow: 'EXE-03', summary: '입지 브리프를 바탕으로 표준화·2호점·가맹 준비 단계를 점검합니다.',
    metrics: [{ label: '현재 단계', value: '표준화' }, { label: '완료', value: '7 / 12' }],
    sections: [{ title: '운영 매뉴얼', body: '핵심 8개 프로세스 중 7개 완료', status: '진행 중' }, { title: '입지 체크리스트', body: '후보지 3곳 비교', status: '준비됨' }],
    primary: '다음 단계 보기', secondary: '체크리스트',
  },
  tax: {
    title: '세무 검토 패키지', eyebrow: 'MON-01', summary: '추정치와 근거를 세무사 검토용으로 묶습니다.',
    metrics: [{ label: '월 추정세액', value: '검토 대기', tone: 'warn' }, { label: '파킹 적립', value: '₩1,240,000' }],
    sections: [{ title: '매출·매입 요약', body: 'POS·카드 집계와 비용 분류', status: '초안' }, { title: '전문가 검토', body: '법무 게이트와 세무사 확인 필요', status: '차단' }],
    primary: '세무사에게 전달', secondary: '근거 보기', guardrail: '법률 게이트 확인 전 계산·신고·제출은 fail-closed입니다.',
  },
  inquiries: {
    title: '문의하기', eyebrow: '사람에게 연결', summary: '기능·노무·운영 질문을 담당 역할에 안전하게 전달합니다.',
    metrics: [{ label: '열린 문의', value: '1' }, { label: '평균 응답', value: '2시간' }],
    sections: [{ title: '출퇴근 정정', body: '오늘 09:03 기록을 확인해 주세요.', status: '매니저 확인 중' }, { title: '새 문의', body: '민감정보를 제외하고 상황을 적어 주세요.', status: '작성 가능' }],
    primary: '문의 보내기', secondary: '내 문의',
  },
  reports: {
    title: '파일럿 리포트', eyebrow: '운영 학습', summary: '도입 전후 실행률과 사용자 피드백을 한눈에 봅니다.',
    metrics: [{ label: '주간 활성', value: '86%' }, { label: '업무 완료', value: '+21%', tone: 'good' }],
    sections: [{ title: '청춘로 커피', body: '사진 체크 누락 -37%', status: '긍정' }, { title: '만족도', body: '점주 4.6 · 직원 4.2', status: '12응답' }],
    primary: 'PDF 내보내기', secondary: '피드백 보기',
  },
  ops: {
    title: 'AgentOps 제어면', eyebrow: '내부 운영', summary: 'run·승인·비용·품질·canary 상태를 추적합니다.',
    metrics: [{ label: '성공률', value: '98.6%', tone: 'good' }, { label: 'p95', value: '1.8s' }, { label: '오늘 비용', value: '₩18,420' }, { label: 'canary', value: '10%' }],
    sections: [{ title: 'run_01J…', body: 'MON-03 · completed · 1.2s', status: '정상' }, { title: 'run_01K…', body: 'GRO-03 · interrupted · approval', status: '대기' }, { title: 'candidate v18', body: 'Wilson lower 0.93 · 10% canary', status: '관찰 중' }],
    primary: 'Run inspector', secondary: 'Rollback', guardrail: '승급과 rollback은 평가 근거·승인자·known-good 버전을 감사로그에 남깁니다.',
  },
} as const satisfies Record<string, SurfaceDefinition>;

export type SurfaceKey = keyof typeof surfaces;
export const surfaceKeys = Object.keys(surfaces) as SurfaceKey[];

export const navigation: readonly { label: string; href: `/${SurfaceKey}` }[] = [
  { label: '점주 홈', href: '/owner' }, { label: '본사', href: '/hq' },
  { label: '직원', href: '/staff' }, { label: '제안 검토', href: '/approvals' },
  { label: '근무표', href: '/schedule' }, { label: '인건비', href: '/labor' },
  { label: '마진', href: '/margin' }, { label: '지원사업', href: '/grants' },
  { label: '리뷰', href: '/reviews' }, { label: 'SNS', href: '/social' },
  { label: '캠페인', href: '/campaigns' }, { label: '모니터링', href: '/monitoring' },
  { label: '예측', href: '/forecast' }, { label: '상권', href: '/location' },
  { label: '발주', href: '/orders' }, { label: '로드맵', href: '/franchise' },
  { label: '세무', href: '/tax' }, { label: '문의', href: '/inquiries' },
  { label: '온보딩', href: '/onboarding' }, { label: 'AgentOps', href: '/ops' },
];
