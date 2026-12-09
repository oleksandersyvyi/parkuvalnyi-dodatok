import { useEffect, useRef, useState } from 'react';
import { AccessibilityInfo, Animated, Easing, StyleSheet, View } from 'react-native';
import Svg, { Rect } from 'react-native-svg';

import { light, success } from '@/haptics';
import { colors } from '@/theme';

export const BARRIER_RAISE_MS = 800;
const LOWER_MS = 800;
const FADE_IN_MS = 180;
const FADE_OUT_MS = 220;
const FADE_OUT_DELAY_MS = 300;
const OPEN_ANGLE = -84;

export const BARRIER_WIDTH = 136;
export const BARRIER_HEIGHT = 96;
const GROUND_Y = 90;
const POST_X = 18;
const POST_WIDTH = 18;
const POST_TOP = 60;
const PIVOT_X = POST_X + POST_WIDTH / 2;
const PIVOT_Y = 64;
const ARM_LENGTH = 88;
const ARM_TAIL = 12;
const ARM_THICKNESS = 9;
const ARM_WIDTH = ARM_TAIL + ARM_LENGTH;
const ARM_SHIFT = ARM_TAIL - ARM_WIDTH / 2;
const STRIPE = 10;
const STRIPES = Array.from({ length: 4 }, (_, index) => ARM_TAIL + 8 + index * STRIPE * 2);
const REST_X = PIVOT_X + ARM_LENGTH - 16;
const REST_TOP = PIVOT_Y + ARM_THICKNESS / 2;
const LAMP_SIZE = 8;
const LAMP_Y = 77;
const HINGE_SIZE = 10;

function useReduceMotion(): boolean {
  const [reduce, setReduce] = useState(false);
  useEffect(() => {
    let active = true;
    AccessibilityInfo.isReduceMotionEnabled()
      .then((value) => {
        if (active) setReduce(value);
      })
      .catch(() => undefined);
    const subscription = AccessibilityInfo.addEventListener('reduceMotionChanged', setReduce);
    return () => {
      active = false;
      subscription.remove();
    };
  }, []);
  return reduce;
}

export function Barrier({ raised, onLowered }: { raised: boolean; onLowered?: () => void }) {
  const reduceMotion = useReduceMotion();
  const lift = useRef(new Animated.Value(0)).current;
  const fade = useRef(new Animated.Value(0)).current;
  const wasRaised = useRef(false);
  const lowered = useRef(onLowered);

  useEffect(() => {
    lowered.current = onLowered;
  }, [onLowered]);

  useEffect(
    () => () => {
      lift.stopAnimation();
      fade.stopAnimation();
    },
    [lift, fade],
  );

  useEffect(() => {
    if (raised === wasRaised.current) {
      return;
    }
    wasRaised.current = raised;
    lift.stopAnimation();
    fade.stopAnimation();
    if (raised) {
      success();
      if (reduceMotion) {
        fade.setValue(1);
        lift.setValue(1);
        return;
      }
      Animated.parallel([
        Animated.timing(fade, { toValue: 1, duration: FADE_IN_MS, useNativeDriver: true }),
        Animated.timing(lift, {
          toValue: 1,
          duration: BARRIER_RAISE_MS,
          easing: Easing.inOut(Easing.cubic),
          useNativeDriver: true,
        }),
      ]).start();
      return;
    }
    const closed = () => {
      light();
      lowered.current?.();
    };
    if (reduceMotion) {
      lift.setValue(0);
      fade.setValue(0);
      closed();
      return;
    }
    Animated.timing(lift, {
      toValue: 0,
      duration: LOWER_MS,
      easing: Easing.inOut(Easing.cubic),
      useNativeDriver: true,
    }).start(({ finished }) => {
      if (!finished) {
        return;
      }
      closed();
      Animated.timing(fade, {
        toValue: 0,
        duration: FADE_OUT_MS,
        delay: FADE_OUT_DELAY_MS,
        useNativeDriver: true,
      }).start();
    });
  }, [raised, reduceMotion, lift, fade]);

  const rotate = lift.interpolate({ inputRange: [0, 1], outputRange: ['0deg', `${OPEN_ANGLE}deg`] });
  const green = lift.interpolate({ inputRange: [0, 0.25, 1], outputRange: [0, 1, 1] });

  return (
    <Animated.View
      pointerEvents="none"
      accessibilityElementsHidden
      importantForAccessibility="no-hide-descendants"
      style={[styles.scene, { opacity: fade }]}
    >
      <Svg width={BARRIER_WIDTH} height={BARRIER_HEIGHT} style={StyleSheet.absoluteFill}>
        <Rect x={6} y={GROUND_Y} width={BARRIER_WIDTH - 12} height={2} rx={1} fill={colors.border} />
        <Rect
          x={REST_X}
          y={REST_TOP}
          width={6}
          height={GROUND_Y - REST_TOP}
          rx={2}
          fill={colors.surfaceRaised}
          stroke={colors.border}
          strokeWidth={1}
        />
        <Rect
          x={POST_X}
          y={POST_TOP}
          width={POST_WIDTH}
          height={GROUND_Y - POST_TOP}
          rx={4}
          fill={colors.surfaceRaised}
          stroke={colors.border}
          strokeWidth={1}
        />
      </Svg>
      <Animated.View
        style={[
          styles.arm,
          { transform: [{ translateX: ARM_SHIFT }, { rotate }, { translateX: -ARM_SHIFT }] },
        ]}
      >
        <Svg width={ARM_WIDTH} height={ARM_THICKNESS}>
          <Rect x={0} y={1} width={ARM_TAIL + 4} height={ARM_THICKNESS - 2} rx={2} fill={colors.textFaint} />
          <Rect
            x={ARM_TAIL - 2}
            y={0}
            width={ARM_LENGTH + 2}
            height={ARM_THICKNESS}
            rx={ARM_THICKNESS / 2}
            fill={colors.text}
          />
          {STRIPES.map((x) => (
            <Rect key={x} x={x} y={0} width={STRIPE} height={ARM_THICKNESS} fill={colors.accent} />
          ))}
        </Svg>
      </Animated.View>
      <View style={styles.hinge} />
      <View style={[styles.lamp, styles.lampOff]} />
      <Animated.View style={[styles.glow, { opacity: green }]} />
      <Animated.View style={[styles.lamp, styles.lampOn, { opacity: green }]} />
    </Animated.View>
  );
}

const styles = StyleSheet.create({
  scene: {
    width: BARRIER_WIDTH,
    height: BARRIER_HEIGHT,
  },
  arm: {
    position: 'absolute',
    left: PIVOT_X - ARM_TAIL,
    top: PIVOT_Y - ARM_THICKNESS / 2,
    width: ARM_WIDTH,
    height: ARM_THICKNESS,
  },
  hinge: {
    position: 'absolute',
    left: PIVOT_X - HINGE_SIZE / 2,
    top: PIVOT_Y - HINGE_SIZE / 2,
    width: HINGE_SIZE,
    height: HINGE_SIZE,
    borderRadius: HINGE_SIZE / 2,
    backgroundColor: colors.surfaceRaised,
    borderWidth: 2,
    borderColor: colors.textMuted,
  },
  lamp: {
    position: 'absolute',
    left: PIVOT_X - LAMP_SIZE / 2,
    top: LAMP_Y - LAMP_SIZE / 2,
    width: LAMP_SIZE,
    height: LAMP_SIZE,
    borderRadius: LAMP_SIZE / 2,
  },
  lampOff: {
    backgroundColor: colors.danger,
  },
  lampOn: {
    backgroundColor: colors.success,
  },
  glow: {
    position: 'absolute',
    left: PIVOT_X - LAMP_SIZE,
    top: LAMP_Y - LAMP_SIZE,
    width: LAMP_SIZE * 2,
    height: LAMP_SIZE * 2,
    borderRadius: LAMP_SIZE,
    backgroundColor: colors.successSoft,
  },
});
