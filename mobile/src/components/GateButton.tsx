import { useEffect, useRef } from 'react';
import { ActivityIndicator, Animated, Pressable, StyleSheet, Text, View } from 'react-native';

import { colors } from '@/theme';

export type GateButtonState = 'idle' | 'busy' | 'success' | 'denied' | 'disabled';

const SIZE = 208;

const labels: Record<GateButtonState, string> = {
  idle: 'Відкрити',
  busy: 'Відкриваю',
  success: 'Відкрито',
  denied: 'Відмова',
  disabled: 'Недоступно',
};

const tones: Record<GateButtonState, { background: string; text: string }> = {
  idle: { background: colors.accent, text: colors.onAccent },
  busy: { background: colors.accent, text: colors.onAccent },
  success: { background: colors.success, text: colors.background },
  denied: { background: colors.danger, text: colors.background },
  disabled: { background: colors.surfaceRaised, text: colors.textMuted },
};

export function GateButton({ state, onPress }: { state: GateButtonState; onPress: () => void }) {
  const press = useRef(new Animated.Value(1)).current;
  const shake = useRef(new Animated.Value(0)).current;

  useEffect(() => {
    if (state !== 'denied') {
      return;
    }
    Animated.sequence(
      [8, -8, 5, -5, 0].map((toValue) => Animated.timing(shake, { toValue, duration: 55, useNativeDriver: true })),
    ).start();
  }, [state, shake]);

  const pressTo = (toValue: number) =>
    Animated.spring(press, { toValue, useNativeDriver: true, speed: 40, bounciness: 4 }).start();

  const tone = tones[state];
  const interactive = state === 'idle' || state === 'denied';

  return (
    <View style={styles.wrap}>
      <Animated.View style={{ transform: [{ scale: press }, { translateX: shake }] }}>
        <Pressable
          accessibilityRole="button"
          accessibilityLabel="Відкрити ворота"
          accessibilityState={{ disabled: !interactive, busy: state === 'busy' }}
          accessibilityValue={{ text: labels[state] }}
          disabled={!interactive}
          onPressIn={() => pressTo(0.97)}
          onPressOut={() => pressTo(1)}
          onPress={onPress}
          style={[styles.button, { backgroundColor: tone.background }, state === 'disabled' && styles.disabled]}
        >
          {state === 'busy' ? (
            <ActivityIndicator size="large" color={tone.text} />
          ) : (
            <Text style={[styles.label, { color: tone.text }]}>{labels[state]}</Text>
          )}
        </Pressable>
      </Animated.View>
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: {
    width: SIZE + 32,
    height: SIZE + 32,
    alignItems: 'center',
    justifyContent: 'center',
  },
  button: {
    width: SIZE,
    height: SIZE,
    borderRadius: SIZE / 2,
    alignItems: 'center',
    justifyContent: 'center',
  },
  disabled: {
    borderWidth: 1,
    borderColor: colors.border,
  },
  label: {
    fontSize: 24,
    fontWeight: '700',
  },
});
