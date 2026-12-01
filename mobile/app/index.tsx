import * as Crypto from 'expo-crypto';
import { router, useFocusEffect } from 'expo-router';
import { useCallback, useEffect, useRef, useState } from 'react';
import { AccessibilityInfo, ActivityIndicator, AppState, Pressable, StyleSheet, Text, View } from 'react-native';

import { ApiError } from '@/api/client';
import { api } from '@/api/endpoints';
import type { Gate, GateRequest } from '@/api/types';
import { useAuth } from '@/auth/AuthContext';
import { BrandMark } from '@/components/BrandMark';
import { GateButton, type GateButtonState } from '@/components/GateButton';
import { IconButton, Screen } from '@/components/Screen';
import { Button, ErrorBanner } from '@/components/ui';
import { failure, success, tap } from '@/haptics';
import { denialMessages, directionLabels, errorMessage, gateNoAnswerMessage, requestStatusLabels } from '@/messages';
import { colors, radius, space, type } from '@/theme';

const RESULT_VISIBLE_MS = 5000;
const MIN_BUSY_MS = 700;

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

const delay = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

async function sendOpen(gateId: string): Promise<GateRequest> {
  const key = Crypto.randomUUID();
  try {
    return await api.openGate(gateId, key);
  } catch (caught) {
    if (caught instanceof ApiError && caught.code === 'network_error') {
      return api.openGate(gateId, key);
    }
    throw caught;
  }
}

export default function HomeScreen() {
  const { profile, reloadProfile } = useAuth();
  const [gates, setGates] = useState<Gate[] | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [buttonState, setButtonState] = useState<GateButtonState>('idle');
  const [feedback, setFeedback] = useState<Feedback | null>(null);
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

  const refresh = useCallback(() => {
    void loadGates();
    void reloadProfile();
  }, [loadGates, reloadProfile]);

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

  const labels = gates ? gateLabels(gates) : new Map<string, string>();
  const selected = gates?.find((gate) => gate.id === selectedId) ?? null;
  const available = selected?.status === 'active';
  const shownState: GateButtonState = buttonState === 'idle' && !available ? 'disabled' : buttonState;
  const idleHint = !gates
    ? null
    : gates.length === 0
      ? 'Немає доступних воріт'
      : !available
        ? 'Ворота на обслуговуванні'
        : profile?.has_active_subscription === false
          ? 'Немає активного абонемента'
          : null;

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

  const open = async () => {
    if (!selected || !available || buttonState === 'busy' || buttonState === 'success') {
      return;
    }
    if (resetTimer.current) clearTimeout(resetTimer.current);
    tap();
    setButtonState('busy');
    setFeedback(null);
    try {
      const [result] = await Promise.all([sendOpen(selected.id), delay(MIN_BUSY_MS)]);
      if (result.status === 'opened') {
        success();
        showResult('success', { text: `${labels.get(selected.id) ?? 'Ворота'}: відкрито`, tone: 'success' });
      } else if (result.denial_reason === 'rate_limited') {
        success();
        showResult('success', { text: denialMessages.rate_limited, tone: 'success' });
      } else {
        failure();
        if (result.denial_reason === 'gate_unavailable') {
          void loadGates();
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
    setButtonState('idle');
    setFeedback(null);
    setSelectedId(gateId);
  };

  const status = feedback ?? (idleHint ? { text: idleHint, tone: 'muted' as const } : null);

  return (
    <Screen>
      <View style={styles.topBar}>
        <View style={styles.brand}>
          <BrandMark size={30} />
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

          <View style={styles.center}>
            <GateButton state={shownState} onPress={open} />
            <View style={styles.statusLine}>
              {status ? (
                <Text style={[styles.statusText, { color: toneColor[status.tone] }]} accessibilityLiveRegion="polite">
                  {status.text}
                </Text>
              ) : null}
            </View>
          </View>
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
    letterSpacing: 0.3,
  },
  switcher: {
    flexDirection: 'row',
    marginHorizontal: space.xl,
    marginTop: space.lg,
    padding: 4,
    borderRadius: radius.pill,
    backgroundColor: colors.surface,
    borderWidth: 1,
    borderColor: colors.border,
  },
  segment: {
    flex: 1,
    height: 44,
    borderRadius: radius.pill,
    alignItems: 'center',
    justifyContent: 'center',
    paddingHorizontal: space.sm,
  },
  segmentActive: {
    backgroundColor: colors.accent,
  },
  segmentLabel: {
    fontSize: 15,
    fontWeight: '600',
    color: colors.textMuted,
  },
  segmentLabelActive: {
    color: colors.onAccent,
    fontWeight: '700',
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
  center: {
    flex: 1,
    alignItems: 'center',
    justifyContent: 'center',
  },
  statusLine: {
    minHeight: 48,
    marginTop: space.lg,
    paddingHorizontal: space.xl,
    alignItems: 'center',
    justifyContent: 'flex-start',
  },
  statusText: {
    ...type.heading,
    textAlign: 'center',
  },
  errorBox: {
    flex: 1,
    justifyContent: 'center',
    paddingHorizontal: space.xl,
    gap: space.lg,
  },
});
