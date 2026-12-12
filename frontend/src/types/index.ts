export * from './permission';

export interface ApiHealthResponse {
  status: string;
  service: string;
  version: string;
}
