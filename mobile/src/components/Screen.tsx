import Ionicons from '@expo/vector-icons/Ionicons';
import { router } from 'expo-router';
import type { ReactNode } from 'react';
import { Pressable, StyleSheet, Text, View, type ViewStyle } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { colors, space, type } from '@/theme';

type ScreenProps = {
  children: ReactNode;
  title?: string;
  back?: boolean;
  right?: ReactNode;
  style?: ViewStyle;
};

export function Screen({ children, title, back = false, right, style }: ScreenProps) {
  return (
    <SafeAreaView style={styles.safe} edges={['top', 'left', 'right']}>
      {(title || back || right) && (
        <View style={styles.header}>
          <View style={styles.side}>
            {back && (
              <Pressable
                accessibilityRole="button"
                accessibilityLabel="Назад"
                hitSlop={12}
                onPress={() => router.back()}
                style={({ pressed }) => [styles.iconButton, pressed && styles.pressed]}
              >
                <Ionicons name="chevron-back" size={24} color={colors.text} />
              </Pressable>
            )}
          </View>
          {title ? (
            <Text style={styles.title} numberOfLines={1}>
              {title}
            </Text>
          ) : (
            <View style={styles.flex} />
          )}
          <View style={[styles.side, styles.sideRight]}>{right}</View>
        </View>
      )}
      <View style={[styles.content, style]}>{children}</View>
    </SafeAreaView>
  );
}

export function IconButton({
  icon,
  label,
  onPress,
}: {
  icon: keyof typeof Ionicons.glyphMap;
  label: string;
  onPress: () => void;
}) {
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={label}
      hitSlop={12}
      onPress={onPress}
      style={({ pressed }) => [styles.iconButton, pressed && styles.pressed]}
    >
      <Ionicons name={icon} size={26} color={colors.text} />
    </Pressable>
  );
}

const styles = StyleSheet.create({
  safe: {
    flex: 1,
    width: '100%',
    maxWidth: 560,
    alignSelf: 'center',
    backgroundColor: colors.background,
  },
  header: {
    height: 52,
    flexDirection: 'row',
    alignItems: 'center',
    paddingHorizontal: space.sm,
  },
  side: {
    width: 56,
    flexDirection: 'row',
    alignItems: 'center',
  },
  sideRight: {
    justifyContent: 'flex-end',
  },
  title: {
    ...type.heading,
    flex: 1,
    textAlign: 'center',
    color: colors.text,
  },
  flex: {
    flex: 1,
  },
  iconButton: {
    width: 44,
    height: 44,
    borderRadius: 22,
    alignItems: 'center',
    justifyContent: 'center',
  },
  pressed: {
    backgroundColor: colors.surfaceRaised,
  },
  content: {
    flex: 1,
  },
});
