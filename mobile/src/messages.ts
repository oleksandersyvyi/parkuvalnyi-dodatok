import { ApiError } from '@/api/client';
import type { DenialReason, GateDirection, GateRequestStatus, SubscriptionState } from '@/api/types';

const errorMessages: Record<string, string> = {
  invalid_credentials: 'Невірний телефон або пароль',
  account_locked: 'Забагато невдалих спроб. Спробуйте через 15 хвилин',
  account_inactive: 'Акаунт неактивний. Зверніться до адміністратора паркінгу',
  network_error: 'Немає зв’язку з сервером. Перевірте інтернет',
  validation_error: 'Перевірте введені дані',
  invalid_current_password: 'Поточний пароль невірний',
  plate_taken: 'Авто з таким номером уже зареєстроване',
  vehicle_limit_reached: 'Можна додати не більше 5 авто',
  vehicle_not_found: 'Авто не знайдено',
  gate_not_found: 'Ворота недоступні',
  gate_request_conflict: 'Запит уже обробляється',
  idempotency_key_reused: 'Запит уже обробляється',
  session_expired: 'Сесія завершилась. Увійдіть знову',
  invalid_token: 'Сесія завершилась. Увійдіть знову',
  not_authenticated: 'Сесія завершилась. Увійдіть знову',
};

export const denialMessages: Record<DenialReason, string> = {
  no_active_subscription: 'Немає активного абонемента',
  gate_unavailable: 'Ворота на обслуговуванні',
  rate_limited: 'Ворота вже відкриваються',
  client_inactive: 'Акаунт неактивний',
  out_of_range: 'Ви задалеко від воріт',
};

export const requestStatusLabels: Record<GateRequestStatus, string> = {
  pending: 'Очікує',
  sent: 'Надіслано',
  opened: 'Відкрито',
  denied: 'Відмовлено',
  failed: 'Збій',
  expired: 'Не підтверджено',
};

export const gateNoAnswerMessage = 'Ворота не відповіли. Спробуйте ще раз';

export const subscriptionStateLabels: Record<SubscriptionState, string> = {
  active: 'Діє',
  upcoming: 'Ще не почався',
  expired: 'Завершився',
  suspended: 'Призупинено',
  cancelled: 'Скасовано',
};

export const directionLabels: Record<GateDirection, string> = {
  entry: 'В’їзд',
  exit: 'Виїзд',
  both: 'В’їзд і виїзд',
};

export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    return errorMessages[error.code] ?? 'Щось пішло не так. Спробуйте ще раз';
  }
  return 'Щось пішло не так. Спробуйте ще раз';
}
