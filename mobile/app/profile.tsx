import Constants from 'expo-constants';
import { router, useFocusEffect } from 'expo-router';
import { useCallback, useState } from 'react';
import { ActivityIndicator, ScrollView, StyleSheet, Text, View } from 'react-native';

import { api } from '@/api/endpoints';
import type { GuestPass, Subscription, SubscriptionState } from '@/api/types';
import { useAuth } from '@/auth/AuthContext';
import { confirmAction } from '@/confirm';
import { Screen } from '@/components/Screen';
import { Button, Card, EmptyState, ErrorBanner, ListRow, StatusText, type StatusTone } from '@/components/ui';
import { capitalize, formatDate, formatPhone } from '@/format';
import { errorMessage, subscriptionStateLabels } from '@/messages';
import { colors, space, type } from '@/theme';

const stateOrder: Record<SubscriptionState, number> = {
  active: 0,
  upcoming: 1,
  suspended: 2,
  expired: 3,
  cancelled: 4,
};

const stateTone: Record<SubscriptionState, StatusTone> = {
  active: 'success',
  upcoming: 'accent',
  suspended: 'danger',
  expired: 'muted',
  cancelled: 'muted',
};

function subscriptionDetails(item: Subscription): string {
  const period =
    item.state === 'upcoming'
      ? `з ${formatDate(item.starts_at)}`
      : item.state === 'expired'
        ? `закінчився ${formatDate(item.ends_at)}`
        : `до ${formatDate(item.ends_at)}`;
  const spot = item.parking_spot_code ? `місце ${item.parking_spot_code}` : 'будь-яке вільне місце';
  return capitalize(`${period} · ${spot}`);
}

function plannedGuests(passes: GuestPass[]): number {
  return passes.filter((pass) => pass.state === 'active' || pass.state === 'upcoming').length;
}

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
  const [guestCount, setGuestCount] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [signingOut, setSigningOut] = useState(false);

  useFocusEffect(
    useCallback(() => {
      let active = true;
      void api
        .guestPasses()
        .then((passes) => {
          if (active) setGuestCount(plannedGuests(passes));
        })
        .catch(() => undefined);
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
            <Text style={styles.name}>
              {profile.first_name} {profile.last_name}
            </Text>
            <Text style={styles.contact}>{formatPhone(profile.phone)}</Text>
            {profile.email ? <Text style={styles.contactMuted}>{profile.email}</Text> : null}
          </View>
        )}

        {error ? <ErrorBanner message={error} /> : null}

        {subscriptions === null ? (
          <Card style={styles.loadingCard}>
            <ActivityIndicator color={colors.accent} />
          </Card>
        ) : subscriptions.length === 0 ? (
          <Card style={styles.subscription}>
            <EmptyState title="Абонемента немає" text="Оформити його можна в адміністратора паркінгу." />
          </Card>
        ) : (
          <View style={styles.stack}>
            {subscriptions.map((item) => (
              <Card key={item.id} style={styles.subscription}>
                <View style={styles.subscriptionHead}>
                  <Text style={styles.tariff} numberOfLines={1}>
                    {item.tariff_name ?? 'Абонемент'}
                  </Text>
                  <StatusText label={subscriptionStateLabels[item.state]} tone={stateTone[item.state]} />
                </View>
                <Text style={styles.details}>{subscriptionDetails(item)}</Text>
              </Card>
            ))}
          </View>
        )}

        <Card style={styles.menu}>
          <ListRow
            icon="car-outline"
            title="Мої авто"
            subtitle={vehicleCount === null ? undefined : vehicleCount === 0 ? 'Ще не додано' : `Додано: ${vehicleCount}`}
            onPress={() => router.push('/vehicles')}
          />
          <ListRow
            icon="people-outline"
            title="Гостьові перепустки"
            subtitle={guestCount === null ? undefined : guestCount === 0 ? 'Немає запланованих' : `Заплановано: ${guestCount}`}
            onPress={() => router.push('/guests')}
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

const styles = StyleSheet.create({
  container: {
    paddingHorizontal: space.lg,
    paddingBottom: space.xxl,
  },
  identity: {
    paddingTop: space.md,
    paddingBottom: space.xl,
    paddingHorizontal: space.xs,
    gap: 2,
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
    color: colors.textMuted,
  },
  loadingCard: {
    paddingVertical: space.xl,
    alignItems: 'center',
  },
  stack: {
    gap: space.md,
  },
  subscription: {
    paddingHorizontal: space.lg,
    paddingVertical: space.md,
    gap: space.xs,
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
  details: {
    ...type.caption,
    color: colors.textMuted,
  },
  menu: {
    marginTop: space.lg,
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
