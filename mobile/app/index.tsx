import type { Session } from '@supabase/supabase-js';
import * as Linking from 'expo-linking';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  ActivityIndicator,
  Alert,
  Pressable,
  ScrollView,
  StyleSheet,
  Switch,
  Text,
  TextInput,
  View,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { parseAuthUrl } from '@/lib/auth-url';
import {
  buildDailyStatusPath,
  projectDailyOperations,
  staffRightsNotice,
  type DailyOperationsProjection,
  unavailableDailyOperations,
} from '@/lib/daily-operations';
import {
  buildIncidentIntake,
  incidentOptions,
  type IncidentType,
} from '@/lib/incident-intake';
import { LocalTelemetry, type MobileEventName } from '@/lib/local-telemetry';
import { SecureOfflineQueue } from '@/lib/secure-offline-queue';
import { secureStoreQueueStorage } from '@/lib/secure-store-adapter';
import {
  attendanceCorrectionDisputeRequest,
  attendanceCorrectionRequest,
  attendanceCorrectionStatusPath,
  attendanceCorrectionWithdrawalRequest,
  attendanceMonthPath,
  parseStaffActionUrl,
  projectAttendanceRecords,
  projectCorrectionDetail,
  projectCreatedCorrection,
  projectVacancySelfStatus,
  vacancyObjectionRequest,
  vacancyResponseRequest,
  vacancySelfStatusPath,
  vacancyWithdrawalRequest,
  type AttendanceCorrectionView,
  type AttendanceRecordView,
  type StaffActionRequest,
  type VacancyResponse,
  type VacancySelfView,
} from '@/lib/staff-actions';
import { supabase } from '@/lib/supabase';

type StaffTask = {
  id: string;
  title: string;
  status: 'todo' | 'in_progress' | 'done';
  due_at: string | null;
};

type ConsentRecord = {
  id: string;
  subject_id: string;
  purpose: string;
  channel: string;
  version: string;
  status: 'granted' | 'revoked' | 'objected';
  recorded_at: string;
};

type AttendanceSummary = {
  status: string;
  worked_hours: number;
  early_leave_reason: string | null;
};

type ClockSession = {
  session_id?: string;
  store_id: string;
  staff_id: string;
  work_date: string;
  state: 'not_clocked_in' | 'clocked_in' | 'clocked_out';
  planned_start?: string | null;
  planned_end?: string | null;
  actual_in?: string | null;
  actual_out?: string | null;
  attendance: AttendanceSummary | null;
};

type StaffScope = {
  ok: true;
  tenantId: string;
  storeId: string;
  actorId: string;
};

type ScopeFailure = { ok: false; reason: string };

type IncidentMutation = {
  item: {
    incidentId: string;
    state: string;
    humanFirstRequired: boolean;
  };
  deduplicated: boolean;
  externalEffectPerformed: false;
  executionPerformed: false;
};

const API_BASE = (process.env.EXPO_PUBLIC_STOREOS_API_URL ?? '').replace(/\/$/, '');
const CONSENT_PURPOSE = 'attendance_clock';
const CONSENT_CHANNEL = 'app';
const CONSENT_VERSION = 'staff-clock-v1';
const UUID_PATTERN = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;
const protectedOfflineQueue = new SecureOfflineQueue(secureStoreQueueStorage);
const localTelemetry = new LocalTelemetry();

class ApiRequestError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
    this.name = 'ApiRequestError';
  }
}

function isOfflineFailure(error: unknown): boolean {
  return error instanceof TypeError;
}

function verifiedStaffScope(session: Session): StaffScope | ScopeFailure {
  const metadata = session.user.app_metadata;
  const tenantId = typeof metadata?.tenant_id === 'string' ? metadata.tenant_id : '';
  const storeId = typeof metadata?.store_id === 'string' ? metadata.store_id : '';
  const role = typeof metadata?.role === 'string' ? metadata.role : '';
  if (
    role !== 'staff'
    || !UUID_PATTERN.test(tenantId)
    || !UUID_PATTERN.test(storeId)
    || !UUID_PATTERN.test(session.user.id)
  ) {
    return {
      ok: false,
      reason: '승인된 직원 tenant_id, store_id, role이 app_metadata에 필요합니다.',
    };
  }
  return { ok: true, tenantId, storeId, actorId: session.user.id };
}

async function apiRequest<T>(
  session: Session,
  path: string,
  options: RequestInit = {},
): Promise<T> {
  if (!API_BASE) throw new Error('EXPO_PUBLIC_STOREOS_API_URL이 설정되지 않았습니다.');
  const response = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers: {
      authorization: `Bearer ${session.access_token}`,
      'content-type': 'application/json',
      ...(options.headers as Record<string, string> | undefined),
    },
  });
  const payload = (await response.json().catch(() => ({}))) as { detail?: string };
  if (!response.ok) {
    const detail = payload.detail ?? `운영 API가 ${response.status}로 응답했습니다.`;
    throw new ApiRequestError(
      detail === 'invalid_or_incomplete_input'
        ? '조기 퇴근이면 사유를 입력해 주세요.'
        : detail,
      response.status,
    );
  }
  return payload as T;
}

function taskDetail(task: StaffTask): string {
  if (!task.due_at) return '완료하면 운영 현황에 즉시 반영됩니다.';
  const due = new Date(task.due_at);
  if (Number.isNaN(due.getTime())) return '마감 시간이 등록되어 있습니다.';
  return `${due.toLocaleTimeString('ko-KR', {
    hour: '2-digit',
    minute: '2-digit',
  })}까지`;
}

function clockLabel(state: ClockSession['state']): string {
  if (state === 'clocked_in') return '근무 중';
  if (state === 'clocked_out') return '퇴근 완료';
  return '출근 전';
}

function formatApiTimestamp(value: string): string {
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return value;
  return parsed.toLocaleString('ko-KR', {
    month: 'numeric',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}

function newIncidentReportId(actorId: string): string {
  return `${actorId.slice(0, 8)}-${Date.now().toString(36)}-${Math.random()
    .toString(36)
    .slice(2, 10)}`;
}

async function createSessionFromUrl(url: string) {
  if (!supabase) return;
  const { errorCode, accessToken, refreshToken } = parseAuthUrl(url);
  if (errorCode) throw new Error(errorCode);
  if (!accessToken || !refreshToken) return;
  const { error } = await supabase.auth.setSession({
    access_token: accessToken,
    refresh_token: refreshToken,
  });
  if (error) throw error;
}

export default function HomeScreen() {
  const authenticatedActor = useRef<string | null>(null);
  const [session, setSession] = useState<Session | null>(null);
  const [loading, setLoading] = useState(true);
  const [email, setEmail] = useState('');
  const [tasks, setTasks] = useState<StaffTask[]>([]);
  const [clock, setClock] = useState<ClockSession | null>(null);
  const [dailyOperations, setDailyOperations] = useState<DailyOperationsProjection | null>(null);
  const [latestConsent, setLatestConsent] = useState<ConsentRecord | null>(null);
  const [dataLoading, setDataLoading] = useState(false);
  const [actionBusy, setActionBusy] = useState(false);
  const [dataError, setDataError] = useState('');
  const [earlyLeaveReason, setEarlyLeaveReason] = useState('');
  const [incidentType, setIncidentType] = useState<IncidentType>('facility_issue_reported');
  const [incidentCurrentDanger, setIncidentCurrentDanger] = useState<boolean | null>(null);
  const [incidentMajorImpact, setIncidentMajorImpact] = useState(false);
  const [incidentReportId, setIncidentReportId] = useState('');
  const [incidentStatus, setIncidentStatus] = useState('');
  const [pendingSyncCount, setPendingSyncCount] = useState(0);
  const [syncConflictCount, setSyncConflictCount] = useState(0);
  const [terminalFailureCount, setTerminalFailureCount] = useState(0);
  const [attendanceRecords, setAttendanceRecords] = useState<AttendanceRecordView[]>([]);
  const [vacancyId, setVacancyId] = useState('');
  const [vacancyReason, setVacancyReason] = useState('');
  const [vacancy, setVacancy] = useState<VacancySelfView | null>(null);
  const [correctionAttendanceId, setCorrectionAttendanceId] = useState('');
  const [correctionId, setCorrectionId] = useState('');
  const [correctionActualIn, setCorrectionActualIn] = useState('');
  const [correctionActualOut, setCorrectionActualOut] = useState('');
  const [correctionReason, setCorrectionReason] = useState('');
  const [correction, setCorrection] = useState<AttendanceCorrectionView | null>(null);
  const [staffActionStatus, setStaffActionStatus] = useState('');
  const scopeResult = useMemo(
    () => (session ? verifiedStaffScope(session) : null),
    [session],
  );
  const scope = scopeResult?.ok ? scopeResult : null;
  const consented = latestConsent?.status === 'granted';

  const resetStaffActionState = useCallback(() => {
    setAttendanceRecords([]);
    setVacancyId('');
    setVacancyReason('');
    setVacancy(null);
    setCorrectionAttendanceId('');
    setCorrectionId('');
    setCorrectionActualIn('');
    setCorrectionActualOut('');
    setCorrectionReason('');
    setCorrection(null);
    setStaffActionStatus('');
    localTelemetry.clear();
  }, []);

  const resetQueueStatus = useCallback(() => {
    setPendingSyncCount(0);
    setSyncConflictCount(0);
    setTerminalFailureCount(0);
  }, []);

  const refreshQueueStatus = useCallback(async () => {
    if (!scope || !(await protectedOfflineQueue.available())) {
      resetQueueStatus();
      return;
    }
    const counts = await protectedOfflineQueue.statusCounts(scope.actorId);
    setPendingSyncCount(counts.pendingSync);
    setSyncConflictCount(counts.conflict);
    setTerminalFailureCount(counts.terminalFailure);
  }, [resetQueueStatus, scope]);

  useEffect(() => {
    if (!supabase) {
      setLoading(false);
      return;
    }
    let mounted = true;
    void supabase.auth.getSession().then(({ data }) => {
      if (mounted) {
        authenticatedActor.current = data.session?.user.id ?? null;
        setSession(data.session);
        setLoading(false);
      }
    });
    const auth = supabase.auth.onAuthStateChange((event, next) => {
      const nextActor = next?.user.id ?? null;
      if (authenticatedActor.current && nextActor && authenticatedActor.current !== nextActor) {
        resetStaffActionState();
      }
      authenticatedActor.current = nextActor;
      if (event === 'SIGNED_OUT') {
        void protectedOfflineQueue.available().then((available) => (
          available ? protectedOfflineQueue.purgeAll() : undefined
        ));
        resetQueueStatus();
        resetStaffActionState();
      }
      setSession(next);
    });
    const applyActionTarget = (url: string) => {
      const target = parseStaffActionUrl(url);
      if (target.vacancyId) setVacancyId(target.vacancyId);
      if (target.correctionId) setCorrectionId(target.correctionId);
    };
    const link = Linking.addEventListener('url', ({ url }) => {
      applyActionTarget(url);
      void createSessionFromUrl(url).catch(() => {
        Alert.alert('로그인 실패', '링크가 만료되었거나 올바르지 않습니다.');
      });
    });
    void Linking.getInitialURL().then((url) => {
      if (url) {
        applyActionTarget(url);
        void createSessionFromUrl(url);
      }
    });
    return () => {
      mounted = false;
      auth.data.subscription.unsubscribe();
      link.remove();
    };
  }, [resetQueueStatus, resetStaffActionState]);

  const loadVacancyStatus = useCallback(async (signal?: AbortSignal) => {
    if (!session || !scope || !UUID_PATTERN.test(vacancyId)) {
      setVacancy(null);
      return;
    }
    localTelemetry.record('vacancy_status', 'attempted');
    try {
      const payload = await apiRequest<unknown>(session, vacancySelfStatusPath(vacancyId), { signal });
      if (signal?.aborted) return;
      setVacancy(projectVacancySelfStatus(payload, vacancyId));
      localTelemetry.record('vacancy_status', 'succeeded');
    } catch (error) {
      if (signal?.aborted) return;
      setVacancy(null);
      localTelemetry.record('vacancy_status', 'failed');
      setStaffActionStatus(
        error instanceof Error ? error.message : '본인 결원 요청 상태를 불러오지 못했습니다.',
      );
    }
  }, [scope, session, vacancyId]);

  useEffect(() => {
    if (!UUID_PATTERN.test(vacancyId)) {
      setVacancy(null);
      return;
    }
    setVacancy(null);
    const controller = new AbortController();
    void loadVacancyStatus(controller.signal);
    return () => controller.abort();
  }, [loadVacancyStatus, vacancyId]);

  const loadDailyOperations = useCallback(async (
    businessDate: string,
    signal?: AbortSignal,
  ) => {
    if (!session || !scope) return;
    try {
      const payload = await apiRequest<unknown>(
        session,
        buildDailyStatusPath(scope.storeId, businessDate),
        { signal },
      );
      if (!signal?.aborted) setDailyOperations(projectDailyOperations(payload));
    } catch {
      if (!signal?.aborted) {
        setDailyOperations(unavailableDailyOperations());
      }
    }
  }, [scope, session]);

  const loadOperations = useCallback(async (
    showSpinner = true,
    signal?: AbortSignal,
  ) => {
    if (!session || !scope) return;
    if (showSpinner) setDataLoading(true);
    setDataError('');
    try {
      const storeQuery = encodeURIComponent(scope.storeId);
      const [taskPayload, clockPayload, consentPayload] = await Promise.all([
        apiRequest<{ items: StaffTask[] }>(
          session,
          `/v1/staff-tasks?storeId=${storeQuery}`,
          { signal },
        ),
        apiRequest<{ session: ClockSession }>(
          session,
          `/v1/attendance/today?storeId=${storeQuery}`,
          { signal },
        ),
        apiRequest<{ items: ConsentRecord[] }>(
          session,
          '/v1/control/consents',
          { signal },
        ),
      ]);
      if (signal?.aborted) return;
      const matching = consentPayload.items.filter(
        (item) => item.subject_id === scope.actorId
          && item.purpose === CONSENT_PURPOSE
          && item.channel === CONSENT_CHANNEL
          && item.version === CONSENT_VERSION,
      );
      setTasks(taskPayload.items);
      setClock(clockPayload.session);
      setLatestConsent(matching.length > 0 ? matching[matching.length - 1] : null);
      try {
        const attendancePayload = await apiRequest<unknown>(
          session,
          attendanceMonthPath(scope.storeId, clockPayload.session.work_date),
          { signal },
        );
        if (!signal?.aborted) {
          const records = projectAttendanceRecords(attendancePayload, scope.actorId);
          setAttendanceRecords(records);
          setCorrectionAttendanceId((current) => (
            records.some((record) => record.id === current)
              ? current
              : records.at(-1)?.id ?? ''
          ));
        }
      } catch {
        if (!signal?.aborted) setAttendanceRecords([]);
      }
      await loadDailyOperations(clockPayload.session.work_date, signal);
    } catch (error) {
      if (signal?.aborted) return;
      setDataError(
        error instanceof Error ? error.message : '운영 데이터를 불러오지 못했습니다.',
      );
    } finally {
      if (!signal?.aborted) setDataLoading(false);
    }
  }, [loadDailyOperations, scope, session]);

  const syncProtectedQueue = useCallback(async () => {
    if (!session || !scope || !(await protectedOfflineQueue.available())) {
      resetQueueStatus();
      return;
    }
    const pending = await protectedOfflineQueue.pending(scope.actorId);
    for (const item of pending) {
      try {
        await apiRequest<unknown>(session, item.request.path, {
          method: item.request.method,
          headers: { 'Idempotency-Key': item.idempotencyKey },
          body: JSON.stringify(item.request.body),
        });
        await protectedOfflineQueue.remove(item.queueId);
      } catch (error) {
        if (isOfflineFailure(error)) break;
        const conflict = error instanceof ApiRequestError && error.status >= 400 && error.status < 500;
        await protectedOfflineQueue.recordFailure(item.queueId, conflict);
      }
    }
    await refreshQueueStatus();
  }, [refreshQueueStatus, resetQueueStatus, scope, session]);

  useEffect(() => {
    if (!session || !scope || !API_BASE) {
      setTasks([]);
      setClock(null);
      setDailyOperations(null);
      setLatestConsent(null);
      setAttendanceRecords([]);
      setDataLoading(false);
      return;
    }
    const controller = new AbortController();
    void loadOperations(true, controller.signal);
    return () => controller.abort();
  }, [loadOperations, scope, session]);

  useEffect(() => {
    if (!session || !scope) return;
    void syncProtectedQueue().catch(resetQueueStatus);
  }, [resetQueueStatus, scope, session, syncProtectedQueue]);

  useEffect(() => {
    if (session && scopeResult && !scopeResult.ok) {
      void protectedOfflineQueue.available().then((available) => (
        available ? protectedOfflineQueue.purgeAll() : undefined
      ));
      resetQueueStatus();
      resetStaffActionState();
    }
  }, [resetQueueStatus, resetStaffActionState, scopeResult, session]);

  async function sendMagicLink() {
    if (!supabase) {
      Alert.alert('설정 필요', 'Supabase 공개 URL과 publishable key를 설정해 주세요.');
      return;
    }
    const { error } = await supabase.auth.signInWithOtp({
      email,
      options: { shouldCreateUser: false, emailRedirectTo: Linking.createURL('/') },
    });
    Alert.alert(
      error ? '전송 실패' : '메일을 확인해 주세요',
      error ? '잠시 후 다시 시도해 주세요.' : '일회용 로그인 링크를 보냈습니다.',
    );
  }

  async function updateConsent(next: boolean): Promise<void> {
    if (!session || !scope || actionBusy) return;
    setActionBusy(true);
    setDataError('');
    try {
      if (next) {
        const payload = await apiRequest<{ item: ConsentRecord }>(
          session,
          '/v1/control/consents',
          {
            method: 'POST',
            body: JSON.stringify({
              subjectId: scope.actorId,
              purpose: CONSENT_PURPOSE,
              channel: CONSENT_CHANNEL,
              version: CONSENT_VERSION,
              status: 'granted',
            }),
          },
        );
        setLatestConsent(payload.item);
      } else if (latestConsent?.status === 'granted') {
        const payload = await apiRequest<{ item: ConsentRecord }>(
          session,
          `/v1/control/consents/${encodeURIComponent(latestConsent.id)}/revoke`,
          { method: 'POST' },
        );
        setLatestConsent(payload.item);
        if (await protectedOfflineQueue.available()) {
          await protectedOfflineQueue.purgeScope(scope.actorId, CONSENT_PURPOSE);
          await refreshQueueStatus();
        }
      }
    } catch (error) {
      const message = error instanceof Error ? error.message : '동의를 기록하지 못했습니다.';
      setDataError(message);
      Alert.alert('동의 처리 실패', message);
    } finally {
      setActionBusy(false);
    }
  }

  async function toggleTask(task: StaffTask): Promise<void> {
    if (!session || actionBusy) return;
    setActionBusy(true);
    setDataError('');
    const status = task.status === 'done' ? 'todo' : 'done';
    const occurredAt = new Date();
    const idempotencyKey = `task-status:${task.id}:${status}`;
    const path = `/v1/staff-tasks/${encodeURIComponent(task.id)}`;
    try {
      const payload = await apiRequest<{ item: StaffTask }>(
        session,
        path,
        {
          method: 'PATCH',
          headers: { 'Idempotency-Key': idempotencyKey },
          body: JSON.stringify({ status }),
        },
      );
      if (await protectedOfflineQueue.available()) {
        await protectedOfflineQueue.remove(`task_status:${idempotencyKey}`);
        await refreshQueueStatus();
      }
      setTasks((current) => current.map(
        (item) => (item.id === task.id ? payload.item : item),
      ));
      if (clock) await loadDailyOperations(clock.work_date);
    } catch (error) {
      if (scope && isOfflineFailure(error)) {
        try {
          await protectedOfflineQueue.enqueue({
            idempotencyKey,
            actionKind: 'task_status',
            subjectId: scope.actorId,
            storeId: scope.storeId,
            purpose: 'staff-task:v1',
            deviceOccurredAt: occurredAt.toISOString(),
            expiresAt: new Date(occurredAt.getTime() + 24 * 60 * 60 * 1000).toISOString(),
            maxRetries: 3,
            request: { method: 'PATCH', path, body: { status } },
          });
          await refreshQueueStatus();
          setDataError('업무 변경은 pending_sync이며 서버 확인 전에는 완료가 아닙니다.');
          return;
        } catch {
          const message = '보호 저장소를 사용할 수 없어 오프라인 업무 변경을 저장하지 않았습니다.';
          setDataError(message);
          Alert.alert('오프라인 저장 차단', message);
          return;
        }
      }
      const message = error instanceof Error ? error.message : '업무 상태를 바꾸지 못했습니다.';
      setDataError(message);
      Alert.alert('업무 처리 실패', message);
    } finally {
      setActionBusy(false);
    }
  }

  async function updateClock(): Promise<void> {
    if (!session || !scope || !clock || actionBusy) return;
    if (clock.state === 'clocked_out') return;
    if (clock.state === 'not_clocked_in' && !consented) return;
    setActionBusy(true);
    setDataError('');
    const occurredAt = new Date();
    const isClockOut = clock.state === 'clocked_in';
    const actionKind = isClockOut ? 'clock_out' : 'clock_in';
    const path = isClockOut ? '/v1/attendance/clock-out' : '/v1/attendance/clock-in';
    const idempotencyKey = `attendance:${scope.actorId}:${clock.work_date}:${actionKind}`;
    const requestBody = {
      storeId: scope.storeId,
      ...(isClockOut && earlyLeaveReason.trim()
        ? { earlyLeaveReason: earlyLeaveReason.trim() }
        : {}),
    };
    try {
      const payload = await apiRequest<{ session: ClockSession }>(
        session,
        path,
        {
          method: 'POST',
          headers: { 'Idempotency-Key': idempotencyKey },
          body: JSON.stringify(requestBody),
        },
      );
      if (await protectedOfflineQueue.available()) {
        await protectedOfflineQueue.remove(`${actionKind}:${idempotencyKey}`);
        await refreshQueueStatus();
      }
      setClock(payload.session);
      if (payload.session.state === 'clocked_out') setEarlyLeaveReason('');
      await loadDailyOperations(payload.session.work_date);
    } catch (error) {
      if (isOfflineFailure(error)) {
        try {
          await protectedOfflineQueue.enqueue({
            idempotencyKey,
            actionKind,
            subjectId: scope.actorId,
            storeId: scope.storeId,
            purpose: CONSENT_PURPOSE,
            deviceOccurredAt: occurredAt.toISOString(),
            expiresAt: new Date(occurredAt.getTime() + 24 * 60 * 60 * 1000).toISOString(),
            maxRetries: 3,
            request: { method: 'POST', path, body: requestBody },
          });
          await refreshQueueStatus();
          setDataError('출퇴근 기록은 pending_sync이며 서버 확인 전에는 완료가 아닙니다.');
          return;
        } catch {
          const message = '보호 저장소를 사용할 수 없어 오프라인 출퇴근 기록을 저장하지 않았습니다.';
          setDataError(message);
          Alert.alert('오프라인 저장 차단', message);
          return;
        }
      }
      const message = error instanceof Error ? error.message : '출퇴근을 기록하지 못했습니다.';
      setDataError(message);
      Alert.alert('출퇴근 처리 실패', message);
    } finally {
      setActionBusy(false);
    }
  }

  async function runStaffAction<T>(
    action: StaffActionRequest,
    eventName: MobileEventName,
    successMessage: string,
    onSuccess?: (payload: T) => void,
  ): Promise<void> {
    if (!session || !scope || actionBusy) return;
    setActionBusy(true);
    setStaffActionStatus('');
    localTelemetry.record(eventName, 'attempted');
    const occurredAt = new Date();
    try {
      const payload = await apiRequest<T>(session, action.path, {
        method: 'POST',
        headers: { 'Idempotency-Key': action.idempotencyKey },
        body: JSON.stringify(action.body),
      });
      if (await protectedOfflineQueue.available()) {
        await protectedOfflineQueue.remove(`${action.actionKind}:${action.idempotencyKey}`);
        await refreshQueueStatus();
      }
      onSuccess?.(payload);
      localTelemetry.record(eventName, 'succeeded');
      setStaffActionStatus(successMessage);
    } catch (error) {
      if (isOfflineFailure(error)) {
        try {
          await protectedOfflineQueue.enqueue({
            idempotencyKey: action.idempotencyKey,
            actionKind: action.actionKind,
            subjectId: scope.actorId,
            storeId: scope.storeId,
            purpose: action.purpose,
            deviceOccurredAt: occurredAt.toISOString(),
            expiresAt: new Date(occurredAt.getTime() + 24 * 60 * 60 * 1000).toISOString(),
            maxRetries: 3,
            request: { method: 'POST', path: action.path, body: action.body },
          });
          await refreshQueueStatus();
          localTelemetry.record(eventName, 'queued');
          setStaffActionStatus('pending_sync: 보호 저장소에 대기 중이며 서버 접수 완료가 아닙니다.');
          return;
        } catch {
          const message = '보호 저장소를 사용할 수 없어 오프라인 요청을 저장하지 않았습니다.';
          localTelemetry.record(eventName, 'failed');
          setStaffActionStatus(message);
          Alert.alert('오프라인 저장 차단', message);
          return;
        }
      }
      const message = error instanceof Error ? error.message : '요청을 처리하지 못했습니다.';
      localTelemetry.record(eventName, 'failed');
      setStaffActionStatus(message);
      Alert.alert('직원 요청 처리 실패', message);
    } finally {
      setActionBusy(false);
    }
  }

  function buildOrReport(build: () => StaffActionRequest): StaffActionRequest | null {
    try {
      return build();
    } catch (error) {
      const message = error instanceof Error ? error.message : '입력값을 확인해 주세요.';
      setStaffActionStatus(message);
      Alert.alert('입력 확인 필요', message);
      return null;
    }
  }

  async function respondToVacancy(response: VacancyResponse): Promise<void> {
    const action = buildOrReport(() => vacancyResponseRequest(vacancyId, response));
    if (action) {
      await runStaffAction(action, 'vacancy_response', `결원 응답이 접수되었습니다 · ${response}`);
      await loadVacancyStatus();
    }
  }

  async function withdrawVacancyResponse(): Promise<void> {
    const action = buildOrReport(() => vacancyWithdrawalRequest(vacancyId, vacancyReason));
    if (action) {
      await runStaffAction(action, 'vacancy_withdrawal', '가능 응답 철회가 접수되었습니다.');
      await loadVacancyStatus();
    }
  }

  async function objectToVacancy(): Promise<void> {
    const action = buildOrReport(() => vacancyObjectionRequest(vacancyId, vacancyReason));
    if (action) {
      await runStaffAction(action, 'vacancy_objection', '배정 이의가 접수되어 사람 검토를 기다립니다.');
      await loadVacancyStatus();
    }
  }

  async function requestAttendanceCorrection(): Promise<void> {
    if (!scope) return;
    const action = buildOrReport(() => attendanceCorrectionRequest({
      storeId: scope.storeId,
      actorId: scope.actorId,
      attendanceId: correctionAttendanceId,
      actualIn: correctionActualIn,
      actualOut: correctionActualOut,
      correctionReason,
    }));
    if (!action) return;
    await runStaffAction<unknown>(
      action,
      'attendance_correction_request',
      '근태 정정 요청이 접수되어 A2 사람 검토를 기다립니다.',
      (payload) => {
        const view = projectCreatedCorrection(payload, scope.actorId);
        setCorrection(view);
        setCorrectionId(view.id);
      },
    );
  }

  async function loadCorrectionStatus(): Promise<void> {
    if (!session || !scope || actionBusy) return;
    let path: string;
    try {
      path = attendanceCorrectionStatusPath(correctionId);
    } catch (error) {
      const message = error instanceof Error ? error.message : '정정 ID를 확인해 주세요.';
      setStaffActionStatus(message);
      return;
    }
    setActionBusy(true);
    localTelemetry.record('attendance_correction_status', 'attempted');
    try {
      const payload = await apiRequest<unknown>(session, path);
      const view = projectCorrectionDetail(payload, scope.actorId);
      setCorrection(view);
      localTelemetry.record('attendance_correction_status', 'succeeded');
      setStaffActionStatus(`근태 정정 상태 · ${view.state} · version ${view.version}`);
    } catch (error) {
      localTelemetry.record('attendance_correction_status', 'failed');
      setStaffActionStatus(error instanceof Error ? error.message : '근태 정정 상태를 불러오지 못했습니다.');
    } finally {
      setActionBusy(false);
    }
  }

  async function followUpCorrection(actionName: 'dispute' | 'withdraw'): Promise<void> {
    if (!scope || !correction) return;
    const action = buildOrReport(() => (
      actionName === 'dispute'
        ? attendanceCorrectionDisputeRequest(correction.id, correction.version, correctionReason)
        : attendanceCorrectionWithdrawalRequest(correction.id, correction.version, correctionReason)
    ));
    if (!action) return;
    await runStaffAction<unknown>(
      action,
      actionName === 'dispute'
        ? 'attendance_correction_dispute'
        : 'attendance_correction_withdrawal',
      actionName === 'dispute'
        ? '정정 결정 이의가 접수되어 다시 검토합니다.'
        : '근태 정정 요청이 철회되었습니다.',
      (payload) => setCorrection(projectCreatedCorrection(payload, scope.actorId)),
    );
  }

  async function submitIncident(): Promise<void> {
    if (!session || !scope || actionBusy) return;
    const reportId = incidentReportId || newIncidentReportId(scope.actorId);
    if (!incidentReportId) setIncidentReportId(reportId);
    setActionBusy(true);
    setIncidentStatus('');
    const deviceOccurredAt = new Date();
    const payload = buildIncidentIntake({
      storeId: scope.storeId,
      incidentType,
      reportId,
      currentDanger: incidentCurrentDanger,
      majorOperationalImpact: incidentMajorImpact,
      now: deviceOccurredAt,
    });
    try {
      const result = await apiRequest<IncidentMutation>(session, '/v1/incidents', {
        method: 'POST',
        headers: { 'Idempotency-Key': payload.sourceRef },
        body: JSON.stringify(payload),
      });
      if (await protectedOfflineQueue.available()) {
        await protectedOfflineQueue.remove(`incident_report:${payload.sourceRef}`);
        await refreshQueueStatus();
      }
      setIncidentStatus(
        result.deduplicated
          ? '같은 보고가 이미 접수되어 기존 사건을 표시합니다.'
          : `보고가 접수되었습니다 · ${result.item.state}`,
      );
      setIncidentCurrentDanger(null);
      setIncidentMajorImpact(false);
      setIncidentReportId(newIncidentReportId(scope.actorId));
    } catch (error) {
      if (isOfflineFailure(error)) {
        try {
          const queued = await protectedOfflineQueue.enqueue({
            idempotencyKey: payload.sourceRef,
            actionKind: 'incident_report',
            subjectId: scope.actorId,
            storeId: scope.storeId,
            purpose: 'incident-report:v1',
            deviceOccurredAt: deviceOccurredAt.toISOString(),
            expiresAt: new Date(deviceOccurredAt.getTime() + 24 * 60 * 60 * 1000).toISOString(),
            maxRetries: 3,
            request: { method: 'POST', path: '/v1/incidents', body: { ...payload } },
          });
          await refreshQueueStatus();
          setIncidentStatus(
            `${queued.status}: 보호 저장소에 대기 중이며 아직 접수 완료가 아닙니다.`,
          );
          return;
        } catch {
          const message = '보호 저장소를 사용할 수 없어 오프라인 보고를 저장하지 않았습니다.';
          setIncidentStatus(message);
          Alert.alert('오프라인 저장 차단', message);
          return;
        }
      }
      const message = error instanceof Error ? error.message : '사건을 보고하지 못했습니다.';
      setIncidentStatus(message);
      Alert.alert('보고 접수 실패', message);
    } finally {
      setActionBusy(false);
    }
  }

  if (loading) {
    return (
      <SafeAreaView style={styles.center}>
        <ActivityIndicator color="#2b5945" />
      </SafeAreaView>
    );
  }

  if (!session) {
    return (
      <SafeAreaView style={styles.safe}>
        <View style={styles.topBar}>
          <Text style={styles.wordmark}>STORE OS</Text>
          <Text style={styles.topMeta}>STAFF ACCESS</Text>
        </View>
        <View style={styles.login}>
          <Text style={styles.kicker}>내 가게 매니저 · 직원용</Text>
          <Text style={styles.loginTitle}>오늘 가게 일,{`\n`}한 화면에서 끝내요</Text>
          <Text style={styles.body}>초대받은 업무 이메일로 일회용 링크를 보내드릴게요.</Text>
          <TextInput
            style={styles.input}
            value={email}
            onChangeText={setEmail}
            autoCapitalize="none"
            keyboardType="email-address"
            placeholder="name@store.co.kr"
            placeholderTextColor="#767676"
            accessibilityLabel="업무 이메일"
          />
          <Pressable
            accessibilityRole="button"
            accessibilityLabel="매직링크 받기"
            style={({ pressed }) => [styles.primary, pressed && styles.pressed]}
            onPress={() => { void sendMagicLink(); }}
          >
            <Text style={styles.primaryText}>매직링크 받기</Text>
          </Pressable>
          <Text style={styles.loginNote}>일회용 링크 · 비밀번호 없음 · 승인된 직원만</Text>
        </View>
      </SafeAreaView>
    );
  }

  if (!scope || !API_BASE) {
    const reason = !API_BASE
      ? 'EXPO_PUBLIC_STOREOS_API_URL이 설정되지 않았습니다.'
      : scopeResult && !scopeResult.ok
        ? scopeResult.reason
        : '직원 권한 범위를 확인할 수 없습니다.';
    return (
      <SafeAreaView style={styles.safe}>
        <View style={styles.topBar}>
          <Text style={styles.wordmark}>STORE OS</Text>
          <Text style={styles.topMeta}>ACCESS BLOCKED</Text>
        </View>
        <View style={styles.blocked}>
          <Text style={styles.kicker}>직원 범위 확인 필요</Text>
          <Text style={styles.blockedTitle}>매장 권한을{`\n`}확인할 수 없습니다</Text>
          <Text style={styles.body}>{reason}</Text>
          <Pressable
            accessibilityRole="button"
            accessibilityLabel="다른 계정으로 로그인"
            style={({ pressed }) => [styles.primary, pressed && styles.pressed]}
            onPress={() => { void supabase?.auth.signOut(); }}
          >
            <Text style={styles.primaryText}>다른 계정으로 로그인</Text>
          </Pressable>
        </View>
      </SafeAreaView>
    );
  }

  if (dataLoading || !clock) {
    return (
      <SafeAreaView style={styles.center}>
        {dataLoading ? <ActivityIndicator color="#2b5945" /> : null}
        <Text style={styles.loadingText}>오늘의 운영 데이터를 불러오는 중입니다.</Text>
        {dataError ? <Text style={styles.warning}>{dataError}</Text> : null}
        {!dataLoading && dataError ? (
          <Pressable
            accessibilityRole="button"
            accessibilityLabel="운영 데이터 다시 불러오기"
            style={({ pressed }) => [styles.retry, pressed && styles.pressed]}
            onPress={() => { void loadOperations(); }}
          >
            <Text style={styles.retryText}>다시 시도</Text>
          </Pressable>
        ) : null}
      </SafeAreaView>
    );
  }

  const remainingTasks = tasks.filter((task) => task.status !== 'done').length;
  const clockDisabled = actionBusy
    || clock.state === 'clocked_out'
    || (clock.state === 'not_clocked_in' && !consented);
  const clockButtonLabel = clock.state === 'clocked_in'
    ? '퇴근 기록'
    : clock.state === 'clocked_out'
      ? '근무 기록 완료'
      : '출근 기록';
  const selectedIncidentIndex = incidentOptions.findIndex((item) => item.value === incidentType);
  const selectedIncident = incidentOptions[selectedIncidentIndex] ?? incidentOptions[0];
  const verifiedVacancy = vacancy?.id === vacancyId.toLowerCase() ? vacancy : null;
  const canSubmitVacancy = verifiedVacancy?.availableActions.includes('submit_response') ?? false;
  const canWithdrawVacancy = verifiedVacancy?.availableActions.includes('withdraw_response') ?? false;
  const canObjectToVacancy = verifiedVacancy?.availableActions.includes('submit_objection') ?? false;
  const syncStatusLabel = actionBusy
    ? '처리 중'
    : syncConflictCount > 0
      ? `conflict ${syncConflictCount}건 확인 필요`
      : terminalFailureCount > 0
        ? `재시도 종료 ${terminalFailureCount}건`
        : pendingSyncCount > 0
          ? `pending_sync ${pendingSyncCount}건`
          : '동기화됨';

  return (
    <SafeAreaView style={styles.safe}>
      <View style={styles.topBar}>
        <Text style={styles.wordmark}>STORE OS</Text>
        <View
          style={styles.syncStatus}
          accessible
          accessibilityLabel={`동기화 상태, ${syncStatusLabel}`}
        >
          <View style={[
            styles.syncDot,
            (syncConflictCount > 0 || terminalFailureCount > 0) && styles.syncDotWarning,
          ]} />
          <Text style={styles.topMeta}>{syncStatusLabel}</Text>
        </View>
      </View>
      <ScrollView contentContainerStyle={styles.page} showsVerticalScrollIndicator={false}>
        {dataError ? <Text style={styles.errorBanner}>{dataError}</Text> : null}
        <View style={styles.hero}>
          <Text style={styles.heroKicker}>
            매장 {scope.storeId.slice(0, 8)} · {session.user.email ?? '직원'}
          </Text>
          <Text style={styles.title}>오늘의 운영</Text>
          <Text style={styles.heroBody}>지금 필요한 업무와 근무 상태만 빠르게 처리하세요.</Text>
          <View style={styles.heroRule} />
          <View style={styles.metricRow}>
            <View>
              <Text style={styles.metricLabel}>남은 업무</Text>
              <Text style={styles.metricValue}>{remainingTasks}</Text>
            </View>
            <View style={styles.metricRight}>
              <Text style={styles.metricLabel}>근무 상태</Text>
              <Text style={styles.metricState}>{clockLabel(clock.state)}</Text>
            </View>
          </View>
        </View>

        <View style={styles.sectionHeading}>
          <Text style={styles.sectionIndex}>01</Text>
          <Text style={styles.sectionTitle}>근무 준비</Text>
        </View>
        <View style={styles.operationalBlock}>
          <View style={styles.row}>
            <View style={styles.grow}>
              <Text style={styles.cardTitle}>근태 기록 이용 동의</Text>
              <Text style={styles.caption}>출퇴근 시각을 기록·보관하는 목적과 범위를 확인했습니다.</Text>
            </View>
            <Switch
              accessibilityLabel="근태 기록 이용 동의"
              value={consented}
              disabled={actionBusy}
              onValueChange={(next) => { void updateConsent(next); }}
              trackColor={{ false: '#b9b9b9', true: '#2b5945' }}
              ios_backgroundColor="#b9b9b9"
            />
          </View>
          {!consented && clock.state === 'not_clocked_in' ? (
            <Text style={styles.warning}>동의를 완료하면 출퇴근을 기록할 수 있어요.</Text>
          ) : null}
          {clock.state === 'clocked_in' ? (
            <TextInput
              style={styles.reasonInput}
              value={earlyLeaveReason}
              onChangeText={setEarlyLeaveReason}
              placeholder="조기 퇴근 사유 (해당할 때 필수)"
              placeholderTextColor="#767676"
              maxLength={500}
              accessibilityLabel="조기 퇴근 사유"
            />
          ) : null}
          {clock.attendance ? (
            <Text style={styles.clockDetail}>
              근태 상태 {clock.attendance.status} · {clock.attendance.worked_hours}시간
            </Text>
          ) : null}
        </View>

        <View style={styles.sectionHeading}>
          <Text style={styles.sectionIndex}>02</Text>
          <Text style={styles.sectionTitle} accessibilityRole="header">결원 응답 · 근태 정정</Text>
        </View>
        <View style={styles.staffActionBlock}>
          <Text style={styles.cardTitle}>결원 가능 여부 응답</Text>
          <Text style={styles.caption}>
            알림이나 앱 링크에 포함된 결원 ID에 본인이 직접 응답합니다. 거절·무응답은 불이익으로 자동 해석되지 않습니다.
          </Text>
          <TextInput
            style={styles.staffActionInput}
            value={vacancyId}
            onChangeText={setVacancyId}
            autoCapitalize="none"
            autoCorrect={false}
            placeholder="결원 ID"
            placeholderTextColor="#767676"
            accessibilityLabel="결원 ID"
          />
          <Pressable
            accessibilityRole="button"
            disabled={actionBusy || !UUID_PATTERN.test(vacancyId)}
            style={({ pressed }) => [
              styles.staffActionSecondary,
              (actionBusy || !UUID_PATTERN.test(vacancyId)) && styles.disabled,
              pressed && styles.pressed,
            ]}
            onPress={() => { void loadVacancyStatus(); }}
          >
            <Text style={styles.staffActionSecondaryText}>내 결원 상태 조회</Text>
          </Pressable>
          {verifiedVacancy ? (
            <View style={styles.correctionStatus} accessibilityLiveRegion="polite">
              <Text style={styles.cardTitle}>
                {formatApiTimestamp(verifiedVacancy.shiftStartAt)} ~ {formatApiTimestamp(verifiedVacancy.shiftEndAt)}
              </Text>
              <Text style={styles.caption}>
                관계 {verifiedVacancy.relations.join(', ')} · 응답 {verifiedVacancy.responseState} · 이의 {verifiedVacancy.objectionState}
              </Text>
              <Text style={styles.caption}>
                외부 연락 0건 · 서버가 허용한 본인 행동만 아래에 활성화됩니다.
              </Text>
            </View>
          ) : null}
          <View style={styles.staffActionButtons}>
            {([
              ['available', '가능'],
              ['unavailable', '불가능'],
              ['question', '질문 있음'],
            ] as const).map(([value, label]) => (
              <Pressable
                key={value}
                accessibilityRole="button"
                accessibilityLabel={`결원 응답 ${label}`}
                disabled={
                  actionBusy
                  || !canSubmitVacancy
                  || !verifiedVacancy?.responseOptions.includes(value)
                }
                style={({ pressed }) => [
                  styles.staffActionButton,
                  (
                    actionBusy
                    || !canSubmitVacancy
                    || !verifiedVacancy?.responseOptions.includes(value)
                  ) && styles.disabled,
                  pressed && styles.pressed,
                ]}
                onPress={() => { void respondToVacancy(value); }}
              >
                <Text style={styles.staffActionButtonText}>{label}</Text>
              </Pressable>
            ))}
          </View>
          <TextInput
            style={[styles.staffActionInput, styles.staffActionReason]}
            value={vacancyReason}
            onChangeText={setVacancyReason}
            multiline
            maxLength={1000}
            placeholder="철회 또는 배정 이의 사유"
            placeholderTextColor="#767676"
            accessibilityLabel="결원 응답 철회 또는 이의 사유"
          />
          <View style={styles.staffActionButtons}>
            <Pressable
              accessibilityRole="button"
              disabled={actionBusy || !canWithdrawVacancy}
              style={({ pressed }) => [
                styles.staffActionSecondary,
                (actionBusy || !canWithdrawVacancy) && styles.disabled,
                pressed && styles.pressed,
              ]}
              onPress={() => { void withdrawVacancyResponse(); }}
            >
              <Text style={styles.staffActionSecondaryText}>가능 응답 철회</Text>
            </Pressable>
            <Pressable
              accessibilityRole="button"
              disabled={actionBusy || !canObjectToVacancy}
              style={({ pressed }) => [
                styles.staffActionSecondary,
                (actionBusy || !canObjectToVacancy) && styles.disabled,
                pressed && styles.pressed,
              ]}
              onPress={() => { void objectToVacancy(); }}
            >
              <Text style={styles.staffActionSecondaryText}>배정 이의 제기</Text>
            </Pressable>
          </View>

          <View style={styles.staffActionRule} />
          <Text style={styles.cardTitle}>내 출퇴근 정정 요청</Text>
          <Text style={styles.caption}>
            원기록은 바꾸지 않고 별도 정정 이력을 남깁니다. 모든 정정은 급여 영향이 있는 A2 사람 검토입니다.
          </Text>
          {attendanceRecords.slice(-5).reverse().map((record) => (
            <Pressable
              key={record.id}
              accessibilityRole="radio"
              accessibilityState={{ selected: correctionAttendanceId === record.id }}
              style={({ pressed }) => [
                styles.attendanceRecord,
                correctionAttendanceId === record.id && styles.attendanceRecordSelected,
                pressed && styles.pressed,
              ]}
              onPress={() => setCorrectionAttendanceId(record.id)}
            >
              <Text style={styles.attendanceRecordTitle}>{record.workDate} · {record.status}</Text>
              <Text style={styles.caption}>{record.id.slice(0, 8)} 원기록</Text>
            </Pressable>
          ))}
          {attendanceRecords.length === 0 ? (
            <Text style={styles.caption}>이번 달 본인 근태 원기록을 불러오지 못했거나 기록이 없습니다.</Text>
          ) : null}
          <TextInput
            style={styles.staffActionInput}
            value={correctionAttendanceId}
            onChangeText={setCorrectionAttendanceId}
            autoCapitalize="none"
            autoCorrect={false}
            placeholder="정정할 원기록 ID"
            placeholderTextColor="#767676"
            accessibilityLabel="정정할 근태 원기록 ID"
          />
          <TextInput
            style={styles.staffActionInput}
            value={correctionActualIn}
            onChangeText={setCorrectionActualIn}
            autoCapitalize="none"
            placeholder="실제 출근 시각 (예: 2026-07-14T09:00:00+09:00)"
            placeholderTextColor="#767676"
            accessibilityLabel="정정할 실제 출근 시각"
          />
          <TextInput
            style={styles.staffActionInput}
            value={correctionActualOut}
            onChangeText={setCorrectionActualOut}
            autoCapitalize="none"
            placeholder="실제 퇴근 시각 (선택)"
            placeholderTextColor="#767676"
            accessibilityLabel="정정할 실제 퇴근 시각"
          />
          <TextInput
            style={[styles.staffActionInput, styles.staffActionReason]}
            value={correctionReason}
            onChangeText={setCorrectionReason}
            multiline
            maxLength={1000}
            placeholder="정정·철회·이의 사유"
            placeholderTextColor="#767676"
            accessibilityLabel="근태 정정 사유"
          />
          <Pressable
            accessibilityRole="button"
            disabled={actionBusy}
            style={({ pressed }) => [styles.staffActionSubmit, pressed && styles.pressed]}
            onPress={() => { void requestAttendanceCorrection(); }}
          >
            <Text style={styles.staffActionSubmitText}>A2 검토 요청</Text>
          </Pressable>
          <TextInput
            style={styles.staffActionInput}
            value={correctionId}
            onChangeText={setCorrectionId}
            autoCapitalize="none"
            autoCorrect={false}
            placeholder="근태 정정 ID"
            placeholderTextColor="#767676"
            accessibilityLabel="조회할 근태 정정 ID"
          />
          <Pressable
            accessibilityRole="button"
            disabled={actionBusy}
            style={({ pressed }) => [styles.staffActionSecondary, pressed && styles.pressed]}
            onPress={() => { void loadCorrectionStatus(); }}
          >
            <Text style={styles.staffActionSecondaryText}>정정 상태 조회</Text>
          </Pressable>
          {correction ? (
            <View style={styles.correctionStatus} accessibilityLiveRegion="polite">
              <Text style={styles.cardTitle}>상태 {correction.state} · version {correction.version}</Text>
              <Text style={styles.caption}>
                원기록 {correction.originalWorkDate ?? correction.originalAttendanceId.slice(0, 8)}
                {correction.originalStatus ? ` · ${correction.originalStatus}` : ''}
              </Text>
              <View style={styles.staffActionButtons}>
                {correction.availableActions.includes('withdraw') ? (
                  <Pressable
                    accessibilityRole="button"
                    disabled={actionBusy}
                    style={({ pressed }) => [styles.staffActionSecondary, pressed && styles.pressed]}
                    onPress={() => { void followUpCorrection('withdraw'); }}
                  >
                    <Text style={styles.staffActionSecondaryText}>정정 요청 철회</Text>
                  </Pressable>
                ) : null}
                {correction.availableActions.includes('dispute') ? (
                  <Pressable
                    accessibilityRole="button"
                    disabled={actionBusy}
                    style={({ pressed }) => [styles.staffActionSecondary, pressed && styles.pressed]}
                    onPress={() => { void followUpCorrection('dispute'); }}
                  >
                    <Text style={styles.staffActionSecondaryText}>결정 이의 제기</Text>
                  </Pressable>
                ) : null}
              </View>
            </View>
          ) : null}
          {staffActionStatus ? (
            <Text style={styles.staffActionStatus} accessibilityLiveRegion="polite">
              {staffActionStatus}
            </Text>
          ) : null}
        </View>

        <View style={styles.sectionHeading}>
          <Text style={styles.sectionIndex}>03</Text>
          <Text style={styles.sectionTitle} accessibilityRole="header">오픈·마감 · 증빙</Text>
        </View>
        <View style={styles.dailyBlock}>
          {!dailyOperations || dailyOperations.kind === 'unavailable' ? (
            <View accessibilityRole="alert">
              <Text style={styles.cardTitle}>오픈·마감 현황 준비 중</Text>
              <Text style={styles.caption}>
                {dailyOperations?.kind === 'unavailable'
                  ? dailyOperations.reason
                  : '서버 현황을 확인하고 있습니다.'}
              </Text>
              <Text style={styles.dailyDisclosure}>표시할 수 없는 값을 임의로 채우지 않습니다.</Text>
            </View>
          ) : (
            <>
              <View style={styles.dailyHeader}>
                <View style={styles.grow}>
                  <Text style={styles.cardTitle}>{dailyOperations.businessDate} 운영 현황</Text>
                  <Text style={styles.caption}>직원 본인 범위로 서버에서 조회한 읽기 전용 결과</Text>
                </View>
                <Text
                  style={[
                    styles.sourceBadge,
                    dailyOperations.sourceStatus !== 'fresh' && styles.sourceBadgeWarning,
                  ]}
                  accessibilityRole={dailyOperations.sourceStatus === 'fresh' ? 'text' : 'alert'}
                >
                  {dailyOperations.sourceStatusLabel}
                </Text>
              </View>
              <View style={styles.dailyMetricRow}>
                <View style={styles.dailyMetric}>
                  <Text style={styles.dailyMetricValue}>{dailyOperations.totalTaskCount}</Text>
                  <Text style={styles.dailyMetricLabel}>오늘 업무</Text>
                </View>
                <View style={styles.dailyMetric}>
                  <Text style={styles.dailyMetricValue}>{dailyOperations.completedTaskCount}</Text>
                  <Text style={styles.dailyMetricLabel}>서버 완료</Text>
                </View>
                <View style={styles.dailyMetric}>
                  <Text style={styles.dailyMetricValue}>{dailyOperations.pendingTaskCount}</Text>
                  <Text style={styles.dailyMetricLabel}>미완료</Text>
                </View>
              </View>
              <Text style={styles.dailyDisclosure}>
                현재 API는 오픈/마감 단계를 분리해 주지 않아 오늘 운영 업무 전체로 표시하며, 제목으로 단계를 추정하지 않습니다.
              </Text>
              <View
                style={styles.sourcePanel}
                accessible
                accessibilityLabel={`실제 출처 상태. ${dailyOperations.sourceModeLabel}. ${dailyOperations.sourceStatusLabel}. 출처 ${dailyOperations.sources.length}건.`}
              >
                <Text style={styles.panelEyebrow}>실제 SOURCE 상태</Text>
                <Text style={styles.panelTitle}>{dailyOperations.sourceModeLabel}</Text>
                <Text style={styles.caption}>
                  출처 {dailyOperations.sources.length}건 · stale {dailyOperations.staleSourceCount}건 · {dailyOperations.deliveryEvidenceLevel} · {dailyOperations.effectCapability}
                </Text>
                <Text style={styles.panelTimestamp}>
                  서버 projection 기준 {formatApiTimestamp(dailyOperations.projectionAsOf)}
                </Text>
              </View>
              <View
                style={styles.evidencePanel}
                accessible
                accessibilityLabel={`증빙 상태. 제출 증빙 ${dailyOperations.manualEvidence.length}건. 업무 증빙 참조 ${dailyOperations.taskEvidenceRefCount}건.`}
              >
                <Text style={styles.panelEyebrow}>증빙 요청·제출 상태</Text>
                <Text style={styles.panelTitle}>
                  제출 증빙 {dailyOperations.manualEvidence.length}건 · 업무 증빙 참조 {dailyOperations.taskEvidenceRefCount}건
                </Text>
                {dailyOperations.manualEvidence.map((item) => (
                  <Text key={item.id} style={styles.evidenceLine}>
                    {item.manualId ?? '증빙 항목'} · {item.status} · {formatApiTimestamp(item.capturedAt)}
                  </Text>
                ))}
                <Text style={styles.caption}>
                  이 read model은 item별 증빙 요구 조건을 제공하지 않으므로, 증빙 요청 여부를 추정하지 않습니다. 아래 체크리스트의 명시적 요청을 확인하세요.
                </Text>
              </View>
              <Text style={styles.proposalNotice}>
                {dailyOperations.availableActions.length > 0
                  ? `서버 제안 ${dailyOperations.availableActions.length}건은 확정 지시가 아닙니다. 이 앱에서 지원하지 않는 행동은 실행하지 않습니다.`
                  : '이 읽기 응답에는 실행 제안이 없습니다. Agent 안내가 생겨도 확정 지시로 자동 표시하지 않습니다.'}
              </Text>
            </>
          )}
        </View>

        <View style={styles.sectionHeading}>
          <Text style={styles.sectionIndex}>04</Text>
          <Text style={styles.sectionTitle} accessibilityRole="header">체크리스트</Text>
          <Text style={styles.sectionCount}>{remainingTasks}개 남음</Text>
        </View>
        <View style={styles.taskList}>
          {tasks.length === 0 ? (
            <Text style={styles.empty}>오늘 배정된 업무가 없습니다.</Text>
          ) : tasks.map((task, index) => (
            <Pressable
              key={task.id}
              accessibilityRole="checkbox"
              accessibilityState={{
                checked: task.status === 'done',
                disabled: actionBusy,
              }}
              accessibilityLabel={`${task.title}, ${taskDetail(task)}`}
              style={({ pressed }) => [styles.task, pressed && styles.taskPressed]}
              disabled={actionBusy}
              onPress={() => { void toggleTask(task); }}
            >
              <Text style={styles.taskIndex}>{String(index + 1).padStart(2, '0')}</Text>
              <View style={[styles.check, task.status === 'done' && styles.checked]}>
                <Text style={styles.checkText}>{task.status === 'done' ? '✓' : ''}</Text>
              </View>
              <View style={styles.grow}>
                <Text style={[styles.taskTitle, task.status === 'done' && styles.strike]}>
                  {task.title}
                </Text>
                <Text style={styles.caption}>{taskDetail(task)}</Text>
              </View>
            </Pressable>
          ))}
        </View>

        <View style={styles.sectionHeading}>
          <Text style={styles.sectionIndex}>05</Text>
          <Text style={styles.sectionTitle} accessibilityRole="header">안전·운영 사건 보고</Text>
        </View>
        <View style={styles.incidentBlock}>
          <Text style={styles.cardTitle}>구조화된 보고</Text>
          <Text style={styles.caption}>
            민감정보나 사람 이름은 입력하지 않습니다. 유형과 현재 위험 여부만 운영 담당자에게 전달합니다.
          </Text>
          <Pressable
            accessibilityRole="button"
            accessibilityLabel={`사건 유형 ${selectedIncident.label}, 다음 유형 선택`}
            disabled={actionBusy}
            style={({ pressed }) => [styles.incidentType, pressed && styles.pressed]}
            onPress={() => {
              const next = incidentOptions[(selectedIncidentIndex + 1) % incidentOptions.length];
              setIncidentType(next.value);
            }}
          >
            <Text style={styles.incidentTypeLabel}>사건 유형</Text>
            <Text style={styles.incidentTypeValue}>{selectedIncident.label} · 변경</Text>
          </Pressable>
          <View style={styles.incidentToggleRow}>
            <View style={styles.grow}>
              <Text style={styles.incidentToggleTitle}>현재 위험이 있나요?</Text>
              <Text style={styles.caption}>확실하지 않으면 켜고 사람에게 먼저 알리세요.</Text>
            </View>
            <Pressable
              accessibilityRole="button"
              accessibilityLabel={`현재 위험 ${
                incidentCurrentDanger === null
                  ? '확인되지 않음'
                  : incidentCurrentDanger
                    ? '있음'
                    : '없음'
              }, 상태 변경`}
              disabled={actionBusy}
              style={({ pressed }) => [styles.triState, pressed && styles.pressed]}
              onPress={() => setIncidentCurrentDanger((current) => (
                current === null ? true : current ? false : null
              ))}
            >
              <Text style={styles.triStateText}>
                {incidentCurrentDanger === null
                  ? '확인되지 않음'
                  : incidentCurrentDanger
                    ? '위험 있음'
                    : '위험 없음'}
              </Text>
            </Pressable>
          </View>
          <View style={styles.incidentToggleRow}>
            <View style={styles.grow}>
              <Text style={styles.incidentToggleTitle}>영업 영향이 큰가요?</Text>
              <Text style={styles.caption}>결제·시설·인력 문제로 운영이 크게 제한되는 경우</Text>
            </View>
            <Switch
              accessibilityLabel="중대한 영업 영향 여부"
              value={incidentMajorImpact}
              disabled={actionBusy}
              onValueChange={setIncidentMajorImpact}
              trackColor={{ false: '#b9b9b9', true: '#b7642e' }}
              ios_backgroundColor="#b9b9b9"
            />
          </View>
          {incidentCurrentDanger !== false || incidentType === 'safety_or_medical' ? (
            <View style={styles.humanFirst} accessibilityRole="alert">
              <Text style={styles.humanFirstTitle}>사람과 긴급기관이 먼저입니다</Text>
              <Text style={styles.humanFirstBody}>
                즉시 안전한 곳으로 이동하고 필요하면 112·119 또는 현장 책임자에게 직접 연락하세요. 이 앱은 긴급 신고를 대신하지 않습니다.
              </Text>
            </View>
          ) : null}
          <Pressable
            accessibilityRole="button"
            accessibilityLabel="운영 사건 보고 접수"
            accessibilityState={{ disabled: actionBusy }}
            disabled={actionBusy}
            style={({ pressed }) => [styles.incidentSubmit, pressed && styles.pressed]}
            onPress={() => { void submitIncident(); }}
          >
            <Text style={styles.incidentSubmitText}>{actionBusy ? '접수 중…' : '운영 담당자에게 보고'}</Text>
          </Pressable>
          {incidentStatus ? (
            <Text style={styles.incidentStatus} accessibilityLiveRegion="polite">
              {incidentStatus}
            </Text>
          ) : null}
          <Text style={styles.incidentFootnote}>외부 연락·의료·법적 판단·물리 조치는 자동 실행되지 않습니다.</Text>
          {pendingSyncCount > 0 ? (
            <Text style={styles.warning} accessibilityLiveRegion="polite">
              오프라인 작업 {pendingSyncCount}건은 pending_sync 상태이며 서버 확인 전에는 완료가 아닙니다.
            </Text>
          ) : null}
        </View>

        <View style={styles.sectionHeading}>
          <Text style={styles.sectionIndex}>06</Text>
          <Text style={styles.sectionTitle} accessibilityRole="header">요청 목적과 직원 권리</Text>
        </View>
        <View style={styles.rightsBlock}>
          <View
            style={styles.rightsCard}
            accessible
            accessibilityLabel={`${staffRightsNotice.agentProposal} ${staffRightsNotice.purpose} ${staffRightsNotice.visibility} ${staffRightsNotice.refusal}`}
          >
            <Text style={styles.cardTitle}>제안과 확정 지시를 구분합니다</Text>
            <Text style={styles.rightsText}>{staffRightsNotice.agentProposal}</Text>
            <Text style={styles.rightsText}>{staffRightsNotice.purpose}</Text>
            <Text style={styles.rightsText}>{staffRightsNotice.visibility}</Text>
            <Text style={styles.rightsText}>{staffRightsNotice.refusal}</Text>
          </View>
          {[staffRightsNotice.correction, staffRightsNotice.vacancy].map((notice) => (
            <View
              key={notice.title}
              style={styles.preparingCard}
              accessible
              accessibilityLabel={`${notice.title}. ${notice.body}. 위 직원 응답·정정 영역에서 실행 가능.`}
            >
              <Text style={styles.preparingTitle}>{notice.title}</Text>
              <Text style={styles.rightsText}>{notice.body}</Text>
              <Text style={styles.preparingStatus}>위 직원 응답·정정 영역에서 실행 가능</Text>
            </View>
          ))}
          <View style={styles.syncMeaning} accessible>
            <Text style={styles.cardTitle}>오프라인 상태 의미</Text>
            <Text style={styles.rightsText}>{staffRightsNotice.pendingSync}</Text>
            <Text style={styles.rightsText}>{staffRightsNotice.conflict}</Text>
            {syncConflictCount > 0 ? (
              <Text style={styles.conflictAlert} accessibilityRole="alert">
                conflict {syncConflictCount}건은 자동 덮어쓰기 없이 확인을 기다리고 있습니다.
              </Text>
            ) : null}
            {terminalFailureCount > 0 ? (
              <Text style={styles.conflictAlert} accessibilityRole="alert">
                자동 재시도가 끝난 작업 {terminalFailureCount}건은 운영 담당자 확인이 필요합니다.
              </Text>
            ) : null}
          </View>
        </View>
      </ScrollView>
      <View style={styles.actionDock}>
        <Pressable
          accessibilityRole="button"
          accessibilityLabel="운영 데이터 새로고침"
          accessibilityState={{ disabled: actionBusy }}
          style={({ pressed }) => [styles.dockSecondary, pressed && styles.pressed]}
          disabled={actionBusy}
          onPress={() => {
            void syncProtectedQueue()
              .catch(resetQueueStatus)
              .then(() => loadOperations(false));
          }}
        >
          <Text style={styles.dockSecondaryText}>새로고침</Text>
        </Pressable>
        <Pressable
          accessibilityRole="button"
          accessibilityLabel={clockButtonLabel}
          accessibilityState={{ disabled: clockDisabled }}
          disabled={clockDisabled}
          style={({ pressed }) => [
            styles.dockPrimary,
            clockDisabled && styles.disabled,
            pressed && styles.pressed,
          ]}
          onPress={() => { void updateClock(); }}
        >
          <Text style={styles.dockPrimaryText}>{clockButtonLabel}</Text>
        </Pressable>
      </View>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: '#f3f3f3' },
  center: {
    flex: 1,
    alignItems: 'center',
    justifyContent: 'center',
    backgroundColor: '#f3f3f3',
    paddingHorizontal: 28,
  },
  topBar: {
    minHeight: 56,
    paddingHorizontal: 20,
    borderBottomWidth: 1,
    borderBottomColor: '#d3d3d3',
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    backgroundColor: '#f3f3f3',
  },
  wordmark: { color: '#1e2124', fontSize: 14, fontWeight: '900', letterSpacing: 1.4 },
  topMeta: { color: '#636363', fontSize: 11, fontWeight: '700', letterSpacing: 1 },
  syncStatus: { flexDirection: 'row', alignItems: 'center', gap: 8 },
  syncDot: { width: 7, height: 7, borderRadius: 4, backgroundColor: '#2b5945' },
  syncDotWarning: { backgroundColor: '#b7642e' },
  login: { flex: 1, justifyContent: 'center', paddingHorizontal: 24, paddingBottom: 56 },
  blocked: { flex: 1, justifyContent: 'center', paddingHorizontal: 24, paddingBottom: 56 },
  blockedTitle: {
    fontSize: 34,
    lineHeight: 39,
    fontWeight: '600',
    color: '#1e2124',
    letterSpacing: -1,
  },
  loginTitle: {
    fontSize: 38,
    lineHeight: 42,
    fontWeight: '600',
    color: '#1e2124',
    letterSpacing: -1.2,
    marginBottom: 18,
  },
  loginNote: {
    marginTop: 16,
    color: '#636363',
    fontSize: 12,
    lineHeight: 18,
    textAlign: 'center',
  },
  loadingText: { color: '#636363', fontSize: 14, lineHeight: 20, marginTop: 14 },
  retry: {
    borderWidth: 1,
    borderColor: '#636363',
    borderRadius: 2,
    marginTop: 18,
    paddingHorizontal: 18,
    paddingVertical: 12,
  },
  retryText: { color: '#1e2124', fontSize: 14, fontWeight: '800' },
  page: { paddingBottom: 32 },
  kicker: {
    color: '#2b5945',
    fontSize: 12,
    fontWeight: '800',
    letterSpacing: 1,
    marginBottom: 14,
  },
  title: { fontSize: 34, lineHeight: 38, fontWeight: '600', color: '#ffffff', letterSpacing: -1 },
  body: { color: '#636363', fontSize: 16, lineHeight: 24, marginTop: 10, marginBottom: 24 },
  input: {
    minHeight: 54,
    backgroundColor: '#ffffff',
    borderRadius: 2,
    paddingHorizontal: 16,
    fontSize: 16,
    color: '#1e2124',
    borderWidth: 1,
    borderColor: '#636363',
    marginBottom: 12,
  },
  primary: {
    minHeight: 54,
    backgroundColor: '#202426',
    borderRadius: 2,
    paddingHorizontal: 16,
    alignItems: 'center',
    justifyContent: 'center',
  },
  primaryText: { color: '#ffffff', fontWeight: '800', fontSize: 16 },
  pressed: { opacity: 0.72 },
  errorBanner: {
    color: '#ffffff',
    backgroundColor: '#8a3f31',
    paddingHorizontal: 20,
    paddingVertical: 12,
    fontSize: 13,
    lineHeight: 19,
  },
  hero: { backgroundColor: '#202426', paddingHorizontal: 20, paddingTop: 34, paddingBottom: 26 },
  heroKicker: {
    color: '#aaaaaa',
    fontSize: 12,
    fontWeight: '800',
    letterSpacing: 1,
    marginBottom: 14,
  },
  heroBody: { color: '#b9b9b9', fontSize: 15, lineHeight: 22, marginTop: 12, maxWidth: 310 },
  heroRule: { height: 1, backgroundColor: '#4a4e50', marginVertical: 24 },
  metricRow: { flexDirection: 'row', alignItems: 'flex-end', justifyContent: 'space-between' },
  metricRight: { alignItems: 'flex-end' },
  metricLabel: {
    color: '#aaaaaa',
    fontSize: 11,
    fontWeight: '700',
    letterSpacing: 1,
    marginBottom: 7,
  },
  metricValue: { color: '#ffffff', fontSize: 40, lineHeight: 42, fontWeight: '500' },
  metricState: { color: '#ffffff', fontSize: 18, lineHeight: 24, fontWeight: '700' },
  sectionHeading: {
    minHeight: 58,
    paddingHorizontal: 20,
    borderBottomWidth: 1,
    borderBottomColor: '#d3d3d3',
    flexDirection: 'row',
    alignItems: 'center',
  },
  sectionIndex: { width: 32, color: '#636363', fontSize: 11, fontWeight: '700', letterSpacing: 0.8 },
  sectionTitle: { color: '#1e2124', fontSize: 17, fontWeight: '800', flex: 1 },
  sectionCount: { color: '#636363', fontSize: 12, fontWeight: '700' },
  operationalBlock: {
    backgroundColor: '#ffffff',
    paddingHorizontal: 20,
    paddingVertical: 20,
    borderBottomWidth: 1,
    borderBottomColor: '#d3d3d3',
  },
  staffActionBlock: {
    backgroundColor: '#ffffff',
    paddingHorizontal: 20,
    paddingVertical: 20,
    borderBottomWidth: 1,
    borderBottomColor: '#d3d3d3',
  },
  staffActionInput: {
    minHeight: 48,
    marginTop: 12,
    borderWidth: 1,
    borderColor: '#767676',
    borderRadius: 2,
    paddingHorizontal: 12,
    color: '#1e2124',
    backgroundColor: '#ffffff',
  },
  staffActionReason: { minHeight: 72, paddingTop: 12, textAlignVertical: 'top' },
  staffActionButtons: { flexDirection: 'row', flexWrap: 'wrap', gap: 8, marginTop: 12 },
  staffActionButton: {
    minHeight: 44,
    minWidth: 92,
    flexGrow: 1,
    borderRadius: 2,
    backgroundColor: '#2b5945',
    alignItems: 'center',
    justifyContent: 'center',
    paddingHorizontal: 12,
  },
  staffActionButtonText: { color: '#ffffff', fontSize: 13, fontWeight: '900' },
  staffActionSecondary: {
    minHeight: 44,
    flexGrow: 1,
    borderWidth: 1,
    borderColor: '#636363',
    borderRadius: 2,
    alignItems: 'center',
    justifyContent: 'center',
    paddingHorizontal: 12,
    paddingVertical: 10,
  },
  staffActionSecondaryText: { color: '#1e2124', fontSize: 13, fontWeight: '800' },
  staffActionSubmit: {
    minHeight: 48,
    marginTop: 12,
    borderRadius: 2,
    backgroundColor: '#202426',
    alignItems: 'center',
    justifyContent: 'center',
    paddingHorizontal: 14,
  },
  staffActionSubmitText: { color: '#ffffff', fontSize: 14, fontWeight: '900' },
  staffActionRule: { height: 1, backgroundColor: '#d3d3d3', marginVertical: 22 },
  attendanceRecord: {
    marginTop: 9,
    borderWidth: 1,
    borderColor: '#d3d3d3',
    borderRadius: 2,
    paddingHorizontal: 12,
    paddingVertical: 10,
  },
  attendanceRecordSelected: { borderColor: '#2b5945', backgroundColor: '#eef3f0' },
  attendanceRecordTitle: { color: '#1e2124', fontSize: 14, fontWeight: '900', marginBottom: 3 },
  correctionStatus: {
    marginTop: 12,
    borderLeftWidth: 4,
    borderLeftColor: '#2b5945',
    backgroundColor: '#eef3f0',
    paddingHorizontal: 12,
    paddingVertical: 12,
  },
  staffActionStatus: { color: '#2b5945', fontSize: 13, lineHeight: 19, fontWeight: '800', marginTop: 12 },
  row: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 16 },
  cardTitle: { fontSize: 16, fontWeight: '800', color: '#1e2124', marginBottom: 6 },
  caption: { color: '#636363', fontSize: 14, lineHeight: 20 },
  warning: { marginTop: 14, color: '#b7642e', fontSize: 13, lineHeight: 20, textAlign: 'center' },
  reasonInput: {
    minHeight: 48,
    marginTop: 16,
    borderWidth: 1,
    borderColor: '#767676',
    borderRadius: 2,
    paddingHorizontal: 14,
    color: '#1e2124',
    backgroundColor: '#ffffff',
  },
  clockDetail: { marginTop: 14, color: '#2b5945', fontSize: 13, fontWeight: '800' },
  disabled: { opacity: 0.35 },
  taskList: { backgroundColor: '#ffffff' },
  empty: { color: '#636363', fontSize: 14, lineHeight: 20, paddingHorizontal: 20, paddingVertical: 24 },
  task: {
    minHeight: 78,
    flexDirection: 'row',
    alignItems: 'center',
    gap: 12,
    paddingHorizontal: 20,
    paddingVertical: 14,
    borderBottomWidth: 1,
    borderBottomColor: '#d3d3d3',
  },
  taskPressed: { backgroundColor: '#efefef' },
  taskIndex: { width: 22, color: '#767676', fontSize: 11, fontWeight: '700', letterSpacing: 0.6 },
  check: {
    width: 28,
    height: 28,
    borderRadius: 2,
    borderWidth: 1.5,
    borderColor: '#767676',
    alignItems: 'center',
    justifyContent: 'center',
  },
  checked: { backgroundColor: '#2b5945', borderColor: '#2b5945' },
  checkText: { color: '#ffffff', fontWeight: '900' },
  grow: { flex: 1 },
  taskTitle: { color: '#1e2124', fontSize: 16, fontWeight: '700', marginBottom: 4 },
  strike: { textDecorationLine: 'line-through', color: '#767676' },
  incidentBlock: {
    backgroundColor: '#ffffff',
    paddingHorizontal: 20,
    paddingTop: 20,
    paddingBottom: 24,
    borderBottomWidth: 1,
    borderBottomColor: '#d3d3d3',
  },
  dailyBlock: {
    backgroundColor: '#ffffff',
    paddingHorizontal: 20,
    paddingVertical: 20,
    borderBottomWidth: 1,
    borderBottomColor: '#d3d3d3',
  },
  dailyHeader: {
    flexDirection: 'row',
    alignItems: 'flex-start',
    gap: 12,
  },
  sourceBadge: {
    maxWidth: 132,
    color: '#214f3d',
    backgroundColor: '#e2eee8',
    borderRadius: 2,
    paddingHorizontal: 9,
    paddingVertical: 7,
    fontSize: 11,
    fontWeight: '900',
    textAlign: 'center',
  },
  sourceBadgeWarning: { color: '#6b2c23', backgroundColor: '#f5e7e2' },
  dailyMetricRow: {
    flexDirection: 'row',
    gap: 1,
    backgroundColor: '#d3d3d3',
    marginTop: 18,
    borderWidth: 1,
    borderColor: '#d3d3d3',
  },
  dailyMetric: {
    flex: 1,
    backgroundColor: '#f7f7f7',
    paddingHorizontal: 10,
    paddingVertical: 14,
    alignItems: 'center',
  },
  dailyMetricValue: { color: '#1e2124', fontSize: 24, fontWeight: '800' },
  dailyMetricLabel: { color: '#636363', fontSize: 11, fontWeight: '700', marginTop: 4 },
  dailyDisclosure: { color: '#636363', fontSize: 12, lineHeight: 18, marginTop: 14 },
  sourcePanel: {
    backgroundColor: '#eef3f0',
    borderLeftWidth: 4,
    borderLeftColor: '#2b5945',
    marginTop: 18,
    paddingHorizontal: 14,
    paddingVertical: 14,
  },
  evidencePanel: {
    backgroundColor: '#f7f7f7',
    borderWidth: 1,
    borderColor: '#d3d3d3',
    marginTop: 12,
    paddingHorizontal: 14,
    paddingVertical: 14,
  },
  panelEyebrow: {
    color: '#636363',
    fontSize: 10,
    fontWeight: '900',
    letterSpacing: 0.8,
    marginBottom: 5,
  },
  panelTitle: { color: '#1e2124', fontSize: 15, fontWeight: '900', marginBottom: 5 },
  panelTimestamp: { color: '#636363', fontSize: 11, lineHeight: 17, marginTop: 7 },
  evidenceLine: { color: '#2b5945', fontSize: 12, lineHeight: 18, fontWeight: '800', marginBottom: 5 },
  proposalNotice: {
    color: '#6b2c23',
    backgroundColor: '#f5e7e2',
    fontSize: 12,
    lineHeight: 18,
    marginTop: 12,
    paddingHorizontal: 12,
    paddingVertical: 10,
  },
  incidentType: {
    borderWidth: 1,
    borderColor: '#767676',
    borderRadius: 2,
    marginTop: 18,
    paddingHorizontal: 14,
    paddingVertical: 13,
  },
  incidentTypeLabel: {
    color: '#636363',
    fontSize: 11,
    fontWeight: '800',
    letterSpacing: 0.8,
    marginBottom: 5,
  },
  incidentTypeValue: { color: '#1e2124', fontSize: 15, fontWeight: '800' },
  incidentToggleRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 16,
    paddingVertical: 16,
    borderBottomWidth: 1,
    borderBottomColor: '#e4e4e4',
  },
  incidentToggleTitle: { color: '#1e2124', fontSize: 15, fontWeight: '800', marginBottom: 4 },
  triState: {
    minWidth: 92,
    borderWidth: 1,
    borderColor: '#767676',
    borderRadius: 2,
    paddingHorizontal: 10,
    paddingVertical: 9,
    alignItems: 'center',
  },
  triStateText: { color: '#1e2124', fontSize: 12, fontWeight: '800' },
  humanFirst: {
    backgroundColor: '#f5e7e2',
    borderLeftWidth: 4,
    borderLeftColor: '#8a3f31',
    marginTop: 16,
    paddingHorizontal: 14,
    paddingVertical: 13,
  },
  humanFirstTitle: { color: '#6b2c23', fontSize: 15, fontWeight: '900', marginBottom: 6 },
  humanFirstBody: { color: '#6b2c23', fontSize: 13, lineHeight: 20 },
  incidentSubmit: {
    minHeight: 50,
    backgroundColor: '#202426',
    borderRadius: 2,
    alignItems: 'center',
    justifyContent: 'center',
    marginTop: 18,
    paddingHorizontal: 16,
  },
  incidentSubmitText: { color: '#ffffff', fontSize: 15, fontWeight: '900' },
  incidentStatus: { color: '#2b5945', fontSize: 13, fontWeight: '800', marginTop: 14 },
  incidentFootnote: { color: '#636363', fontSize: 12, lineHeight: 18, marginTop: 12 },
  rightsBlock: { backgroundColor: '#ffffff', paddingHorizontal: 20, paddingVertical: 20, gap: 12 },
  rightsCard: {
    backgroundColor: '#eef3f0',
    borderLeftWidth: 4,
    borderLeftColor: '#2b5945',
    paddingHorizontal: 14,
    paddingVertical: 14,
  },
  rightsText: { color: '#4d4d4d', fontSize: 13, lineHeight: 20, marginTop: 4 },
  preparingCard: {
    borderWidth: 1,
    borderColor: '#d3d3d3',
    backgroundColor: '#f7f7f7',
    paddingHorizontal: 14,
    paddingVertical: 14,
  },
  preparingTitle: { color: '#1e2124', fontSize: 15, fontWeight: '900', marginBottom: 4 },
  preparingStatus: { color: '#636363', fontSize: 11, fontWeight: '800', marginTop: 9 },
  syncMeaning: {
    borderWidth: 1,
    borderColor: '#d3d3d3',
    paddingHorizontal: 14,
    paddingVertical: 14,
  },
  conflictAlert: {
    color: '#6b2c23',
    backgroundColor: '#f5e7e2',
    fontSize: 12,
    lineHeight: 18,
    fontWeight: '800',
    marginTop: 10,
    paddingHorizontal: 10,
    paddingVertical: 9,
  },
  actionDock: {
    minHeight: 72,
    paddingHorizontal: 12,
    paddingTop: 10,
    paddingBottom: 10,
    flexDirection: 'row',
    gap: 8,
    backgroundColor: '#202426',
    borderTopWidth: 1,
    borderTopColor: '#45484a',
  },
  dockSecondary: {
    minHeight: 50,
    minWidth: 112,
    borderRadius: 2,
    borderWidth: 1,
    borderColor: '#767676',
    alignItems: 'center',
    justifyContent: 'center',
    paddingHorizontal: 14,
  },
  dockSecondaryText: { color: '#ffffff', fontSize: 14, fontWeight: '800' },
  dockPrimary: {
    minHeight: 50,
    flex: 1,
    borderRadius: 2,
    backgroundColor: '#2b5945',
    alignItems: 'center',
    justifyContent: 'center',
    paddingHorizontal: 18,
  },
  dockPrimaryText: { color: '#ffffff', fontSize: 16, fontWeight: '900' },
});
