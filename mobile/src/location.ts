import * as Location from 'expo-location';

import type { GateOpenInput } from '@/api/types';

type LocationFields = Pick<GateOpenInput, 'latitude' | 'longitude' | 'location_accuracy_m' | 'location_captured_at'>;

const FIX_TIMEOUT_MS = 6000;
const LAST_KNOWN_TIMEOUT_MS = 1500;
const LAST_KNOWN_MAX_AGE_MS = 60000;
const LAST_KNOWN_MAX_ACCURACY_M = 500;
const MAX_ACCURACY_M = 100000;

function round(value: number, digits: number): number {
  const factor = 10 ** digits;
  return Math.round(value * factor) / factor;
}

function toFields(position: Location.LocationObject): LocationFields | null {
  const { latitude, longitude, accuracy } = position.coords;
  if (!Number.isFinite(latitude) || !Number.isFinite(longitude)) {
    return null;
  }
  const captured = Number.isFinite(position.timestamp) ? new Date(position.timestamp) : new Date();
  const fields: LocationFields = {
    latitude: round(latitude, 6),
    longitude: round(longitude, 6),
    location_captured_at: captured.toISOString(),
  };
  if (typeof accuracy === 'number' && Number.isFinite(accuracy) && accuracy >= 0) {
    fields.location_accuracy_m = Math.min(round(accuracy, 1), MAX_ACCURACY_M);
  }
  return fields;
}

function withTimeout<T>(promise: Promise<T>, ms: number): Promise<T | null> {
  return new Promise((resolve) => {
    const timer = setTimeout(() => resolve(null), ms);
    promise.then(
      (value) => {
        clearTimeout(timer);
        resolve(value);
      },
      () => {
        clearTimeout(timer);
        resolve(null);
      },
    );
  });
}

async function ensurePermission(): Promise<boolean> {
  const current = await Location.getForegroundPermissionsAsync();
  if (current.granted) {
    return true;
  }
  if (!current.canAskAgain) {
    return false;
  }
  return (await Location.requestForegroundPermissionsAsync()).granted;
}

export async function currentLocation(): Promise<LocationFields | null> {
  try {
    if (!(await ensurePermission())) {
      return null;
    }
    const fresh = await withTimeout(
      Location.getCurrentPositionAsync({ accuracy: Location.Accuracy.Balanced }),
      FIX_TIMEOUT_MS,
    );
    const fromFresh = fresh ? toFields(fresh) : null;
    if (fromFresh) {
      return fromFresh;
    }
    const last = await withTimeout(
      Location.getLastKnownPositionAsync({
        maxAge: LAST_KNOWN_MAX_AGE_MS,
        requiredAccuracy: LAST_KNOWN_MAX_ACCURACY_M,
      }),
      LAST_KNOWN_TIMEOUT_MS,
    );
    return last ? toFields(last) : null;
  } catch {
    return null;
  }
}
