import Constants from 'expo-constants';
import { router, useFocusEffect } from 'expo-router';
import { useCallback, useState } from 'react';
import { ScrollView, StyleSheet, Text, View } from 'react-native';

import { api } from '@/api/endpoints';
import type { GuestPass } from '@/api/types';
import { useAuth } from '@/auth/AuthContext';
import { confirmAction } from '@/confirm';
import { Screen } from '@/components/Screen';
import { Button, Card, EmptyState, ErrorBanner, ListRow } from '@/components/ui';
import { formatPhone } from '@/format';
import { errorMessage, noApartmentMessage, spotVehicleLabel } from '@/messages';
import { colors, space, type } from '@/theme';

function plannedGuests(passes: GuestPass[]): number {
  return passes.filter((pass) => pass.state === 'active' || pass.state === 'upcoming').length;
}

export default function ProfileScreen() {
  const { profile, reloadProfile, signOut } = useAuth();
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
          const [vehicles] = await Promise.all([api.vehicles(), reloadProfile()]);
          if (!active) return;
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

        {profile ? (
          <Card style={styles.apartment}>
            {profile.apartment_number === null ? (
              <EmptyState title={noApartmentMessage} text="Зверніться до адміністратора будинку." />
            ) : (
              <>
                <Text style={styles.apartmentTitle}>Квартира {profile.apartment_number}</Text>
                {profile.parking_spots.length === 0 ? (
                  <Text style={styles.details}>Паркомісця ще не закріплені</Text>
                ) : (
                  profile.parking_spots.map((spot) => (
                    <Text key={spot.id} style={styles.details}>
                      Паркомісце {spot.code} · {spotVehicleLabel(spot)}
                    </Text>
                  ))
                )}
              </>
            )}
          </Card>
        ) : null}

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
  apartment: {
    paddingHorizontal: space.lg,
    paddingVertical: space.md,
    gap: space.xs,
  },
  apartmentTitle: {
    ...type.heading,
    color: colors.text,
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
