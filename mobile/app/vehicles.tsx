import { useCallback, useEffect, useState } from 'react';
import { ActivityIndicator, ScrollView, StyleSheet, Text, View } from 'react-native';

import { ApiError } from '@/api/client';
import { api } from '@/api/endpoints';
import type { ParkingSpot, Vehicle } from '@/api/types';
import { useAuth } from '@/auth/AuthContext';
import { Screen } from '@/components/Screen';
import {
  Button,
  Card,
  EmptyState,
  ErrorBanner,
  Plate,
  SectionTitle,
  StatusText,
  TextButton,
  TextField,
} from '@/components/ui';
import { confirmAction } from '@/confirm';
import { formatPlate } from '@/format';
import { errorMessage } from '@/messages';
import { colors, space, type } from '@/theme';

const PLATE_ERROR_CODES = new Set(['plate_taken', 'validation_error']);

function vehicleDescription(vehicle: Vehicle): string {
  return [vehicle.brand, vehicle.model].filter(Boolean).join(' ');
}

export default function VehiclesScreen() {
  const { profile, reloadProfile } = useAuth();
  const [vehicles, setVehicles] = useState<Vehicle[] | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [plate, setPlate] = useState('');
  const [brand, setBrand] = useState('');
  const [model, setModel] = useState('');
  const [plateError, setPlateError] = useState<string | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [parkingId, setParkingId] = useState<string | null>(null);
  const spots = profile?.parking_spots ?? [];

  const load = useCallback(async () => {
    try {
      setVehicles(await api.vehicles());
      setLoadError(null);
    } catch (error) {
      setLoadError(errorMessage(error));
    }
  }, []);

  useEffect(() => {
    void load();
    void reloadProfile();
  }, [load, reloadProfile]);

  const park = async (vehicle: Vehicle, spot: ParkingSpot) => {
    if (parkingId) {
      return;
    }
    if (spot.plate_number) {
      const confirmed = await confirmAction(
        `Поставити на ${spot.code}?`,
        `${formatPlate(spot.plate_number)} звільнить паркомісце, і камера перестане його пропускати`,
        'Поставити',
      );
      if (!confirmed) {
        return;
      }
    }
    setParkingId(`${vehicle.id}:${spot.id}`);
    try {
      await api.setParkingVehicle(spot.id, vehicle.id);
      await Promise.all([reloadProfile(), load()]);
    } catch (error) {
      setLoadError(errorMessage(error));
      void reloadProfile();
    } finally {
      setParkingId(null);
    }
  };

  const remove = async (vehicle: Vehicle) => {
    const confirmed = await confirmAction(
      'Видалити авто?',
      `${formatPlate(vehicle.plate_number)} буде видалено з вашого акаунта`,
      'Видалити',
    );
    if (!confirmed) {
      return;
    }
    setDeletingId(vehicle.id);
    try {
      await api.deleteVehicle(vehicle.id);
      await Promise.all([load(), reloadProfile()]);
    } catch (error) {
      setLoadError(errorMessage(error));
    } finally {
      setDeletingId(null);
    }
  };

  const add = async () => {
    const plateValue = plate.trim();
    setFormError(null);
    if (!plateValue) {
      setPlateError('Введіть номер авто');
      return;
    }
    setPlateError(null);
    setSaving(true);
    try {
      await api.addVehicle({
        plate_number: plateValue,
        brand: brand.trim() || undefined,
        model: model.trim() || undefined,
      });
      setPlate('');
      setBrand('');
      setModel('');
      await Promise.all([load(), reloadProfile()]);
    } catch (error) {
      if (error instanceof ApiError && PLATE_ERROR_CODES.has(error.code)) {
        setPlateError(
          error.code === 'validation_error'
            ? 'Невірний формат номера, наприклад AA 1234 BC'
            : errorMessage(error),
        );
      } else {
        setFormError(errorMessage(error));
      }
    } finally {
      setSaving(false);
    }
  };

  return (
    <Screen title="Мої авто" back>
      <ScrollView
        style={styles.flex}
        contentContainerStyle={styles.content}
        keyboardShouldPersistTaps="handled"
        keyboardDismissMode="interactive"
        automaticallyAdjustKeyboardInsets
        showsVerticalScrollIndicator={false}
      >
        {loadError ? <ErrorBanner message={loadError} /> : null}

        {vehicles === null && !loadError ? (
          <ActivityIndicator color={colors.accent} style={styles.loader} />
        ) : null}

        {vehicles !== null && vehicles.length === 0 ? (
          <EmptyState title="Авто ще не додано" text="Камера пропускає авто, що стоять на паркомісцях вашої квартири." />
        ) : null}

        {vehicles !== null && vehicles.length > 0 ? (
          <Card>
            {vehicles.map((vehicle, index) => {
              const description = vehicleDescription(vehicle);
              const deleting = deletingId === vehicle.id;
              const plateLabel = formatPlate(vehicle.plate_number);
              const ownSpot = spots.find((spot) => spot.vehicle_id === vehicle.id) ?? null;
              return (
                <View
                  key={vehicle.id}
                  style={[styles.vehicleRow, index < vehicles.length - 1 && styles.divider]}
                >
                  <View style={styles.vehicleInfo}>
                    <Plate plate={plateLabel} />
                    {description ? (
                      <Text style={styles.vehicleMeta} numberOfLines={1}>
                        {description}
                      </Text>
                    ) : null}
                    {ownSpot ? <StatusText label={`На паркомісці ${ownSpot.code}`} tone="success" /> : null}
                    {!ownSpot && spots.length > 0 ? (
                      <View style={styles.parkAction}>
                        {spots.map((spot) => (
                          <TextButton
                            key={spot.id}
                            label={`Поставити на ${spot.code}`}
                            accessibilityLabel={
                              spot.plate_number
                                ? `Поставити ${plateLabel} на паркомісце ${spot.code} замість ${formatPlate(spot.plate_number)}`
                                : `Поставити ${plateLabel} на паркомісце ${spot.code}`
                            }
                            loading={parkingId === `${vehicle.id}:${spot.id}`}
                            onPress={() => void park(vehicle, spot)}
                          />
                        ))}
                      </View>
                    ) : null}
                  </View>
                  <TextButton
                    label="Видалити"
                    accessibilityLabel={`Видалити ${plateLabel}`}
                    tone="danger"
                    loading={deleting}
                    onPress={() => void remove(vehicle)}
                  />
                </View>
              );
            })}
          </Card>
        ) : null}

        <SectionTitle>Додати авто</SectionTitle>
        <Card style={styles.form}>
          <TextField
            label="Номер"
            value={plate}
            onChangeText={(value) => {
              setPlate(value);
              setPlateError(null);
            }}
            autoCapitalize="characters"
            autoCorrect={false}
            autoComplete="off"
            placeholder="AA 1234 BC"
            maxLength={16}
            returnKeyType="next"
            error={plateError}
          />
          <TextField
            label="Марка"
            value={brand}
            onChangeText={setBrand}
            autoCorrect={false}
            placeholder="Toyota"
            maxLength={50}
            returnKeyType="next"
          />
          <TextField
            label="Модель"
            value={model}
            onChangeText={setModel}
            autoCorrect={false}
            placeholder="Corolla"
            maxLength={50}
            returnKeyType="done"
            onSubmitEditing={() => void add()}
          />
          {formError ? <ErrorBanner message={formError} /> : null}
          <Button label="Додати" onPress={() => void add()} loading={saving} />
        </Card>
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
    paddingTop: space.sm,
    paddingBottom: space.xxl,
    gap: space.md,
  },
  loader: {
    marginVertical: space.xxl,
  },
  vehicleRow: {
    flexDirection: 'row',
    alignItems: 'center',
    paddingHorizontal: space.lg,
    paddingVertical: space.md,
    gap: space.md,
  },
  divider: {
    borderBottomWidth: StyleSheet.hairlineWidth,
    borderBottomColor: colors.border,
  },
  vehicleInfo: {
    flex: 1,
    gap: space.sm,
  },
  vehicleMeta: {
    ...type.caption,
    color: colors.textMuted,
  },
  parkAction: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    columnGap: space.lg,
    alignItems: 'flex-start',
    marginVertical: -space.sm,
  },
  form: {
    padding: space.lg,
    gap: space.lg,
  },
});
