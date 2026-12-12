import { useCallback, useEffect, useRef, useState } from 'react';

import {
  buildClientEventId,
  clearLocationPermissionMetadata,
  recordSessionPermissionEvent,
} from '@/services/permissionService';
import type {
  LocationUiState,
  PermissionEventMetadata,
  PermissionEventType,
} from '@/types/permission';

interface UseLocationPermissionTestOptions {
  sessionId: string | null;
  isAuthenticated: boolean;
  onEventRecorded?: () => void;
}

export function useLocationPermissionTest({
  sessionId,
  isAuthenticated,
  onEventRecorded,
}: UseLocationPermissionTestOptions) {
  const permissionStatusRef = useRef<PermissionStatus | null>(null);

  const [status, setStatus] = useState<LocationUiState>('idle');
  const [statusMessage, setStatusMessage] = useState<string>(
    'GPS permission not requested. Confirm consent and click Request GPS Permission for a single-shot browser check.'
  );
  const [backendWarning, setBackendWarning] = useState<string | null>(null);
  const [lastCheckedAt, setLastCheckedAt] = useState<string | null>(null);

  const emitBackendEvent = useCallback(
    async (
      eventType: PermissionEventType,
      metadata: PermissionEventMetadata
    ) => {
      if (!isAuthenticated || !sessionId) {
        return;
      }
      try {
        await recordSessionPermissionEvent(sessionId, {
          permission_type: 'GPS',
          event_type: eventType,
          consent_given: true,
          user_initiated: true,
          client_event_id: buildClientEventId(),
          event_metadata: {
            ...metadata,
            browser_api: 'Geolocation',
            coordinate_storage_policy: 'omitted_by_default',
          },
        });
        setBackendWarning(null);
        onEventRecorded?.();
      } catch (err) {
        setBackendWarning(
          err instanceof Error
            ? `Backend event sync warning: ${err.message}`
            : 'Unable to record GPS permission event to backend.'
        );
      }
    },
    [isAuthenticated, onEventRecorded, sessionId]
  );

  const requestLocationPermission = useCallback(
    async (consentConfirmed: boolean) => {
      if (!consentConfirmed) {
        setStatus('error');
        setStatusMessage(
          'Please check the explicit consent confirmation box before testing GPS permission.'
        );
        return;
      }

      if (
        typeof navigator === 'undefined' ||
        !navigator.geolocation ||
        typeof navigator.geolocation.getCurrentPosition !== 'function'
      ) {
        setStatus('unavailable');
        setStatusMessage(
          'Browser Geolocation API is unavailable in this browser or context.'
        );
        await emitBackendEvent('UNAVAILABLE', {
          permission_state: 'unavailable',
          error_name: 'GeolocationUnavailable',
        });
        return;
      }

      setStatus('requesting');
      setStatusMessage(
        'Waiting for your response to the browser location permission prompt...'
      );
      await emitBackendEvent('REQUESTED', {
        permission_state: 'prompt',
        high_accuracy_requested: false,
        timeout_ms: 10000,
      });

      // Single-shot permission check only (never watchPosition / continuous tracking).
      navigator.geolocation.getCurrentPosition(
        () => {
          // Intentionally discard exact coordinates; never transmit latitude/longitude to backend.
          const checkedAt = new Date().toISOString();
          setLastCheckedAt(checkedAt);
          setStatus('granted');
          setStatusMessage(
            'Geolocation permission granted via single-shot prompt. Exact coordinates were discarded and not transmitted to the backend.'
          );
          void emitBackendEvent('GRANTED', {
            permission_state: 'granted',
            high_accuracy_requested: false,
          });
        },
        (geoError) => {
          if (geoError.code === 1) {
            setStatus('denied');
            setStatusMessage(
              'Geolocation permission was denied by the user or browser policy.'
            );
            void emitBackendEvent('DENIED', {
              permission_state: 'denied',
              error_code: geoError.code,
            });
          } else if (geoError.code === 2) {
            setStatus('unavailable');
            setStatusMessage(
              'Location provider is currently unavailable on this device.'
            );
            void emitBackendEvent('UNAVAILABLE', {
              permission_state: 'unavailable',
              error_code: geoError.code,
            });
          } else if (geoError.code === 3) {
            setStatus('timeout');
            setStatusMessage(
              'Geolocation permission check timed out before a response completed.'
            );
            void emitBackendEvent('TIMEOUT', {
              permission_state: 'timeout',
              error_code: geoError.code,
              timeout_ms: 10000,
            });
          } else {
            setStatus('error');
            setStatusMessage(
              'An unexpected error occurred while testing Geolocation permission.'
            );
            void emitBackendEvent('ERROR', {
              permission_state: 'error',
              error_code: geoError.code,
            });
          }
        },
        {
          enableHighAccuracy: false,
          timeout: 10000,
          maximumAge: 0,
        }
      );
    },
    [emitBackendEvent]
  );

  const clearLocationState = useCallback(async () => {
    setLastCheckedAt(null);
    setStatus('cleared');
    setStatusMessage(
      'Local GPS test status and any backend test metadata have been cleared.'
    );
    if (isAuthenticated && sessionId) {
      try {
        await clearLocationPermissionMetadata(sessionId);
        setBackendWarning(null);
        onEventRecorded?.();
      } catch (err) {
        setBackendWarning(
          err instanceof Error
            ? `Unable to clear backend metadata: ${err.message}`
            : 'Unable to clear backend GPS metadata.'
        );
      }
    }
  }, [isAuthenticated, onEventRecorded, sessionId]);

  useEffect(() => {
    let active = true;
    if (
      typeof navigator === 'undefined' ||
      !navigator.permissions ||
      typeof navigator.permissions.query !== 'function'
    ) {
      return undefined;
    }

    navigator.permissions
      .query({ name: 'geolocation' })
      .then((permStatus) => {
        if (!active) {
          return;
        }
        permissionStatusRef.current = permStatus;
        permStatus.onchange = () => {
          if (permStatus.state === 'denied') {
            setStatus('revoked');
            setStatusMessage(
              'Geolocation permission was revoked in browser site settings.'
            );
            void emitBackendEvent('REVOKED', {
              permission_state: 'revoked',
              reason: 'browser_permission_changed',
            });
          }
        };
      })
      .catch(() => {
        // Ignore browsers without Permissions API support
      });

    return () => {
      active = false;
      if (permissionStatusRef.current) {
        permissionStatusRef.current.onchange = null;
      }
    };
  }, [emitBackendEvent]);

  return {
    status,
    statusMessage,
    backendWarning,
    lastCheckedAt,
    requestLocationPermission,
    clearLocationState,
  };
}

