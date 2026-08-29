import { BriefingBoard } from '@/components/BriefingBoard';
import { SurfaceHero } from '@/components/SurfaceHero';
import type { ManagerBriefing } from '@/lib/manager-types';
import type { SurfaceDefinition } from '@/lib/surfaces';

/**
 * 구 `/owner`·`/hq` 표면의 브리핑 렌더 (PLAN_49 §6 rollback — M3 교체 완료 전까지 존치).
 *
 * 보드 본체는 `BriefingBoard` 가 소유한다. 새 셸(`/today`)이 같은 보드를 쓰므로
 * 마크업이 두 곳에 있으면 한쪽만 고쳐진다.
 */

type Props = {
  briefing: ManagerBriefing | null;
  definition: SurfaceDefinition;
  /** `AppShell` 이 제목을 그리는 화면 — 본문 `<h1>` 을 빼 중복을 없앤다. */
  shellOwnsHeading?: boolean;
};

export function ManagerBriefingSurface({ briefing, definition, shellOwnsHeading }: Props) {
  return (
    <>
      <SurfaceHero
        definition={definition}
        className="manager-hero"
        shellOwnsHeading={shellOwnsHeading}
      />
      <BriefingBoard briefing={briefing} />
    </>
  );
}
