import Ionicons from '@expo/vector-icons/Ionicons';
import { useState, type ComponentRef, type ReactNode, type Ref } from 'react';
import {
  ActivityIndicator,
  Pressable,
  StyleSheet,
  Text,
  TextInput,
  View,
  type TextInputProps,
  type ViewStyle,
} from 'react-native';

import { colors, radius, space, type } from '@/theme';

type ButtonVariant = 'primary' | 'secondary' | 'danger';

export function Button({
  label,
  onPress,
  loading = false,
  disabled = false,
  variant = 'primary',
  style,
}: {
  label: string;
  onPress: () => void;
  loading?: boolean;
  disabled?: boolean;
  variant?: ButtonVariant;
  style?: ViewStyle;
}) {
  const inactive = disabled || loading;
  const palette = buttonPalette[variant];
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityState={{ disabled: inactive, busy: loading }}
      disabled={inactive}
      onPress={onPress}
      style={({ pressed }) => [
        styles.button,
        { backgroundColor: palette.background, borderColor: palette.border },
        pressed && styles.buttonPressed,
        inactive && styles.buttonInactive,
        style,
      ]}
    >
      {loading ? (
        <ActivityIndicator color={palette.text} />
      ) : (
        <Text style={[styles.buttonLabel, { color: palette.text }]}>{label}</Text>
      )}
    </Pressable>
  );
}

const buttonPalette: Record<ButtonVariant, { background: string; border: string; text: string }> = {
  primary: { background: colors.accent, border: colors.accent, text: colors.onAccent },
  secondary: { background: colors.surfaceRaised, border: colors.border, text: colors.text },
  danger: { background: 'transparent', border: colors.dangerSoft, text: colors.danger },
};

export function TextField({
  label,
  error,
  secure = false,
  ref,
  ...inputProps
}: TextInputProps & {
  label: string;
  error?: string | null;
  secure?: boolean;
  ref?: Ref<ComponentRef<typeof TextInput>>;
}) {
  const [focused, setFocused] = useState(false);
  const [hidden, setHidden] = useState(secure);
  return (
    <View style={styles.field}>
      <Text style={styles.fieldLabel}>{label}</Text>
      <View
        style={[
          styles.inputWrap,
          focused && styles.inputFocused,
          Boolean(error) && styles.inputError,
        ]}
      >
        <TextInput
          {...inputProps}
          ref={ref}
          secureTextEntry={hidden}
          placeholderTextColor={colors.textFaint}
          selectionColor={colors.accent}
          style={styles.input}
          onFocus={(event) => {
            setFocused(true);
            inputProps.onFocus?.(event);
          }}
          onBlur={(event) => {
            setFocused(false);
            inputProps.onBlur?.(event);
          }}
        />
        {secure && (
          <Pressable
            accessibilityRole="button"
            accessibilityLabel={hidden ? 'Показати пароль' : 'Сховати пароль'}
            hitSlop={10}
            onPress={() => setHidden((value) => !value)}
          >
            <Ionicons name={hidden ? 'eye-outline' : 'eye-off-outline'} size={20} color={colors.textMuted} />
          </Pressable>
        )}
      </View>
      {error ? <Text style={styles.fieldError}>{error}</Text> : null}
    </View>
  );
}

export function Card({ children, style }: { children: ReactNode; style?: ViewStyle }) {
  return <View style={[styles.card, style]}>{children}</View>;
}

export function SectionTitle({ children }: { children: string }) {
  return <Text style={styles.sectionTitle}>{children}</Text>;
}

export function ListRow({
  icon,
  title,
  subtitle,
  onPress,
  right,
  tone = 'default',
  last = false,
}: {
  icon?: keyof typeof Ionicons.glyphMap;
  title: string;
  subtitle?: string;
  onPress?: () => void;
  right?: ReactNode;
  tone?: 'default' | 'danger';
  last?: boolean;
}) {
  const color = tone === 'danger' ? colors.danger : colors.text;
  return (
    <Pressable
      accessibilityRole={onPress ? 'button' : undefined}
      disabled={!onPress}
      onPress={onPress}
      style={({ pressed }) => [styles.row, !last && styles.rowDivider, pressed && styles.rowPressed]}
    >
      {icon && <Ionicons name={icon} size={20} color={tone === 'danger' ? colors.danger : colors.textMuted} />}
      <View style={styles.rowText}>
        <Text style={[styles.rowTitle, { color }]} numberOfLines={1}>
          {title}
        </Text>
        {subtitle ? (
          <Text style={styles.rowSubtitle} numberOfLines={1}>
            {subtitle}
          </Text>
        ) : null}
      </View>
      {right ?? (onPress && tone === 'default' ? (
        <Ionicons name="chevron-forward" size={18} color={colors.textFaint} />
      ) : null)}
    </Pressable>
  );
}

export type StatusTone = 'accent' | 'success' | 'danger' | 'muted';

export function StatusText({ label, tone }: { label: string; tone: StatusTone }) {
  return <Text style={[styles.status, { color: statusColors[tone] }]}>{label}</Text>;
}

const statusColors: Record<StatusTone, string> = {
  accent: colors.accent,
  success: colors.success,
  danger: colors.danger,
  muted: colors.textMuted,
};

export function TextButton({
  label,
  onPress,
  loading = false,
  tone = 'default',
  accessibilityLabel,
}: {
  label: string;
  onPress: () => void;
  loading?: boolean;
  tone?: 'default' | 'danger';
  accessibilityLabel?: string;
}) {
  const color = tone === 'danger' ? colors.danger : colors.accent;
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={accessibilityLabel ?? label}
      accessibilityState={{ disabled: loading, busy: loading }}
      disabled={loading}
      hitSlop={10}
      onPress={onPress}
      style={({ pressed }) => [styles.textButton, pressed && styles.textButtonPressed]}
    >
      <Text style={[styles.textButtonLabel, { color }, loading && styles.hidden]}>{label}</Text>
      {loading ? <ActivityIndicator color={color} style={styles.textButtonSpinner} /> : null}
    </Pressable>
  );
}

export function Plate({ plate }: { plate: string }) {
  return (
    <View style={styles.plate}>
      <View style={styles.plateBand}>
        <Text style={styles.plateBandText}>UA</Text>
      </View>
      <Text style={styles.plateText}>{plate}</Text>
    </View>
  );
}

export function EmptyState({ title, text }: { title: string; text?: string }) {
  return (
    <View style={styles.empty}>
      <Text style={styles.emptyTitle}>{title}</Text>
      {text ? <Text style={styles.emptyText}>{text}</Text> : null}
    </View>
  );
}

export function ErrorBanner({ message }: { message: string }) {
  return (
    <View style={styles.banner}>
      <Ionicons name="alert-circle" size={18} color={colors.danger} />
      <Text style={styles.bannerText}>{message}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  button: {
    height: 50,
    borderRadius: radius.md,
    borderWidth: 1,
    alignItems: 'center',
    justifyContent: 'center',
    paddingHorizontal: space.xl,
  },
  buttonPressed: {
    opacity: 0.85,
  },
  buttonInactive: {
    opacity: 0.5,
  },
  buttonLabel: {
    fontSize: 17,
    fontWeight: '700',
  },
  field: {
    gap: space.sm,
  },
  fieldLabel: {
    ...type.label,
    color: colors.textMuted,
  },
  inputWrap: {
    height: 50,
    borderRadius: radius.md,
    borderWidth: 1,
    borderColor: colors.border,
    backgroundColor: colors.surface,
    flexDirection: 'row',
    alignItems: 'center',
    paddingHorizontal: space.lg,
    gap: space.sm,
  },
  inputFocused: {
    borderColor: colors.accent,
  },
  inputError: {
    borderColor: colors.danger,
  },
  input: {
    flex: 1,
    height: '100%',
    color: colors.text,
    fontSize: 17,
  },
  fieldError: {
    ...type.caption,
    color: colors.danger,
  },
  card: {
    backgroundColor: colors.surface,
    borderRadius: radius.lg,
    borderWidth: 1,
    borderColor: colors.border,
    overflow: 'hidden',
  },
  sectionTitle: {
    fontSize: 15,
    fontWeight: '600',
    color: colors.text,
    marginTop: space.xl,
    marginBottom: space.xs,
  },
  row: {
    minHeight: 56,
    flexDirection: 'row',
    alignItems: 'center',
    paddingHorizontal: space.lg,
    paddingVertical: space.md,
    gap: space.md,
  },
  rowDivider: {
    borderBottomWidth: StyleSheet.hairlineWidth,
    borderBottomColor: colors.border,
  },
  rowPressed: {
    backgroundColor: colors.surfaceRaised,
  },
  rowText: {
    flex: 1,
    gap: 2,
  },
  rowTitle: {
    ...type.body,
    fontWeight: '500',
  },
  rowSubtitle: {
    ...type.caption,
    color: colors.textMuted,
  },
  status: {
    fontSize: 13,
    fontWeight: '600',
  },
  textButton: {
    minWidth: 44,
    minHeight: 40,
    alignItems: 'center',
    justifyContent: 'center',
  },
  textButtonPressed: {
    opacity: 0.6,
  },
  textButtonLabel: {
    fontSize: 15,
    fontWeight: '600',
  },
  textButtonSpinner: {
    position: 'absolute',
  },
  hidden: {
    opacity: 0,
  },
  plate: {
    flexDirection: 'row',
    alignItems: 'stretch',
    backgroundColor: colors.plate,
    borderRadius: 6,
    overflow: 'hidden',
    borderWidth: 1.5,
    borderColor: '#0F0F12',
    alignSelf: 'flex-start',
  },
  plateBand: {
    backgroundColor: colors.plateBand,
    paddingHorizontal: 5,
    justifyContent: 'flex-end',
    paddingBottom: 3,
  },
  plateBandText: {
    color: '#FFD500',
    fontSize: 9,
    fontWeight: '800',
  },
  plateText: {
    color: colors.plateText,
    fontSize: 17,
    fontWeight: '800',
    letterSpacing: 1.2,
    paddingHorizontal: 10,
    paddingVertical: 4,
    fontVariant: ['tabular-nums'],
  },
  empty: {
    paddingVertical: space.lg,
    gap: space.xs,
  },
  emptyTitle: {
    ...type.body,
    fontWeight: '600',
    color: colors.text,
  },
  emptyText: {
    ...type.caption,
    color: colors.textMuted,
    lineHeight: 19,
  },
  banner: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.sm,
    backgroundColor: colors.dangerSoft,
    borderRadius: radius.md,
    paddingHorizontal: space.lg,
    paddingVertical: space.md,
  },
  bannerText: {
    ...type.caption,
    color: colors.text,
    flex: 1,
  },
});
