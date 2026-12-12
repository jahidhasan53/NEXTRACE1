import { useCallback, useEffect, useRef, useState } from 'react';

import {
  buildClientEventId,
  recordSessionPermissionEvent,
} from '@/services/permissionService';
import type {
  CameraUiState,
  PermissionEventMetadata,
  PermissionEventType,
} from '@/types/permission';

interface UseCameraPermissionTestOptions {
  sessionId: string | null;
  isAuthenticated: boolean;
  onEventRecorded?: () => void;
}

export function useCameraPermissionTest({
  sessionId,
  isAuthenticated,
  onEventRecorded,
}: UseCameraPermissionTestOptions) {
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const permissionStatusRef = useRef<PermissionStatus | null>(null);

  const [status, setStatus] = useState<CameraUiState>('idle');
  const [statusMessage, setStatusMessage] = useState<string>(
    'Camera inactive. Confirm consent and click Start Camera to test browser MediaDevices permission.'
  );
  const [backendWarning, setBackendWarning] = useState<string | null>(null);
  const [isStreamActive, setIsStreamActive] = useState(false);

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
          permission_type: 'CAMERA',
          event_type: eventType,
          consent_given: true,
          user_initiated: true,
          client_event_id: buildClientEventId(),
          event_metadata: {
            ...metadata,
            browser_api: 'MediaDevices',
            media_storage_policy: 'never_captured_or_uploaded',
          },
        });
        setBackendWarning(null);
        onEventRecorded?.();
      } catch (err) {
        setBackendWarning(
          err instanceof Error
            ? `Backend event sync warning: ${err.message}`
            : 'Unable to record camera permission event to backend.'
        );
      }
    },
    [isAuthenticated, onEventRecorded, sessionId]
  );

  const releaseAllMediaTracks = useCallback(() => {
    if (streamRef.current) {
      for (const track of streamRef.current.getTracks()) {
        track.onended = null;
        track.stop();
      }
      streamRef.current = null;
    }
    if (videoRef.current) {
      videoRef.current.srcObject = null;
    }
    setIsStreamActive(false);
  }, []);

  const stopCamera = useCallback(
    async (reason: 'user_stopped' | 'unmount' = 'user_stopped') => {
      const hadActiveStream = streamRef.current !== null;
      releaseAllMediaTracks();

      if (reason === 'user_stopped') {
        setStatus('stopped');
        setStatusMessage(
          'Camera stopped and all active MediaStream tracks were released.'
        );
        if (hadActiveStream) {
          await emitBackendEvent('STOPPED', {
            track_stopped: true,
            permission_state: 'stopped',
            reason: 'user_clicked_stop',
          });
        }
      }
    },
    [emitBackendEvent, releaseAllMediaTracks]
  );

  const startCamera = useCallback(
    async (consentConfirmed: boolean) => {
      if (!consentConfirmed) {
        setStatus('error');
        setStatusMessage(
          'Please check the explicit consent confirmation box before testing camera permission.'
        );
        return;
      }

      if (
        typeof navigator === 'undefined' ||
        !navigator.mediaDevices ||
        typeof navigator.mediaDevices.getUserMedia !== 'function'
      ) {
        setStatus('unavailable');
        setStatusMessage(
          'Browser MediaDevices API is unavailable in this browser or insecure context (HTTPS/localhost required).'
        );
        await emitBackendEvent('UNAVAILABLE', {
          permission_state: 'unavailable',
          error_name: 'MediaDevicesUnavailable',
        });
        return;
      }

      releaseAllMediaTracks();
      setStatus('requesting');
      setStatusMessage(
        'Waiting for your response to the browser camera permission prompt...'
      );
      await emitBackendEvent('REQUESTED', {
        permission_state: 'prompt',
      });

      try {
        const stream = await navigator.mediaDevices.getUserMedia({
          video: { facingMode: 'user' },
          audio: false,
        });

        streamRef.current = stream;
        if (videoRef.current) {
          videoRef.current.srcObject = stream;
        }
        setIsStreamActive(true);
        setStatus('granted');
        setStatusMessage(
          'Camera permission granted. Live preview is active locally in your browser; no images are captured or uploaded.'
        );

        const videoTracks = stream.getVideoTracks();
        for (const track of videoTracks) {
          track.onended = () => {
            releaseAllMediaTracks();
            setStatus('revoked');
            setStatusMessage(
              'Camera stream ended or browser permission was revoked.'
            );
            void emitBackendEvent('REVOKED', {
              track_stopped: true,
              permission_state: 'revoked',
              reason: 'media_track_ended',
            });
          };
        }

        await emitBackendEvent('GRANTED', {
          permission_state: 'granted',
          device_count: videoTracks.length,
          facing_mode: 'user',
        });
      } catch (err) {
        releaseAllMediaTracks();
        const errorName = err instanceof Error ? err.name : 'UnknownError';

        if (errorName === 'NotAllowedError' || errorName === 'PermissionDeniedError') {
          setStatus('denied');
          setStatusMessage(
            'Camera permission was denied in your browser. You can review browser site settings if you wish to retry.'
          );
          await emitBackendEvent('DENIED', {
            permission_state: 'denied',
            error_name: errorName,
          });
        } else if (errorName === 'AbortError') {
          setStatus('dismissed');
          setStatusMessage(
            'Camera permission prompt was dismissed or interrupted before completion.'
          );
          await emitBackendEvent('DISMISSED', {
            permission_state: 'dismissed',
            error_name: errorName,
          });
        } else if (
          errorName === 'NotFoundError' ||
          errorName === 'DevicesNotFoundError' ||
          errorName === 'NotReadableError' ||
          errorName === 'OverconstrainedError'
        ) {
          setStatus('unavailable');
          setStatusMessage(
            'No accessible camera device was found or the camera is currently in use by another application.'
          );
          await emitBackendEvent('UNAVAILABLE', {
            permission_state: 'unavailable',
            error_name: errorName,
          });
        } else {
          setStatus('error');
          setStatusMessage(
            'An unexpected browser error occurred while requesting camera permission.'
          );
          await emitBackendEvent('ERROR', {
            permission_state: 'error',
            error_name: errorName,
          });
        }
      }
    },
    [emitBackendEvent, releaseAllMediaTracks]
  );

  // Monitor Permissions API revocation when supported while stream is active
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
      .query({ name: 'camera' as PermissionName })
      .then((permStatus) => {
        if (!active) {
          return;
        }
        permissionStatusRef.current = permStatus;
        permStatus.onchange = () => {
          if (permStatus.state === 'denied' && streamRef.current !== null) {
            releaseAllMediaTracks();
            setStatus('revoked');
            setStatusMessage('Camera permission was revoked in browser settings.');
            void emitBackendEvent('REVOKED', {
              track_stopped: true,
              permission_state: 'revoked',
              reason: 'browser_permission_changed',
            });
          }
        };
      })
      .catch(() => {
        // Ignore browsers where camera PermissionName query is unsupported
      });

    return () => {
      active = false;
      if (permissionStatusRef.current) {
        permissionStatusRef.current.onchange = null;
      }
    };
  }, [emitBackendEvent, releaseAllMediaTracks]);

  // Always stop active media tracks when user leaves the workflow/unmounts
  useEffect(() => {
    return () => {
      releaseAllMediaTracks();
    };
  }, [releaseAllMediaTracks]);

  return {
    videoRef,
    status,
    statusMessage,
    backendWarning,
    isStreamActive,
    startCamera,
    stopCamera,
  };
}

