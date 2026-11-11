import Ionicons from '@expo/vector-icons/Ionicons';
import { useCallback, useEffect, useState } from 'react';
import {
  ActivityIndicator,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  View,
} from 'react-native';

import { ApiError } from '@/api/client';
import { api } from '@/api/endpoints';
import type { Vehicle } from '@/api/types';
import { Screen } from '@/components/Screen';
import { Button, Card, EmptyState, ErrorBanner, Plate, SectionTitle, TextField } from '@/components/ui';
import { confirmAction } from '@/confirm';
import { formatPlate } from '@/format';
import { errorMessage } from '@/messages';
import { colors, space, type } from '@/theme';

const PLATE_ERROR_CODES = new Set(['plate_taken', 'validation_error']);

function vehicleDescription(vehicle: Vehicle): string {
  return [vehicle.brand, vehicle.model].filter(Boolean).join(' ');
}

export default function VehiclesScreen() {
  const [vehicles, setVehicles] = useState<Vehicle[] | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [plate, setPlate] = useState('');
  const [brand, setBrand] = useState('');
  const [model, setModel] = useState('');
  const [plateError, setPlateError] = useState<string | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [deletingId, setDeletingId] = useState<string | null>(null);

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
  }, [load]);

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
      await load();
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
      await load();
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
          <Card>
            <EmptyState
              icon="car-outline"
              title="Ще немає авто"
              text="Додайте авто, на якому заїжджаєте на паркінг"
            />
          </Card>
        ) : null}

        {vehicles !== null && vehicles.length > 0 ? (
          <Card>
            {vehicles.map((vehicle, index) => {
              const description = vehicleDescription(vehicle);
              const deleting = deletingId === vehicle.id;
              return (
                <View
                  key={vehicle.id}
                  style={[styles.vehicleRow, index < vehicles.length - 1 && styles.divider]}
                >
                  <View style={styles.vehicleInfo}>
                    <Plate plate={formatPlate(vehicle.plate_number)} />
                    {description ? (
                      <Text style={styles.vehicleMeta} numberOfLines={1}>
                        {description}
                      </Text>
                    ) : null}
                  </View>
                  <Pressable
                    accessibilityRole="button"
                    accessibilityLabel={`Видалити ${formatPlate(vehicle.plate_number)}`}
                    disabled={deleting}
                    hitSlop={10}
                    onPress={() => void remove(vehicle)}
                    style={({ pressed }) => [styles.deleteButton, pressed && styles.deletePressed]}
                  >
                    {deleting ? (
                      <ActivityIndicator color={colors.danger} />
                    ) : (
                      <Ionicons name="trash-outline" size={20} color={colors.danger} />
                    )}
                  </Pressable>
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
  deleteButton: {
    width: 40,
    height: 40,
    borderRadius: 20,
    alignItems: 'center',
    justifyContent: 'center',
    backgroundColor: colors.dangerSoft,
  },
  deletePressed: {
    opacity: 0.7,
  },
  form: {
    padding: space.lg,
    gap: space.lg,
  },
});
