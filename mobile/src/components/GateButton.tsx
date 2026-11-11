import Ionicons from '@expo/vector-icons/Ionicons';
import { useEffect, useRef } from 'react';
import { Animated, Easing, Pressable, StyleSheet, Text, View } from 'react-native';
import Svg, { Circle, Defs, RadialGradient, Stop } from 'react-native-svg';

import { colors } from '@/theme';

export type GateButtonState = 'idle' | 'busy' | 'success' | 'denied' | 'disabled';

const SIZE = 232;
const RING = SIZE + 56;

const content: Record<GateButtonState, { icon: keyof typeof Ionicons.glyphMap; label: string }> = {
  idle: { icon: 'lock-open', label: 'ВІДКРИТИ' },
  busy: { icon: 'ellipsis-horizontal', label: 'ВІДКРИВАЮ' },
  success: { icon: 'checkmark', label: 'ВІДКРИТО' },
  denied: { icon: 'close', label: 'ВІДМОВА' },
  disabled: { icon: 'construct', label: 'НЕДОСТУПНО' },
};

export function GateButton({ state, onPress }: { state: GateButtonState; onPress: () => void }) {
  const pulse = useRef(new Animated.Value(0)).current;
  const press = useRef(new Animated.Value(1)).current;
  const spin = useRef(new Animated.Value(0)).current;
  const shake = useRef(new Animated.Value(0)).current;

  useEffect(() => {
    const loop = Animated.loop(
      Animated.sequence([
        Animated.timing(pulse, { toValue: 1, duration: 1800, easing: Easing.out(Easing.quad), useNativeDriver: true }),
        Animated.timing(pulse, { toValue: 0, duration: 0, useNativeDriver: true }),
      ]),
    );
    if (state === 'idle') {
      loop.start();
    } else {
      pulse.setValue(0);
    }
    return () => loop.stop();
  }, [state, pulse]);

  useEffect(() => {
    const loop = Animated.loop(
      Animated.timing(spin, { toValue: 1, duration: 900, easing: Easing.linear, useNativeDriver: true }),
    );
    if (state === 'busy') {
      loop.start();
    } else {
      spin.setValue(0);
    }
    return () => loop.stop();
  }, [state, spin]);

  useEffect(() => {
    if (state !== 'denied') {
      return;
    }
    Animated.sequence(
      [10, -10, 7, -7, 3, 0].map((toValue) =>
        Animated.timing(shake, { toValue, duration: 55, useNativeDriver: true }),
      ),
    ).start();
  }, [state, shake]);

  const pressTo = (toValue: number) =>
    Animated.spring(press, { toValue, useNativeDriver: true, speed: 40, bounciness: 6 }).start();

  const tone = toneFor(state);
  const { icon, label } = content[state];
  const interactive = state === 'idle' || state === 'denied';

  return (
    <View style={styles.wrap}>
      <Animated.View
        pointerEvents="none"
        style={[
          styles.pulse,
          {
            borderColor: tone.glow,
            opacity: pulse.interpolate({ inputRange: [0, 1], outputRange: [0.55, 0] }),
            transform: [{ scale: pulse.interpolate({ inputRange: [0, 1], outputRange: [0.86, 1.08] }) }],
          },
        ]}
      />
      <View pointerEvents="none" style={[styles.ring, { borderColor: tone.ring }]} />
      {state === 'busy' && (
        <Animated.View
          pointerEvents="none"
          style={[
            styles.spinner,
            { transform: [{ rotate: spin.interpolate({ inputRange: [0, 1], outputRange: ['0deg', '360deg'] }) }] },
          ]}
        >
          <Svg width={RING} height={RING}>
            <Circle
              cx={RING / 2}
              cy={RING / 2}
              r={RING / 2 - 3}
              stroke={colors.accent}
              strokeWidth={3}
              strokeLinecap="round"
              strokeDasharray={`${RING * 0.6} ${RING * 3}`}
              fill="none"
            />
          </Svg>
        </Animated.View>
      )}
      <Animated.View style={{ transform: [{ scale: press }, { translateX: shake }] }}>
        <Pressable
          accessibilityRole="button"
          accessibilityLabel="Відкрити ворота"
          accessibilityState={{ disabled: !interactive, busy: state === 'busy' }}
          disabled={!interactive}
          onPressIn={() => pressTo(0.94)}
          onPressOut={() => pressTo(1)}
          onPress={onPress}
          style={styles.button}
        >
          <Svg width={SIZE} height={SIZE} style={StyleSheet.absoluteFill}>
            <Defs>
              <RadialGradient id="face" cx="50%" cy="38%" r="70%">
                <Stop offset="0" stopColor={tone.from} />
                <Stop offset="1" stopColor={tone.to} />
              </RadialGradient>
            </Defs>
            <Circle cx={SIZE / 2} cy={SIZE / 2} r={SIZE / 2} fill="url(#face)" />
            <Circle
              cx={SIZE / 2}
              cy={SIZE / 2}
              r={SIZE / 2 - 1}
              stroke="rgba(255,255,255,0.18)"
              strokeWidth={1.5}
              fill="none"
            />
          </Svg>
          <Ionicons name={icon} size={46} color={tone.text} />
          <Text style={[styles.label, { color: tone.text }]}>{label}</Text>
        </Pressable>
      </Animated.View>
    </View>
  );
}

function toneFor(state: GateButtonState) {
  switch (state) {
    case 'success':
      return { from: '#5EEDB5', to: '#16A974', text: '#04251A', ring: colors.successSoft, glow: colors.success };
    case 'denied':
      return { from: '#FF8A7F', to: '#D9362B', text: '#2A0603', ring: colors.dangerSoft, glow: colors.danger };
    case 'disabled':
      return { from: '#3A3A40', to: '#232327', text: colors.textMuted, ring: colors.border, glow: colors.border };
    default:
      return { from: '#FFC35A', to: colors.accentDeep, text: colors.onAccent, ring: colors.accentSoft, glow: colors.accent };
  }
}

const styles = StyleSheet.create({
  wrap: {
    width: RING + 40,
    height: RING + 40,
    alignItems: 'center',
    justifyContent: 'center',
  },
  pulse: {
    position: 'absolute',
    width: RING + 24,
    height: RING + 24,
    borderRadius: (RING + 24) / 2,
    borderWidth: 2,
  },
  ring: {
    position: 'absolute',
    width: RING,
    height: RING,
    borderRadius: RING / 2,
    borderWidth: 1.5,
  },
  spinner: {
    position: 'absolute',
    width: RING,
    height: RING,
  },
  button: {
    width: SIZE,
    height: SIZE,
    borderRadius: SIZE / 2,
    alignItems: 'center',
    justifyContent: 'center',
    gap: 10,
    overflow: 'hidden',
  },
  label: {
    fontSize: 17,
    fontWeight: '800',
    letterSpacing: 2.4,
  },
});
