import * as Crypto from 'expo-crypto';
import { router, useFocusEffect } from 'expo-router';
import { useCallback, useEffect, useRef, useState } from 'react';
import {
  AccessibilityInfo,
  ActivityIndicator,
  AppState,
  Pressable,
  StyleSheet,
  Text,
  View,
} from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { ApiError } from '@/api/client';
import { api } from '@/api/endpoints';
import type { Gate, GateOpenInput, GateRequest, Presence, Profile } from '@/api/types';
import { useAuth } from '@/auth/AuthContext';
import { BARRIER_HEIGHT, BARRIER_RAISE_MS, Barrier } from '@/components/Barrier';
import { BrandMark } from '@/components/BrandMark';
import { GateButton, type GateButtonState } from '@/components/GateButton';
import { IconButton, Screen } from '@/components/Screen';
import { Button, ErrorBanner } from '@/components/ui';
import { failure, success, tap } from '@/haptics';
import { currentLocation } from '@/location';
import {
  denialMessages,
  directionLabels,
  errorMessage,
  gateNoAnswerMessage,
  locatingMessage,
  noApartmentMessage,
  noParkingSpotMessage,
  presenceLabel,
  requestStatusLabels,
  spotsLabel,
} from '@/messages';
import { colors, radius, space, type } from '@/theme';

const RESULT_VISIBLE_MS = 5000;
const BARRIER_HOLD_MS = 5000;
const MIN_BUSY_MS = 700;
const PRESENCE_LIMIT = 3;

type Feedback = { text: string; tone: 'success' | 'danger' | 'muted' };

const directionOrder = { entry: 0, exit: 1, both: 2 } as const;

function visibleGates(gates: Gate[]): Gate[] {
  const active = gates.filter((gate) => gate.status === 'active');
  return [...(active.length > 0 ? active : gates)].sort(
    (left, right) => directionOrder[left.direction] - directionOrder[right.direction] || left.name.localeCompare(right.name),
  );
}

function gateLabels(gates: Gate[]): Map<string, string> {
  const short = gates.map((gate) => (gate.direction === 'both' ? gate.name : directionLabels[gate.direction]));
  const unique = new Set(short).size === short.length;
  return new Map(gates.map((gate, index) => [gate.id, unique ? (short[index] ?? gate.name) : gate.name]));
}

function accessHint(profile: Profile | null): string | null {
  if (!profile) {
    return null;
  }
  if (profile.apartment_number === null) {
    return noApartmentMessage;
  }
  if (profile.parking_spots.length === 0) {
    return noParkingSpotMessage;
  }
  if (!profile.parking_spots.some((spot) => spot.vehicle_id)) {
    return 'Додайте авто, щоб відкривати ворота';
  }
  return null;
}

function sortedPresence(items: Presence[]): Presence[] {
  return [...items].sort(
    (left, right) =>
      Number(left.subject === 'guest') - Number(right.subject === 'guest') || left.entered_at.localeCompare(right.entered_at),
  );
}

const delay = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

async function sendOpen(gateId: string, input: GateOpenInput): Promise<GateRequest> {
  const key = Crypto.randomUUID();
  try {
    return await api.openGate(gateId, key, input);
  } catch (caught) {
    if (caught instanceof ApiError && caught.code === 'network_error') {
      return api.openGate(gateId, key, input);
    }
    throw caught;
  }
}

export default function HomeScreen() {
  const { profile, reloadProfile } = useAuth();
  const insets = useSafeAreaInsets();
  const [gates, setGates] = useState<Gate[] | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [presence, setPresence] = useState<Presence[]>([]);
  const [buttonState, setButtonState] = useState<GateButtonState>('idle');
  const [feedback, setFeedback] = useState<Feedback | null>(null);
  const [barrierRaised, setBarrierRaised] = useState(false);
  const [barrierActive, setBarrierActive] = useState(false);
  const resetTimer = useRef<ReturnType<typeof setTimeout> | null>(null);

  const loadGates = useCallback(async () => {
    try {
      const shown = visibleGates(await api.gates());
      setGates(shown);
      setLoadError(null);
      setSelectedId((current) =>
        current && shown.some((gate) => gate.id === current) ? current : (shown[0]?.id ?? null),
      );
    } catch (caught) {
      setLoadError(errorMessage(caught));
    }
  }, []);

  const loadPresence = useCallback(async () => {
    try {
      setPresence(sortedPresence(await api.presence()));
    } catch {
      return;
    }
  }, []);

  const refresh = useCallback(() => {
    void loadGates();
    void loadPresence();
    void reloadProfile();
  }, [loadGates, loadPresence, reloadProfile]);

  useFocusEffect(refresh);

  useEffect(() => {
    const subscription = AppState.addEventListener('change', (next) => {
      if (next === 'active') {
        refresh();
      }
    });
    return () => {
      subscription.remove();
      if (resetTimer.current) clearTimeout(resetTimer.current);
    };
  }, [refresh]);

  const onBarrierLowered = useCallback(() => {
    setBarrierActive(false);
    setButtonState((current) => (current === 'success' ? 'idle' : current));
    setFeedback((current) => (current?.tone === 'success' ? null : current));
    void loadPresence();
  }, [loadPresence]);

  const labels = gates ? gateLabels(gates) : new Map<string, string>();
  const selected = gates?.find((gate) => gate.id === selectedId) ?? null;
  const available = selected?.status === 'active';
  const shownState: GateButtonState = buttonState === 'idle' && !available ? 'disabled' : buttonState;
  const spots = profile?.parking_spots ?? [];
  const idleHint = !gates
    ? null
    : gates.length === 0
      ? 'Немає доступних воріт'
      : !available
        ? 'Ворота на обслуговуванні'
        : accessHint(profile);

  const showResult = (state: GateButtonState, next: Feedback) => {
    setButtonState(state);
    setFeedback(next);
    AccessibilityInfo.announceForAccessibility(next.text);
    if (resetTimer.current) clearTimeout(resetTimer.current);
    resetTimer.current = setTimeout(() => {
      setButtonState('idle');
      setFeedback(null);
    }, RESULT_VISIBLE_MS);
  };

  const showOpened = (text: string) => {
    setButtonState('success');
    setFeedback({ text, tone: 'success' });
    AccessibilityInfo.announceForAccessibility(text);
    setBarrierActive(true);
    setBarrierRaised(true);
    if (resetTimer.current) clearTimeout(resetTimer.current);
    resetTimer.current = setTimeout(() => setBarrierRaised(false), BARRIER_RAISE_MS + BARRIER_HOLD_MS);
  };

  const open = async () => {
    if (!selected || !available || buttonState === 'busy' || buttonState === 'success') {
      return;
    }
    if (resetTimer.current) clearTimeout(resetTimer.current);
    const gate = selected;
    tap();
    setButtonState('busy');
    setFeedback(gate.requires_location ? { text: locatingMessage, tone: 'muted' } : null);
    const minimumBusy = delay(MIN_BUSY_MS);
    try {
      const location = gate.requires_location ? await currentLocation() : null;
      if (gate.requires_location) {
        setFeedback(null);
      }
      const input: GateOpenInput = { ...location };
      const [result] = await Promise.all([sendOpen(gate.id, input), minimumBusy]);
      void loadPresence();
      if (result.status === 'opened') {
        showOpened(`${labels.get(gate.id) ?? 'Ворота'}: відкрито`);
      } else if (result.denial_reason === 'rate_limited') {
        success();
        showResult('success', { text: denialMessages.rate_limited, tone: 'success' });
      } else {
        failure();
        if (result.denial_reason === 'gate_unavailable') {
          void loadGates();
        }
        if (result.denial_reason === 'no_parking_spot') {
          void reloadProfile();
        }
        const reason = result.denial_reason ? denialMessages[result.denial_reason] : null;
        showResult('denied', {
          text: reason ?? (result.status === 'failed' ? gateNoAnswerMessage : requestStatusLabels[result.status]),
          tone: 'danger',
        });
      }
    } catch (caught) {
      failure();
      if (caught instanceof ApiError && caught.code === 'network_error') {
        showResult('idle', { text: errorMessage(caught), tone: 'muted' });
        return;
      }
      if (caught instanceof ApiError && caught.code === 'gate_not_found') {
        void loadGates();
      }
      showResult('denied', { text: errorMessage(caught), tone: 'danger' });
    }
  };

  const select = (gateId: string) => {
    if (buttonState === 'busy' || gateId === selectedId) {
      return;
    }
    if (resetTimer.current) clearTimeout(resetTimer.current);
    setBarrierRaised(false);
    setButtonState('idle');
    setFeedback(null);
    setSelectedId(gateId);
  };

  const status = feedback ?? (idleHint ? { text: idleHint, tone: 'muted' as const } : null);
  const shownPresence = presence.slice(0, PRESENCE_LIMIT);

  return (
    <Screen>
      <View style={styles.topBar}>
        <View style={styles.brand}>
          <BrandMark size={26} />
          <Text style={styles.brandText}>Брама</Text>
        </View>
        <IconButton icon="person-circle-outline" label="Профіль" onPress={() => router.push('/profile')} />
      </View>

      {gates === null && !loadError ? (
        <View style={styles.center}>
          <ActivityIndicator color={colors.accent} />
        </View>
      ) : gates === null ? (
        <View style={styles.errorBox}>
          <ErrorBanner message={loadError ?? ''} />
          <Button label="Спробувати ще" variant="secondary" onPress={() => void loadGates()} />
        </View>
      ) : (
        <>
          {gates.length > 1 && (
            <View style={styles.switcher} accessibilityRole="tablist">
              {gates.map((gate) => {
                const active = gate.id === selectedId;
                return (
                  <Pressable
                    key={gate.id}
                    accessibilityRole="tab"
                    accessibilityState={{ selected: active }}
                    onPress={() => select(gate.id)}
                    style={[styles.segment, active && styles.segmentActive]}
                  >
                    <Text
                      numberOfLines={1}
                      style={[
                        styles.segmentLabel,
                        active && styles.segmentLabelActive,
                        gate.status !== 'active' && !active && styles.segmentLabelOff,
                      ]}
                    >
                      {labels.get(gate.id)}
                    </Text>
                  </Pressable>
                );
              })}
            </View>
          )}
          {gates.length === 1 && selected && <Text style={styles.singleGate}>{labels.get(selected.id)}</Text>}

          {spots.length > 0 && (
            <Text style={styles.spotText} numberOfLines={2}>
              {spotsLabel(spots)}
            </Text>
          )}

          <View style={styles.center}>
            <GateButton state={shownState} onPress={open} />
            <View style={styles.stage}>
              <View pointerEvents="none" style={styles.barrierSlot}>
                <Barrier raised={barrierRaised} onLowered={onBarrierLowered} />
              </View>
              {status && !barrierActive ? (
                <Text style={[styles.statusText, { color: toneColor[status.tone] }]} accessibilityLiveRegion="polite">
                  {status.text}
                </Text>
              ) : null}
            </View>
          </View>

          {shownPresence.length > 0 && (
            <View style={[styles.presence, { paddingBottom: Math.max(insets.bottom, space.lg) }]}>
              {shownPresence.map((item) => (
                <View key={item.id} style={styles.presenceRow}>
                  <View style={styles.presenceDot} />
                  <Text style={styles.presenceText} numberOfLines={1}>
                    {presenceLabel(item)}
                  </Text>
                </View>
              ))}
            </View>
          )}
        </>
      )}
    </Screen>
  );
}

const toneColor = {
  success: colors.success,
  danger: colors.danger,
  muted: colors.textMuted,
} as const;

const styles = StyleSheet.create({
  topBar: {
    height: 56,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    paddingLeft: space.xl,
    paddingRight: space.sm,
  },
  brand: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.sm,
  },
  brandText: {
    ...type.heading,
    fontWeight: '700',
    color: colors.text,
  },
  switcher: {
    flexDirection: 'row',
    marginHorizontal: space.xl,
    marginTop: space.lg,
    padding: 3,
    borderRadius: radius.md,
    backgroundColor: colors.surface,
    borderWidth: 1,
    borderColor: colors.border,
  },
  segment: {
    flex: 1,
    height: 44,
    borderRadius: radius.sm,
    alignItems: 'center',
    justifyContent: 'center',
    paddingHorizontal: space.sm,
  },
  segmentActive: {
    backgroundColor: colors.surfaceRaised,
  },
  segmentLabel: {
    fontSize: 15,
    fontWeight: '500',
    color: colors.textMuted,
  },
  segmentLabelActive: {
    color: colors.text,
    fontWeight: '600',
  },
  segmentLabelOff: {
    color: colors.textFaint,
  },
  singleGate: {
    ...type.label,
    color: colors.textMuted,
    textAlign: 'center',
    marginTop: space.lg,
  },
  spotText: {
    ...type.caption,
    color: colors.textMuted,
    fontVariant: ['tabular-nums'],
    textAlign: 'center',
    marginTop: space.md,
    paddingHorizontal: space.xl,
  },
  center: {
    flex: 1,
    alignItems: 'center',
    justifyContent: 'center',
  },
  stage: {
    alignSelf: 'stretch',
    height: BARRIER_HEIGHT,
    marginTop: space.md,
    paddingHorizontal: space.xl,
    alignItems: 'center',
  },
  barrierSlot: {
    position: 'absolute',
    top: 0,
    right: 0,
    bottom: 0,
    left: 0,
    alignItems: 'center',
  },
  statusText: {
    ...type.heading,
    textAlign: 'center',
  },
  presence: {
    alignItems: 'center',
    gap: space.xs,
    paddingHorizontal: space.xl,
  },
  presenceRow: {
    maxWidth: '100%',
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.sm,
  },
  presenceDot: {
    width: 6,
    height: 6,
    borderRadius: 3,
    backgroundColor: colors.success,
  },
  presenceText: {
    ...type.caption,
    flexShrink: 1,
    color: colors.textMuted,
    fontVariant: ['tabular-nums'],
  },
  errorBox: {
    flex: 1,
    justifyContent: 'center',
    paddingHorizontal: space.xl,
    gap: space.lg,
  },
});
