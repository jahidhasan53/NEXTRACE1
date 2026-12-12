import { apiRequest } from './apiClient';
import type {
  PaginatedResponse,
  PermissionEventCreatePayload,
  PermissionEventRecord,
  PermissionType,
  TestingSessionItem,
} from '@/types/permission';

export function buildClientEventId(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID();
  }
  return `evt-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
}

export async function listActiveSessions(): Promise<
  PaginatedResponse<TestingSessionItem>
> {
  return apiRequest<PaginatedResponse<TestingSessionItem>>(
    '/sessions/?status=ACTIVE&page=1&page_size=20'
  );
}

export async function recordSessionPermissionEvent(
  sessionId: string,
  payload: PermissionEventCreatePayload
): Promise<PermissionEventRecord> {
  return apiRequest<PermissionEventRecord>(
    `/sessions/${encodeURIComponent(sessionId)}/permission-events`,
    {
      method: 'POST',
      body: JSON.stringify(payload),
    }
  );
}

export async function listSessionPermissionEvents(
  sessionId: string,
  params: {
    page?: number;
    pageSize?: number;
    permissionType?: PermissionType;
  } = {}
): Promise<PaginatedResponse<PermissionEventRecord>> {
  const query = new URLSearchParams();
  query.set('page', String(params.page ?? 1));
  query.set('page_size', String(params.pageSize ?? 10));
  if (params.permissionType) {
    query.set('permission_type', params.permissionType);
  }

  return apiRequest<PaginatedResponse<PermissionEventRecord>>(
    `/sessions/${encodeURIComponent(sessionId)}/permission-events?${query.toString()}`
  );
}

export async function clearLocationPermissionMetadata(
  sessionId: string
): Promise<{ cleared_events: number; message: string }> {
  return apiRequest<{ cleared_events: number; message: string }>(
    '/location/clear',
    {
      method: 'POST',
      body: JSON.stringify({
        session_id: sessionId,
        client_event_id: buildClientEventId(),
      }),
    }
  );
}

