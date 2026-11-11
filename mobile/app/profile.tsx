import Constants from 'expo-constants';
import { router, useFocusEffect } from 'expo-router';
import { useCallback, useState } from 'react';
import { ActivityIndicator, ScrollView, StyleSheet, Text, View } from 'react-native';

import { api } from '@/api/endpoints';
import type { Subscription, SubscriptionState } from '@/api/types';
import { useAuth } from '@/auth/AuthContext';
import { confirmAction } from '@/confirm';
import { Screen } from '@/components/Screen';
import { Button, Card, Chip, EmptyState, ErrorBanner, ListRow, SectionTitle } from '@/components/ui';
import { formatDate, formatPhone, initials } from '@/format';
import { errorMessage, subscriptionStateLabels } from '@/messages';
import { colors, space, type } from '@/theme';

const stateOrder: Record<SubscriptionState, number> = {
  active: 0,
  upcoming: 1,
  suspended: 2,
  expired: 3,
  cancelled: 4,
};

const stateTone: Record<SubscriptionState, 'success' | 'accent' | 'danger' | 'muted'> = {
  active: 'success',
  upcoming: 'accent',
  suspended: 'danger',
  expired: 'muted',
  cancelled: 'muted',
};

function relevantSubscriptions(items: Subscription[]): Subscription[] {
  const sorted = [...items].sort(
    (left, right) => stateOrder[left.state] - stateOrder[right.state] || right.ends_at.localeCompare(left.ends_at),
  );
  const current = sorted.filter((item) => item.state === 'active' || item.state === 'upcoming' || item.state === 'suspended');
  return current.length > 0 ? current : sorted.slice(0, 1);
}

export default function ProfileScreen() {
  const { profile, reloadProfile, signOut } = useAuth();
  const [subscriptions, setSubscriptions] = useState<Subscription[] | null>(null);
  const [vehicleCount, setVehicleCount] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [signingOut, setSigningOut] = useState(false);

  useFocusEffect(
    useCallback(() => {
      let active = true;
      (async () => {
        try {
          const [loadedSubscriptions, vehicles] = await Promise.all([api.subscriptions(), api.vehicles(), reloadProfile()]);
          if (!active) return;
          setSubscriptions(relevantSubscriptions(loadedSubscriptions));
          setVehicleCount(vehicles.length);
          setError(null);
        } catch (caught) {
          if (active) setError(errorMessage(caught));
        }
      })();
      return () => {
        active = false;
      };
    }, [reloadProfile]),
  );

  const logout = async () => {
    if (!(await confirmAction('Вийти з акаунта?', 'Щоб відкривати ворота, доведеться увійти знову.', 'Вийти'))) {
      return;
    }
    setSigningOut(true);
    await signOut();
  };

  return (
    <Screen title="Профіль" back>
      <ScrollView contentContainerStyle={styles.container}>
        {profile && (
          <View style={styles.identity}>
            <View style={styles.avatar}>
              <Text style={styles.avatarText}>{initials(profile.first_name, profile.last_name)}</Text>
            </View>
            <Text style={styles.name}>
              {profile.first_name} {profile.last_name}
            </Text>
            <Text style={styles.contact}>{formatPhone(profile.phone)}</Text>
            {profile.email ? <Text style={styles.contactMuted}>{profile.email}</Text> : null}
          </View>
        )}

        {error ? <ErrorBanner message={error} /> : null}

        <SectionTitle>Абонемент</SectionTitle>
        {subscriptions === null ? (
          <Card style={styles.loadingCard}>
            <ActivityIndicator color={colors.accent} />
          </Card>
        ) : subscriptions.length === 0 ? (
          <Card>
            <EmptyState
              icon="card-outline"
              title="Абонемента немає"
              text="Зверніться до адміністратора паркінгу, щоб оформити абонемент."
            />
          </Card>
        ) : (
          <View style={styles.stack}>
            {subscriptions.map((item) => (
              <Card key={item.id} style={styles.subscription}>
                <View style={styles.subscriptionHead}>
                  <Text style={styles.tariff} numberOfLines={1}>
                    {item.tariff_name ?? 'Абонемент'}
                  </Text>
                  <Chip label={subscriptionStateLabels[item.state]} tone={stateTone[item.state]} />
                </View>
                <View style={styles.facts}>
                  <Fact label="Паркомісце" value={item.parking_spot_code ?? 'Будь-яке вільне'} />
                  <Fact
                    label={item.state === 'upcoming' ? 'Початок' : item.state === 'expired' ? 'Завершився' : 'Діє до'}
                    value={formatDate(item.state === 'upcoming' ? item.starts_at : item.ends_at)}
                  />
                </View>
              </Card>
            ))}
          </View>
        )}

        <SectionTitle>Акаунт</SectionTitle>
        <Card>
          <ListRow
            icon="car-outline"
            title="Мої авто"
            subtitle={vehicleCount === null ? undefined : vehicleCount === 0 ? 'Ще не додано' : `Додано: ${vehicleCount}`}
            onPress={() => router.push('/vehicles')}
          />
          <ListRow icon="time-outline" title="Історія відкриттів" onPress={() => router.push('/history')} />
          <ListRow icon="key-outline" title="Змінити пароль" onPress={() => router.push('/password')} last />
        </Card>

        <Button label="Вийти" variant="danger" onPress={logout} loading={signingOut} style={styles.logout} />
        <Text style={styles.version}>Брама {Constants.expoConfig?.version ?? ''}</Text>
      </ScrollView>
    </Screen>
  );
}

function Fact({ label, value }: { label: string; value: string }) {
  return (
    <View style={styles.fact}>
      <Text style={styles.factLabel}>{label}</Text>
      <Text style={styles.factValue}>{value}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  container: {
    paddingHorizontal: space.lg,
    paddingBottom: space.xxl,
  },
  identity: {
    alignItems: 'center',
    paddingVertical: space.xl,
    gap: space.xs,
  },
  avatar: {
    width: 76,
    height: 76,
    borderRadius: 38,
    backgroundColor: colors.accentSoft,
    borderWidth: 1,
    borderColor: colors.accent,
    alignItems: 'center',
    justifyContent: 'center',
    marginBottom: space.md,
  },
  avatarText: {
    fontSize: 26,
    fontWeight: '700',
    color: colors.accent,
  },
  name: {
    ...type.title,
    color: colors.text,
  },
  contact: {
    ...type.body,
    color: colors.textMuted,
    fontVariant: ['tabular-nums'],
  },
  contactMuted: {
    ...type.caption,
    color: colors.textFaint,
  },
  loadingCard: {
    paddingVertical: space.xl,
    alignItems: 'center',
  },
  stack: {
    gap: space.md,
  },
  subscription: {
    padding: space.lg,
    gap: space.lg,
  },
  subscriptionHead: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    gap: space.md,
  },
  tariff: {
    ...type.heading,
    color: colors.text,
    flex: 1,
  },
  facts: {
    flexDirection: 'row',
    gap: space.lg,
  },
  fact: {
    flex: 1,
    gap: 4,
  },
  factLabel: {
    ...type.caption,
    color: colors.textMuted,
  },
  factValue: {
    ...type.body,
    fontWeight: '600',
    color: colors.text,
  },
  logout: {
    marginTop: space.xxl,
  },
  version: {
    ...type.caption,
    color: colors.textFaint,
    textAlign: 'center',
    marginTop: space.lg,
  },
});
