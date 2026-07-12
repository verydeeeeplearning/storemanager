import type { Session } from '@supabase/supabase-js';
import * as QueryParams from 'expo-auth-session/build/QueryParams';
import * as Linking from 'expo-linking';
import { useCallback, useEffect, useMemo, useState } from 'react';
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

const API_BASE = (process.env.EXPO_PUBLIC_STOREOS_API_URL ?? '').replace(/\/$/, '');
const CONSENT_PURPOSE = 'attendance_clock';
const CONSENT_CHANNEL = 'app';
const CONSENT_VERSION = 'staff-clock-v1';
const UUID_PATTERN = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;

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
    throw new Error(
      detail === 'invalid_or_incomplete_input'
        ? '조기 퇴근이면 사유를 입력해 주세요.'
        : detail,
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

async function createSessionFromUrl(url: string) {
  if (!supabase) return;
  const { params, errorCode } = QueryParams.getQueryParams(url);
  if (errorCode) throw new Error(errorCode);
  const accessToken = String(params.access_token ?? '');
  const refreshToken = String(params.refresh_token ?? '');
  if (!accessToken || !refreshToken) return;
  const { error } = await supabase.auth.setSession({
    access_token: accessToken,
    refresh_token: refreshToken,
  });
  if (error) throw error;
}

export default function HomeScreen() {
  const [session, setSession] = useState<Session | null>(null);
  const [loading, setLoading] = useState(true);
  const [email, setEmail] = useState('');
  const [tasks, setTasks] = useState<StaffTask[]>([]);
  const [clock, setClock] = useState<ClockSession | null>(null);
  const [latestConsent, setLatestConsent] = useState<ConsentRecord | null>(null);
  const [dataLoading, setDataLoading] = useState(false);
  const [actionBusy, setActionBusy] = useState(false);
  const [dataError, setDataError] = useState('');
  const [earlyLeaveReason, setEarlyLeaveReason] = useState('');
  const scopeResult = useMemo(
    () => (session ? verifiedStaffScope(session) : null),
    [session],
  );
  const scope = scopeResult?.ok ? scopeResult : null;
  const consented = latestConsent?.status === 'granted';

  useEffect(() => {
    if (!supabase) {
      setLoading(false);
      return;
    }
    let mounted = true;
    void supabase.auth.getSession().then(({ data }) => {
      if (mounted) {
        setSession(data.session);
        setLoading(false);
      }
    });
    const auth = supabase.auth.onAuthStateChange((_event, next) => setSession(next));
    const link = Linking.addEventListener('url', ({ url }) => {
      void createSessionFromUrl(url).catch(() => {
        Alert.alert('로그인 실패', '링크가 만료되었거나 올바르지 않습니다.');
      });
    });
    void Linking.getInitialURL().then((url) => {
      if (url) void createSessionFromUrl(url);
    });
    return () => {
      mounted = false;
      auth.data.subscription.unsubscribe();
      link.remove();
    };
  }, []);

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
    } catch (error) {
      if (signal?.aborted) return;
      setDataError(
        error instanceof Error ? error.message : '운영 데이터를 불러오지 못했습니다.',
      );
    } finally {
      if (!signal?.aborted) setDataLoading(false);
    }
  }, [scope, session]);

  useEffect(() => {
    if (!session || !scope || !API_BASE) {
      setTasks([]);
      setClock(null);
      setLatestConsent(null);
      setDataLoading(false);
      return;
    }
    const controller = new AbortController();
    void loadOperations(true, controller.signal);
    return () => controller.abort();
  }, [loadOperations, scope, session]);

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
    try {
      const status = task.status === 'done' ? 'todo' : 'done';
      const payload = await apiRequest<{ item: StaffTask }>(
        session,
        `/v1/staff-tasks/${encodeURIComponent(task.id)}`,
        { method: 'PATCH', body: JSON.stringify({ status }) },
      );
      setTasks((current) => current.map(
        (item) => (item.id === task.id ? payload.item : item),
      ));
    } catch (error) {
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
    try {
      const isClockOut = clock.state === 'clocked_in';
      const payload = await apiRequest<{ session: ClockSession }>(
        session,
        isClockOut ? '/v1/attendance/clock-out' : '/v1/attendance/clock-in',
        {
          method: 'POST',
          body: JSON.stringify({
            storeId: scope.storeId,
            ...(isClockOut && earlyLeaveReason.trim()
              ? { earlyLeaveReason: earlyLeaveReason.trim() }
              : {}),
          }),
        },
      );
      setClock(payload.session);
      if (payload.session.state === 'clocked_out') setEarlyLeaveReason('');
    } catch (error) {
      const message = error instanceof Error ? error.message : '출퇴근을 기록하지 못했습니다.';
      setDataError(message);
      Alert.alert('출퇴근 처리 실패', message);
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

  return (
    <SafeAreaView style={styles.safe}>
      <View style={styles.topBar}>
        <Text style={styles.wordmark}>STORE OS</Text>
        <View style={styles.syncStatus}>
          <View style={styles.syncDot} />
          <Text style={styles.topMeta}>{actionBusy ? '처리 중' : '동기화됨'}</Text>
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
          <Text style={styles.sectionTitle}>체크리스트</Text>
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
      </ScrollView>
      <View style={styles.actionDock}>
        <Pressable
          accessibilityRole="button"
          accessibilityLabel="운영 데이터 새로고침"
          accessibilityState={{ disabled: actionBusy }}
          style={({ pressed }) => [styles.dockSecondary, pressed && styles.pressed]}
          disabled={actionBusy}
          onPress={() => { void loadOperations(false); }}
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
