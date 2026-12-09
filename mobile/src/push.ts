import { isRunningInExpoGo } from 'expo';
import Constants from 'expo-constants';
import * as Device from 'expo-device';
import { Platform } from 'react-native';

import { api } from '@/api/endpoints';

const ANDROID_CHANNEL_ID = 'default';

let handlerReady = false;

function easProjectId(): string | null {
  const value: unknown = Constants.expoConfig?.extra?.eas?.projectId ?? Constants.easConfig?.projectId;
  return typeof value === 'string' && value.length > 0 ? value : null;
}

function pushAvailable(): boolean {
  if (Platform.OS !== 'ios' && Platform.OS !== 'android') {
    return false;
  }
  if (!Device.isDevice || !easProjectId()) {
    return false;
  }
  return !(Platform.OS === 'android' && isRunningInExpoGo());
}

export async function registerPushToken(): Promise<void> {
  try {
    const projectId = easProjectId();
    if (!projectId || !pushAvailable()) {
      return;
    }
    const Notifications = await import('expo-notifications');
    if (!handlerReady) {
      Notifications.setNotificationHandler({
        handleNotification: async () => ({
          shouldShowBanner: true,
          shouldShowList: true,
          shouldPlaySound: true,
          shouldSetBadge: false,
        }),
      });
      handlerReady = true;
    }
    if (Platform.OS === 'android') {
      await Notifications.setNotificationChannelAsync(ANDROID_CHANNEL_ID, {
        name: 'Заїзди на паркінг',
        importance: Notifications.AndroidImportance.HIGH,
      });
    }
    const current = await Notifications.getPermissionsAsync();
    const granted =
      current.granted || (current.canAskAgain && (await Notifications.requestPermissionsAsync()).granted);
    if (!granted) {
      return;
    }
    const token = await Notifications.getExpoPushTokenAsync({ projectId });
    await api.registerPushToken(token.data);
  } catch {
    return;
  }
}

export async function unregisterPushToken(): Promise<void> {
  try {
    if (pushAvailable()) {
      await api.removePushToken();
    }
  } catch {
    return;
  }
}
