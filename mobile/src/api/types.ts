export type TokenPair = {
  access_token: string;
  refresh_token: string;
  token_type: string;
  expires_in: number;
};

export type DeviceInfo = {
  device_uid: string;
  platform: 'ios' | 'android';
  model: string | null;
  os_version: string | null;
  app_version: string | null;
};

export type Profile = {
  id: string;
  phone: string;
  email: string | null;
  first_name: string;
  last_name: string;
  status: string;
  created_at: string;
  apartment_number: number | null;
  parking_spots: ParkingSpot[];
};

export type ParkingSpot = {
  id: string;
  code: string;
  vehicle_id: string | null;
  plate_number: string | null;
};

export type Vehicle = {
  id: string;
  plate_number: string;
  brand: string | null;
  model: string | null;
  color: string | null;
  created_at: string;
};

export type VehicleInput = {
  plate_number: string;
  brand?: string;
  model?: string;
};

export type GateDirection = 'entry' | 'exit' | 'both';

export type Gate = {
  id: string;
  code: string;
  name: string;
  direction: GateDirection;
  status: 'active' | 'maintenance' | 'disabled';
  latitude: string | null;
  longitude: string | null;
  geofence_radius_m: number | null;
  requires_location: boolean;
};

export type GateRequestStatus = 'pending' | 'sent' | 'opened' | 'denied' | 'failed' | 'expired';

export type DenialReason =
  | 'client_inactive'
  | 'no_parking_spot'
  | 'gate_unavailable'
  | 'out_of_range'
  | 'location_required'
  | 'rate_limited'
  | 'blacklisted'
  | 'already_inside';

export type GateOpenInput = {
  vehicle_id?: string;
  latitude?: number;
  longitude?: number;
  location_accuracy_m?: number;
  location_captured_at?: string;
};

export type GateRequest = {
  id: string;
  gate_id: string;
  vehicle_id: string | null;
  guest_pass_id: string | null;
  source: 'app' | 'camera';
  status: GateRequestStatus;
  denial_reason: DenialReason | null;
  requested_at: string;
  resolved_at: string | null;
};

export type GuestPassState = 'active' | 'upcoming' | 'expired' | 'cancelled';

export type GuestPass = {
  id: string;
  plate_number: string;
  guest_name: string | null;
  valid_on: string;
  cancelled_at: string | null;
  created_at: string;
  state: GuestPassState;
};

export type GuestPassInput = {
  plate_number: string;
  guest_name: string | null;
  valid_on: string;
};

export type Presence = {
  id: string;
  subject: 'vehicle' | 'guest' | 'client';
  plate_number: string | null;
  guest_name: string | null;
  entered_at: string;
};
