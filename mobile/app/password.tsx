import { router } from 'expo-router';
import { useState } from 'react';
import { ScrollView, StyleSheet, Text } from 'react-native';

import { ApiError } from '@/api/client';
import { api } from '@/api/endpoints';
import { Screen } from '@/components/Screen';
import { Button, ErrorBanner, TextField } from '@/components/ui';
import { notify } from '@/confirm';
import { errorMessage } from '@/messages';
import { colors, space, type } from '@/theme';

type FieldErrors = {
  current?: string;
  next?: string;
  repeat?: string;
};

const LETTER_PATTERN = /[A-Za-zА-Яа-яІіЇїЄєҐґ]/;
const DIGIT_PATTERN = /\d/;

function utf8Length(value: string): number {
  let bytes = 0;
  for (const char of value) {
    const code = char.codePointAt(0) ?? 0;
    bytes += code < 0x80 ? 1 : code < 0x800 ? 2 : code < 0x10000 ? 3 : 4;
  }
  return bytes;
}

function validate(current: string, next: string, repeat: string): FieldErrors {
  const errors: FieldErrors = {};
  if (!current) {
    errors.current = 'Введіть поточний пароль';
  }
  if (next.length < 8) {
    errors.next = 'Мінімум 8 символів';
  } else if (!LETTER_PATTERN.test(next) || !DIGIT_PATTERN.test(next)) {
    errors.next = 'Пароль має містити літери і цифри';
  } else if (utf8Length(next) > 72) {
    errors.next = 'Пароль задовгий';
  } else if (next === current) {
    errors.next = 'Новий пароль має відрізнятися від поточного';
  }
  if (repeat !== next) {
    errors.repeat = 'Паролі не збігаються';
  }
  return errors;
}

export default function PasswordScreen() {
  const [current, setCurrent] = useState('');
  const [next, setNext] = useState('');
  const [repeat, setRepeat] = useState('');
  const [submitted, setSubmitted] = useState(false);
  const [serverFieldError, setServerFieldError] = useState<string | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const errors = submitted ? validate(current, next, repeat) : {};

  const save = async () => {
    setSubmitted(true);
    setFormError(null);
    setServerFieldError(null);
    const found = validate(current, next, repeat);
    if (found.current || found.next || found.repeat) {
      return;
    }
    setSaving(true);
    try {
      await api.changePassword(current, next);
      notify('Пароль змінено', 'Інші пристрої вийшли з акаунта');
      router.back();
    } catch (error) {
      if (error instanceof ApiError && error.code === 'invalid_current_password') {
        setServerFieldError(errorMessage(error));
      } else {
        setFormError(errorMessage(error));
      }
    } finally {
      setSaving(false);
    }
  };

  return (
    <Screen title="Зміна пароля" back>
      <ScrollView
        style={styles.flex}
        keyboardDismissMode="interactive"
        automaticallyAdjustKeyboardInsets
        contentContainerStyle={styles.content}
        keyboardShouldPersistTaps="handled"
        showsVerticalScrollIndicator={false}
      >
        <TextField
          label="Поточний пароль"
          secure
          value={current}
          onChangeText={(value) => {
            setCurrent(value);
            setServerFieldError(null);
          }}
          autoCapitalize="none"
          autoCorrect={false}
          autoComplete="current-password"
          textContentType="password"
          returnKeyType="next"
          maxLength={128}
          error={serverFieldError ?? errors.current}
        />
        <TextField
          label="Новий пароль"
          secure
          value={next}
          onChangeText={setNext}
          autoCapitalize="none"
          autoCorrect={false}
          autoComplete="new-password"
          textContentType="newPassword"
          returnKeyType="next"
          maxLength={72}
          error={errors.next}
        />
        <TextField
          label="Повторіть пароль"
          secure
          value={repeat}
          onChangeText={setRepeat}
          autoCapitalize="none"
          autoCorrect={false}
          autoComplete="new-password"
          textContentType="newPassword"
          returnKeyType="done"
          maxLength={72}
          error={errors.repeat}
          onSubmitEditing={() => void save()}
        />
        <Text style={styles.hint}>
          Мінімум 8 символів, літери і цифри. Після зміни пароля інші пристрої вийдуть з акаунта.
        </Text>
        {formError ? <ErrorBanner message={formError} /> : null}
        <Button label="Зберегти" onPress={() => void save()} loading={saving} style={styles.button} />
      </ScrollView>
    </Screen>
  );
}

const styles = StyleSheet.create({
  flex: {
    flex: 1,
  },
  content: {
    paddingHorizontal: space.lg,
    paddingTop: space.lg,
    paddingBottom: space.xxl,
    gap: space.lg,
  },
  hint: {
    ...type.caption,
    color: colors.textMuted,
    lineHeight: 19,
  },
  button: {
    marginTop: space.sm,
  },
});
