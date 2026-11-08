import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { TaxHandoffWorkspace } from './TaxHandoffWorkspace';
import { TAX_DOCUMENT, TAX_STORE, savedTaxPacket, taxWorkspace, taxApproval, taxOwnerReport, taxEvidenceChange } from '@/test/tax-packet-fixture';

const json = (value: unknown, status = 200) => new Response(JSON.stringify(value), { status, headers: { 'content-type': 'application/json' } });
const view = () => render(<TaxHandoffWorkspace stores={[{ id: TAX_STORE, name: '본점' }]} today="2026-10-18" />);
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe('세무 자료 준비본의 실제 화면 흐름', () => {
  it('철회 실패 때 사유와 요청을 보존하고 복원해도 옛 승인을 재사용하지 않는다', async () => {
    const state = taxWorkspace();
    const writes: Record<string, unknown>[] = [];
    vi.stubGlobal('fetch', vi.fn().mockImplementation(async (url: string, init?: RequestInit) => {
      if (init?.method !== 'POST') return json(state);
      expect(url).toMatch(/\/evidence-links\/[^/]+\/changes$/);
      const body = JSON.parse(String(init.body)); writes.push(body);
      if (writes.length === 1) return json({}, 503);
      const change = taxEvidenceChange({ change_ref: body.change_ref, version: body.expected_version + 1, active: body.active, reason: body.reason });
      Object.assign(state.links[0], { latest_change: change });
      Object.assign(state, { evidence_revision: (body.active ? 'f' : 'e').repeat(64) });
      Object.assign(state.packets[0], { restriction: 'evidence_changed' });
      return json(change);
    }));
    view(); fireEvent.click(screen.getByRole('button', { name: '저장한 자료 불러오기' }));
    const row = () => within(within(screen.getByRole('list', { name: '연결한 증빙' })).getAllByRole('listitem')[0]);
    await screen.findByText('매출 · 9월 매출 증빙');
    expect((row().getByRole('button', { name: '증빙 연결 철회' }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.change(row().getByLabelText('변경 사유'), { target: { value: '다른 원본을 잘못 연결했습니다' } });
    fireEvent.click(row().getByRole('button', { name: '증빙 연결 철회' }));
    await row().findByRole('alert');
    expect((row().getByLabelText('변경 사유') as HTMLTextAreaElement).value).toBe('다른 원본을 잘못 연결했습니다');
    fireEvent.click(row().getByRole('button', { name: '증빙 연결 철회' }));
    await screen.findByText('철회됨 · 변경 1회');
    expect((row().getByLabelText('변경 사유') as HTMLTextAreaElement).value).toBe('');
    expect(writes[0]).toEqual(writes[1]);
    expect(Object.keys(writes[1]).sort()).toEqual(['active', 'change_ref', 'expected_version', 'reason', 'store_id']);
    expect(screen.queryByRole('link', { name: '이 준비본 내려받기' })).toBeNull();
    fireEvent.change(row().getByLabelText('변경 사유'), { target: { value: '원본 확인 후 다시 연결합니다' } });
    fireEvent.click(row().getByRole('button', { name: '증빙 연결 복원' }));
    await screen.findByText('사용 중 · 변경 2회');
    expect(writes[2]).toMatchObject({ expected_version: 1, active: true });
    expect(writes[2].change_ref).not.toBe(writes[1].change_ref);
    expect((screen.getByRole('button', { name: '이 준비본 승인' }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.queryByRole('link', { name: '이 준비본 내려받기' })).toBeNull();
  });
  it('처리된 원본이 없으면 철회한 증빙을 복원할 수 없다', async () => {
    const state = taxWorkspace({ documents: [], packets: [] });
    Object.assign(state.links[0], { latest_change: taxEvidenceChange() });
    vi.stubGlobal('fetch', vi.fn().mockImplementation(async () => json(state)));
    view(); fireEvent.click(screen.getByRole('button', { name: '저장한 자료 불러오기' }));
    await screen.findByText('철회됨 · 변경 1회');
    fireEvent.change(screen.getByLabelText('변경 사유'), { target: { value: '확인 중' } });
    expect((screen.getByRole('button', { name: '증빙 연결 복원' }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByText('원본 처리 상태를 확인한 뒤 복원할 수 있습니다.')).toBeTruthy();
  });
  it('응답 유실 뒤 증빙 판이 바뀌면 새 준비 요청을 사용한다', async () => {
    const state = taxWorkspace({ packets: [] });
    Object.assign(state, { evidence_revision: 'e'.repeat(64) });
    const preparations: Record<string, string>[] = [];
    vi.stubGlobal('fetch', vi.fn().mockImplementation(async (_url: string, init?: RequestInit) => {
      if (init?.method !== 'POST') return json(state);
      const body = JSON.parse(String(init.body)); preparations.push(body);
      if (preparations.length === 1) {
        state.packets = [savedTaxPacket({ packet_ref: body.packet_ref, storage_state: 'pending', stored_at: null })];
        Object.assign(state.packets[0], { evidence_revision: state.evidence_revision });
        return json({}, 503);
      }
      state.packets.push(Object.assign(savedTaxPacket({ packet_ref: body.packet_ref }), { evidence_revision: state.evidence_revision }));
      return json({ packet_ref: body.packet_ref });
    }));
    view(); fireEvent.click(screen.getByRole('button', { name: '저장한 자료 불러오기' }));
    await screen.findByRole('button', { name: '새 증빙 묶음 준비' });
    fireEvent.change(screen.getByLabelText('전달받을 사람'), { target: { value: state.recipients[0].recipient_ref } });
    fireEvent.click(screen.getByRole('button', { name: '새 증빙 묶음 준비' }));
    await screen.findByRole('button', { name: '저장 재시도' });
    Object.assign(state, { evidence_revision: 'f'.repeat(64) });
    Object.assign(state.links[0], { latest_change: taxEvidenceChange() });
    Object.assign(state.packets[0], { restriction: 'evidence_changed' });
    fireEvent.click(screen.getByRole('button', { name: '저장한 자료 불러오기' }));
    await screen.findByText('증빙 연결이 바뀌었습니다. 새 자료를 준비해 주세요.');
    fireEvent.click(screen.getByRole('button', { name: '새 증빙 묶음 준비' }));
    await screen.findByRole('link', { name: '이 준비본 내려받기' });
    expect(preparations).toHaveLength(2);
    expect(preparations[1].packet_ref).not.toBe(preparations[0].packet_ref);
  });
  it('읽기 역할에는 준비·승인·점주 기록 조작을 표시하지 않는다', () => {
    render(<TaxHandoffWorkspace stores={[{ id: TAX_STORE, name: '본점' }]} today="2026-10-18" canPrepare={false} />);
    expect(screen.getByRole('button', { name: '미리보기' })).toBeTruthy();
    expect(screen.queryByRole('button', { name: '저장한 자료 불러오기' })).toBeNull();
  });
  it('수신자·증빙 기준·원본 연결부터 준비·승인·점주 기록까지 이어진다', async () => {
    const state = taxWorkspace({ recipients: [], policy: null, links: [], packets: [] });
    const writes: { path: string; body: Record<string, unknown> }[] = [];
    vi.stubGlobal('fetch', vi.fn().mockImplementation(async (url: string, init?: RequestInit) => {
      if (init?.method !== 'POST') return json(state);
      const body = JSON.parse(String(init.body));
      const path = new URL(String(url), 'http://localhost').pathname;
      writes.push({ path, body });
      if (path.endsWith('/recipients')) {
        const recipient = { ...body, created_by: 'synthetic-owner', created_at: '2026-10-18T00:00:00Z', revoked_at: null };
        state.recipients.push(recipient); return json(recipient);
      }
      if (path.endsWith('/evidence-policies')) {
        state.policy = { ...body, created_by: 'synthetic-owner', created_at: '2026-10-18T00:00:00Z' };
        return json(state.policy);
      }
      if (path.endsWith('/evidence-links')) {
        const link = { ...body, created_by: 'synthetic-owner', created_at: '2026-10-18T00:00:00Z' };
        state.links.push(link); return json(link);
      }
      if (path.endsWith('/packets')) {
        state.packets = [savedTaxPacket({ packet_ref: body.packet_ref, recipient_ref: body.recipient_ref, policy_ref: state.policy!.policy_ref })];
        return json({ packet_ref: body.packet_ref });
      }
      if (path.endsWith('/approvals')) {
        state.packets[0].latest_approval = { ...taxApproval(), approval_ref: body.approval_ref, approved_at: '2026-10-18T03:00:00Z', packet_fingerprint: body.expected_fingerprint };
        state.observed_at = '2026-10-18T03:00:02Z';
        return json(state.packets[0].latest_approval);
      }
      if (path.endsWith('/owner-handover-reports')) {
        state.packets[0].latest_owner_report = { ...taxOwnerReport(), report_ref: body.report_ref,
          packet_ref: state.packets[0].packet_ref, approval_ref: body.approval_ref,
          packet_fingerprint: body.expected_fingerprint, handed_over_at: body.handed_over_at, reported_at: '2026-10-18T03:00:03Z' };
        state.observed_at = '2026-10-18T03:00:04Z';
        return json(state.packets[0].latest_owner_report);
      }
      return json({}, 404);
    }));
    view();
    fireEvent.click(screen.getByRole('button', { name: '저장한 자료 불러오기' }));
    await screen.findByLabelText('수신자 이름');
    fireEvent.change(screen.getByLabelText('수신자 이름'), { target: { value: '새 세무 담당자' } });
    fireEvent.click(screen.getByRole('button', { name: '수신자 저장' }));
    await screen.findByRole('option', { name: '새 세무 담당자' });
    fireEvent.change(screen.getByLabelText('필요한 증빙 종류'), { target: { value: '매출' } });
    fireEvent.click(screen.getByRole('button', { name: '이번 기간의 증빙 기준 저장' }));
    await waitFor(() => expect((screen.getByLabelText('증빙 종류') as HTMLSelectElement).disabled).toBe(false));
    fireEvent.change(screen.getByLabelText('원본 문서'), { target: { value: TAX_DOCUMENT } });
    fireEvent.click(screen.getByRole('button', { name: '이 문서 연결' }));
    await screen.findByText('매출 · 9월 매출 증빙');
    fireEvent.click(screen.getByRole('button', { name: '새 증빙 묶음 준비' }));
    await screen.findByRole('button', { name: '이 준비본 승인' });
    fireEvent.click(screen.getByRole('button', { name: '이 준비본 승인' }));
    await screen.findByLabelText('전달한 시각(한국시간)');
    fireEvent.change(screen.getByLabelText('전달한 시각(한국시간)'), { target: { value: '2026-10-18T12:00:01' } });
    fireEvent.click(screen.getByRole('button', { name: '직접 전달한 사실 기록' }));
    await screen.findByText('점주가 전달했다고 기록했습니다.');
    expect(writes).toHaveLength(6);
    const approval = writes[4].body;
    const report = writes[5].body;
    expect(report.approval_ref).toBe(approval.approval_ref);
    expect(report.expected_fingerprint).toBe(state.packets[0].fingerprint);
    expect(report.handed_over_at).toBe('2026-10-18T03:00:01.000Z');
    expect(writes.every(({ body }) => !Object.hasOwn(body, 'tenant_id') && !Object.hasOwn(body, 'actor_id') && !Object.hasOwn(body, 'professional_review_done'))).toBe(true);
  });
  it('재방문해서 승인·점주 전달 이력을 읽고 수신·전문가 검토와 구별한다', async () => {
    const state = taxWorkspace({ packets: [savedTaxPacket({ latest_approval: taxApproval(), latest_owner_report: taxOwnerReport() })] });
    vi.stubGlobal('fetch', vi.fn().mockImplementation(async () => json(state)));
    const first = view();
    fireEvent.click(screen.getByRole('button', { name: '저장한 자료 불러오기' }));
    await screen.findByText('점주가 전달했다고 기록했습니다.');
    expect(screen.getByText('수신자 확인 없음 · 전문가 검토 없음')).toBeTruthy();
    expect(screen.getByRole('link', { name: '이 준비본 내려받기' }).getAttribute('href')).toContain(state.packets[0].packet_ref);
    first.unmount();
    view();
    fireEvent.click(screen.getByRole('button', { name: '저장한 자료 불러오기' }));
    await screen.findByText('점주가 전달했다고 기록했습니다.');
    expect(screen.queryByText('전달 완료')).toBeNull();
  });

  it('불완전한 준비본은 누락을 보이고 승인하지 않는다', async () => {
    vi.stubGlobal('fetch', vi.fn().mockImplementation(async () => json(taxWorkspace({ packets: [savedTaxPacket({ missing_kinds: ['sales'], source_gaps: ['no_purchase_records'] })] }))));
    view();
    fireEvent.click(screen.getByRole('button', { name: '저장한 자료 불러오기' }));
    await screen.findByText('입고 기록이 없는 기간');
    expect((screen.getByRole('button', { name: '이 준비본 승인' }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByText('빠진 증빙: 매출')).toBeTruthy();
  });

  it('준비 응답 유실 뒤 저장 기록을 읽고 같은 준비본 참조로 재시도한다', async () => {
    const state = taxWorkspace({ packets: [] });
    const commands: Record<string, string>[] = [];
    vi.stubGlobal('fetch', vi.fn().mockImplementation(async (url: string, init?: RequestInit) => {
      if (init?.method !== 'POST') return json(state);
      const command = JSON.parse(String(init.body));
      commands.push(command);
      if (commands.length === 1) {
        state.packets = [savedTaxPacket({ packet_ref: command.packet_ref, storage_state: 'pending', stored_at: null })];
        return json({ detail: 'tax_packet_preparation_pending' }, 503);
      }
      state.packets = [savedTaxPacket({ packet_ref: command.packet_ref })];
      return json({ packet_ref: command.packet_ref });
    }));
    view();
    fireEvent.click(screen.getByRole('button', { name: '저장한 자료 불러오기' }));
    await screen.findByRole('button', { name: '새 증빙 묶음 준비' });
    fireEvent.change(screen.getByLabelText('전달받을 사람'), { target: { value: state.recipients[0].recipient_ref } });
    fireEvent.click(screen.getByRole('button', { name: '새 증빙 묶음 준비' }));
    await screen.findByRole('button', { name: '저장 재시도' });
    expect(screen.queryByRole('link', { name: '이 준비본 내려받기' })).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: '저장 재시도' }));
    await screen.findByRole('link', { name: '이 준비본 내려받기' });
    expect(commands).toHaveLength(2);
    expect(commands[0]).toEqual(commands[1]);
  });

  it('조회 권한이 회수되면 이전 준비본과 원본 문서를 지운다', async () => {
    let denied = false;
    vi.stubGlobal('fetch', vi.fn().mockImplementation(async () => denied ? json({}, 403) : json(taxWorkspace())));
    view();
    fireEvent.click(screen.getByRole('button', { name: '저장한 자료 불러오기' }));
    await screen.findByRole('link', { name: '이 준비본 내려받기' });
    denied = true;
    fireEvent.click(screen.getByRole('button', { name: '저장한 자료 불러오기' }));
    await screen.findByText(/권한과 이용 상태를 확인/);
    expect(screen.queryByRole('link', { name: '이 준비본 내려받기' })).toBeNull();
    expect(screen.queryByText('9월 매출 증빙')).toBeNull();
  });
});
