// 수기 DTO(manager-types) ↔ OpenAPI 생성 계약(lib/api/generated → contracts 별칭) 표류 방지 브리지.
// 진단 REPO_DIAGNOSIS_20260718 LOW: generated.ts가 앱 코드에서 미사용인 채 수기 타입과 전면
// 중복 — 백엔드 DTO 변경 시 웹 타입이 조용히 표류한다. 아래 할당 호환성은 tsc(web-quality CI)가
// 컴파일 타임에 강제하고, 이 파일이 vitest에 수집되어 게이트에 상시 포함된다.
import { describe, expect, it } from 'vitest';
import type { BriefingDTO } from './api/contracts';
import type { ManagerBriefing } from './manager-types';

// 수기 타입 → 생성 계약 할당 호환(수기 타입이 계약의 유효한 구체화임을 강제).
// 필드 추가/제거/이름 변경이 백엔드에서 일어나면 이 함수가 컴파일 에러로 표류를 드러낸다.
const toGenerated = (value: ManagerBriefing): BriefingDTO => value;

// 생성 계약 → 수기 타입 역방향 호환(수기 타입이 계약보다 좁아지지 않았음을 강제).
const fromGenerated = (value: BriefingDTO): ManagerBriefing => value;

describe('contract parity (manager-types ↔ generated OpenAPI)', () => {
  it('ManagerBriefing과 BriefingDTO는 양방향 할당 호환이다', () => {
    // 타입 수준 검증이 본체 — 런타임은 브리지 함수가 항등임만 확인한다.
    const sample = {} as ManagerBriefing;
    expect(toGenerated(sample)).toBe(sample);
    expect(fromGenerated(sample as BriefingDTO)).toBe(sample as BriefingDTO);
  });
});
