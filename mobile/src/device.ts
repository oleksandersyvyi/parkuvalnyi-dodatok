import Constants from 'expo-constants';
import * as Crypto from 'expo-crypto';
import { Platform } from 'react-native';

import type { DeviceInfo } from '@/api/types';
import { readSecure, writeSecure } from '@/auth/storage';

const DEVICE_UID_KEY = 'brama.device_uid';

export async function getDeviceInfo(): Promise<DeviceInfo> {
  let deviceUid = await readSecure(DEVICE_UID_KEY);
  if (!deviceUid) {
    deviceUid = Crypto.randomUUID();
    await writeSecure(DEVICE_UID_KEY, deviceUid);
  }
  return {
    device_uid: deviceUid,
    platform: Platform.OS === 'android' ? 'android' : 'ios',
    model: Platform.OS === 'web' ? 'Web preview' : null,
    os_version: String(Platform.Version).slice(0, 32),
    app_version: Constants.expoConfig?.version ?? null,
  };
}
