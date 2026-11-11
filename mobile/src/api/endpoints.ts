import { request } from '@/api/client';
import type {
  DeviceInfo,
  Gate,
  GateRequest,
  Profile,
  Subscription,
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
  gates: () => request<Gate[]>('/api/v1/gates'),
  openGate: (gateId: string, idempotencyKey: string) =>
    request<GateRequest>(`/api/v1/gates/${gateId}/open`, {
      method: 'POST',
      headers: { 'Idempotency-Key': idempotencyKey },
      body: {},
    }),
  gateRequests: (limit: number, offset: number) =>
    request<GateRequest[]>(`/api/v1/gate-requests?limit=${limit}&offset=${offset}`),
  vehicles: () => request<Vehicle[]>('/api/v1/vehicles'),
  addVehicle: (input: VehicleInput) => request<Vehicle>('/api/v1/vehicles', { method: 'POST', body: input }),
  deleteVehicle: (vehicleId: string) => request<void>(`/api/v1/vehicles/${vehicleId}`, { method: 'DELETE' }),
  subscriptions: () => request<Subscription[]>('/api/v1/subscriptions'),
};
