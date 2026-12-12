export type PermissionType = 'CAMERA' | 'GPS';

export type PermissionEventType =
  | 'REQUESTED'
  | 'GRANTED'
  | 'DENIED'
  | 'DISMISSED'
  | 'UNAVAILABLE'
  | 'TIMEOUT'
  | 'REVOKED'
  | 'STOPPED'
  | 'CLEARED'
  | 'ERROR';

export type CameraUiState =
  | 'idle'
  | 'requesting'
  | 'granted'
  | 'denied'
  | 'dismissed'
  | 'unavailable'
  | 'revoked'
  | 'stopped'
  | 'error';

export type LocationUiState =
  | 'idle'
  | 'requesting'
  | 'granted'
  | 'denied'
  | 'unavailable'
  | 'timeout'
  | 'revoked'
  | 'cleared'
  | 'error';

export interface PermissionEventMetadata {
  browser_api?: string;
  permission_state?: string;
  device_count?: number;
  facing_mode?: string;
  track_stopped?: boolean;
  high_accuracy_requested?: boolean;
  timeout_ms?: number;
  error_name?: string;
  error_code?: number;
  reason?: string;
  coordinate_storage_policy?: string;
  media_storage_policy?: string;
  cleared?: boolean;
}

export interface PermissionEventCreatePayload {
  permission_type: PermissionType;
  event_type: PermissionEventType;
  consent_given: boolean;
  user_initiated: boolean;
  client_event_id?: string;
  event_metadata?: PermissionEventMetadata;
}

export interface PermissionEventRecord {
  id: string;
  session_id: string | null;
  user_id: string;
  permission_type: PermissionType;
  event_type: PermissionEventType;
  permission_status: string;
  consent_given: boolean;
  user_initiated: boolean;
  client_event_id: string | null;
  event_metadata: PermissionEventMetadata | null;
  created_at: string;
  expires_at: string | null;
  cleared_at: string | null;
}

export interface TestingSessionItem {
  id: string;
  name: string;
  description: string | null;
  session_type: string;
  status: string;
  consent_confirmed: boolean;
  duration_minutes: number;
  created_at: string;
  started_at: string | null;
  ended_at: string | null;
  expires_at: string | null;
}

export interface PaginatedResponse<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

