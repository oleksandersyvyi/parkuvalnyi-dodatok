import { request } from '@/api/client';
import type {
  DeviceInfo,
  Gate,
  GateOpenInput,
  GateRequest,
  GuestPass,
  GuestPassInput,
  Presence,
  Profile,
  TokenPair,
  Vehicle,
  VehicleInput,
} from '@/api/types';

export const api = {
  login: (phone: string, password: string, device: DeviceInfo) =>
    request<TokenPair>('/api/v1/auth/login', {
      method: 'POST',
      body: { phone, password, device },
      auth: false,
    }),
  logout: () => request<void>('/api/v1/auth/logout', { method: 'POST' }),
  me: () => request<Profile>('/api/v1/me'),
  changePassword: (currentPassword: string, newPassword: string) =>
    request<void>('/api/v1/me/password', {
      method: 'POST',
      body: { current_password: currentPassword, new_password: newPassword },
    }),
  registerPushToken: (pushToken: string) =>
    request<void>('/api/v1/me/push-token', { method: 'PUT', body: { push_token: pushToken } }),
  removePushToken: () => request<void>('/api/v1/me/push-token', { method: 'DELETE' }),
  setParkingVehicle: (spotId: string, vehicleId: string) =>
    request<Profile>(`/api/v1/me/parking-spots/${spotId}`, { method: 'PUT', body: { vehicle_id: vehicleId } }),
  gates: () => request<Gate[]>('/api/v1/gates'),
  openGate: (gateId: string, idempotencyKey: string, input: GateOpenInput) =>
    request<GateRequest>(`/api/v1/gates/${gateId}/open`, {
      method: 'POST',
      headers: { 'Idempotency-Key': idempotencyKey },
      body: input,
    }),
  gateRequests: (limit: number, offset: number) =>
    request<GateRequest[]>(`/api/v1/gate-requests?limit=${limit}&offset=${offset}`),
  presence: () => request<Presence[]>('/api/v1/presence'),
  vehicles: () => request<Vehicle[]>('/api/v1/vehicles'),
  addVehicle: (input: VehicleInput) => request<Vehicle>('/api/v1/vehicles', { method: 'POST', body: input }),
  deleteVehicle: (vehicleId: string) => request<void>(`/api/v1/vehicles/${vehicleId}`, { method: 'DELETE' }),
  guestPasses: () => request<GuestPass[]>('/api/v1/guest-passes'),
  addGuestPass: (input: GuestPassInput) => request<GuestPass>('/api/v1/guest-passes', { method: 'POST', body: input }),
  cancelGuestPass: (passId: string) => request<void>(`/api/v1/guest-passes/${passId}`, { method: 'DELETE' }),
};
