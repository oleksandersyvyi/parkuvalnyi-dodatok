import { useRef, useState, type ComponentRef } from 'react';
import { ScrollView, StyleSheet, Text, TextInput, View } from 'react-native';

import { useAuth } from '@/auth/AuthContext';
import { BrandMark } from '@/components/BrandMark';
import { Screen } from '@/components/Screen';
import { Button, ErrorBanner, TextField } from '@/components/ui';
import { errorMessage } from '@/messages';
import { colors, space, type } from '@/theme';

export default function LoginScreen() {
  const { signIn } = useAuth();
  const [phone, setPhone] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const passwordRef = useRef<ComponentRef<typeof TextInput>>(null);

  const submit = async () => {
    if (!phone.trim() || !password) {
      setError('Введіть телефон і пароль');
      return;
    }
    setLoading(true);
    setError(null);
    try {
      await signIn(phone.trim(), password);
    } catch (caught) {
      setError(errorMessage(caught));
      setLoading(false);
    }
  };

  return (
    <Screen>
      <ScrollView
        style={styles.flex}
        contentContainerStyle={styles.container}
        keyboardShouldPersistTaps="handled"
        keyboardDismissMode="interactive"
        automaticallyAdjustKeyboardInsets
      >
        <View style={styles.brand}>
          <BrandMark size={72} />
          <Text style={styles.title}>Брама</Text>
          <Text style={styles.subtitle}>Відкривайте ворота паркінгу одним дотиком</Text>
        </View>

        <View style={styles.form}>
          <TextField
            label="Телефон"
            value={phone}
            onChangeText={setPhone}
            placeholder="+380 50 123 45 67"
            keyboardType="phone-pad"
            textContentType="telephoneNumber"
            autoComplete="tel"
            returnKeyType="next"
            onSubmitEditing={() => passwordRef.current?.focus()}
          />
          <TextField
            ref={passwordRef}
            label="Пароль"
            value={password}
            onChangeText={setPassword}
            placeholder="Ваш пароль"
            secure
            textContentType="password"
            autoComplete="current-password"
            autoCapitalize="none"
            returnKeyType="go"
            onSubmitEditing={submit}
          />
          {error ? <ErrorBanner message={error} /> : null}
          <Button label="Увійти" onPress={submit} loading={loading} style={styles.submit} />
        </View>

        <Text style={styles.hint}>Немає акаунта? Зверніться до адміністратора паркінгу.</Text>
      </ScrollView>
    </Screen>
  );
}

const styles = StyleSheet.create({
  flex: {
    flex: 1,
  },
  container: {
    flexGrow: 1,
    justifyContent: 'center',
    paddingHorizontal: space.xl,
    paddingVertical: space.xxl,
    gap: space.xxl,
  },
  brand: {
    alignItems: 'center',
    gap: space.md,
  },
  title: {
    ...type.hero,
    color: colors.text,
    marginTop: space.sm,
  },
  subtitle: {
    ...type.body,
    color: colors.textMuted,
    textAlign: 'center',
  },
  form: {
    gap: space.lg,
  },
  submit: {
    marginTop: space.sm,
  },
  hint: {
    ...type.caption,
    color: colors.textFaint,
    textAlign: 'center',
  },
});
