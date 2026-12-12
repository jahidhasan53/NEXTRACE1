import { apiRequest } from './apiClient';
import type { PaginatedResponse, TestingSessionItem } from '@/types/permission';

export interface AuthUser {
  id: string;
  username: string;
  email: string;
  full_name: string | null;
  status: string;
  is_active: boolean;
  is_verified: boolean;
  roles: string[];
  last_login_at: string | null;
  created_at: string;
  updated_at?: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
  user: AuthUser;
}

export interface SystemInfo {
  app_name: string;
  version: string;
  environment: string;
  api_prefix: string;
  data_retention_days: number;
  consent_policy: string;
}

export interface AuditLogItem {
  id: string;
  actor_user_id: string | null;
  actor_username_snapshot: string | null;
  event_type: string;
  resource_type: string;
  resource_id: string | null;
  action: string;
  outcome: 'success' | 'failure' | 'denied';
  ip_address: string | null;
  request_id: string | null;
  details: Record<string, unknown> | null;
  created_at: string;
}

export interface SecurityEventItem {
  id: string;
  user_id: string | null;
  session_id: string | null;
  category: string;
  severity: 'low' | 'medium' | 'high' | 'critical';
  status: 'open' | 'investigating' | 'resolved' | 'dismissed';
  title: string;
  description: string;
  source_ip: string | null;
  details: Record<string, unknown> | null;
  detected_at: string;
  resolved_at: string | null;
}

export interface SummaryReport {
  scope: string;
  sessions: {
    total_sessions: number;
    by_status: Record<string, number>;
    by_scope: Record<string, number>;
    average_duration_seconds: number | null;
  };
  permissions: {
    total_events: number;
    by_permission_type: Record<string, number>;
    by_event_type: Record<string, number>;
  };
  security: {
    total_security_events: number;
    open_security_events: number;
    by_severity: Record<string, number>;
    by_status: Record<string, number>;
    by_category: Record<string, number>;
    total_audit_events: number;
    audit_by_outcome: Record<string, number>;
  } | null;
}

export const authApi = {
  register: (payload: {
    username: string;
    email: string;
    password: string;
    full_name?: string;
  }) =>
    apiRequest<AuthUser>('/auth/register', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  login: (payload: { identifier: string; password: string }) =>
    apiRequest<TokenResponse>('/auth/login', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  refresh: () =>
    apiRequest<TokenResponse>('/auth/refresh', {
      method: 'POST',
    }),

  logout: (allSessions = false) =>
    apiRequest<{ message: string }>('/auth/logout', {
      method: 'POST',
      body: JSON.stringify({ all_sessions: allSessions }),
    }),

  me: () => apiRequest<AuthUser>('/auth/me'),

  changePassword: (payload: { current_password: string; new_password: string }) =>
    apiRequest<{ message: string }>('/auth/change-password', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
};

export const systemApi = {
  info: () => apiRequest<SystemInfo>('/system/info'),
};

export const sessionsApi = {
  list: (params: {
    page?: number;
    page_size?: number;
    status?: string;
    search?: string;
  } = {}) => {
    const q = new URLSearchParams();
    q.set('page', String(params.page ?? 1));
    q.set('page_size', String(params.page_size ?? 10));
    if (params.status) q.set('status', params.status);
    if (params.search) q.set('search', params.search);
    return apiRequest<PaginatedResponse<TestingSessionItem>>(`/sessions/?${q.toString()}`);
  },

  create: (payload: {
    name: string;
    description?: string;
    session_type: string;
    consent_confirmed: boolean;
    duration_minutes?: number;
    auto_start?: boolean;
  }) =>
    apiRequest<TestingSessionItem>('/sessions/', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  start: (id: string) =>
    apiRequest<TestingSessionItem>(`/sessions/${encodeURIComponent(id)}/start`, {
      method: 'POST',
    }),

  end: (id: string) =>
    apiRequest<TestingSessionItem>(`/sessions/${encodeURIComponent(id)}/end`, {
      method: 'POST',
    }),

  cancel: (id: string) =>
    apiRequest<TestingSessionItem>(`/sessions/${encodeURIComponent(id)}`, {
      method: 'PATCH',
      body: JSON.stringify({ status: 'CANCELLED' }),
    }),

  remove: (id: string) =>
    apiRequest<{ message: string }>(`/sessions/${encodeURIComponent(id)}`, {
      method: 'DELETE',
    }),
};

export const usersApi = {
  updateMe: (payload: { full_name?: string | null; username?: string }) =>
    apiRequest<AuthUser>('/users/me', {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),

  requestEmailChange: (payload: { new_email: string; current_password: string }) =>
    apiRequest<{ message: string }>('/users/me/change-email', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  list: (params: { page?: number; page_size?: number; search?: string; status?: string } = {}) => {
    const q = new URLSearchParams();
    q.set('page', String(params.page ?? 1));
    q.set('page_size', String(params.page_size ?? 15));
    if (params.search) q.set('search', params.search);
    if (params.status) q.set('status', params.status);
    return apiRequest<PaginatedResponse<AuthUser>>(`/users/?${q.toString()}`);
  },

  activate: (userId: string) =>
    apiRequest<AuthUser>(`/users/${encodeURIComponent(userId)}/activate`, {
      method: 'POST',
    }),

  deactivate: (userId: string) =>
    apiRequest<AuthUser>(`/users/${encodeURIComponent(userId)}/deactivate`, {
      method: 'POST',
    }),

  revokeSessions: (userId: string) =>
    apiRequest<{ message: string }>(`/users/${encodeURIComponent(userId)}/revoke-sessions`, {
      method: 'POST',
    }),

  assignRole: (userId: string, roleName: 'ADMIN' | 'USER') =>
    apiRequest<AuthUser>(`/users/${encodeURIComponent(userId)}/roles`, {
      method: 'POST',
      body: JSON.stringify({ role_name: roleName }),
    }),

  removeRole: (userId: string, roleName: 'ADMIN' | 'USER') =>
    apiRequest<AuthUser>(`/users/${encodeURIComponent(userId)}/roles/${roleName}`, {
      method: 'DELETE',
    }),
};

export const auditApi = {
  list: (params: { page?: number; page_size?: number; outcome?: string; search?: string } = {}) => {
    const q = new URLSearchParams();
    q.set('page', String(params.page ?? 1));
    q.set('page_size', String(params.page_size ?? 15));
    if (params.outcome) q.set('outcome', params.outcome);
    if (params.search) q.set('search', params.search);
    return apiRequest<PaginatedResponse<AuditLogItem>>(`/audit/?${q.toString()}`);
  },
};

export const securityApi = {
  list: (params: { page?: number; page_size?: number; status?: string; severity?: string } = {}) => {
    const q = new URLSearchParams();
    q.set('page', String(params.page ?? 1));
    q.set('page_size', String(params.page_size ?? 15));
    if (params.status) q.set('status', params.status);
    if (params.severity) q.set('severity', params.severity);
    return apiRequest<PaginatedResponse<SecurityEventItem>>(`/security/events?${q.toString()}`);
  },

  updateStatus: (
    eventId: string,
    payload: { status: 'open' | 'investigating' | 'resolved' | 'dismissed'; resolution_note?: string }
  ) =>
    apiRequest<SecurityEventItem>(`/security/events/${encodeURIComponent(eventId)}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),
};

export const reportsApi = {
  summary: () => apiRequest<SummaryReport>('/reports/summary'),
};

