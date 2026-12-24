import { apiRequest } from './client';

export interface CopilotHistoryMessage {
  role: 'user' | 'assistant';
  content: string;
}

export interface CopilotStatusResponse {
  enabled: boolean;
  mode: 'llm' | 'data_grounded';
  llm_configured: boolean;
  provider: string | null;
  model: string | null;
}

export interface CopilotChatRequest {
  message: string;
  location_name?: string | null;
  location_id?: number | null;
  latitude?: number | null;
  longitude?: number | null;
  history?: CopilotHistoryMessage[];
}

export interface CopilotChatResponse {
  success: boolean;
  reply: string;
  mode: 'llm' | 'data_grounded' | 'guardrail';
  provider: string | null;
  model: string | null;
  tools_used: string[];
  location: {
    name?: string | null;
    city?: string | null;
    state?: string | null;
    country?: string | null;
    latitude?: number | null;
    longitude?: number | null;
  } | null;
  context_summary: {
    aqi?: number | null;
    category?: string | null;
    pm25?: number | null;
    pm10?: number | null;
    data_quality_status?: string | null;
    min_forecast_aqi?: number | null;
    max_forecast_aqi?: number | null;
    stations_found?: number | null;
  };
  notices: string[];
  suggested_followups: string[];
}

export const copilotApi = {
  getStatus: (signal?: AbortSignal) =>
    apiRequest<CopilotStatusResponse>('/api/v1/copilot/status', { signal }),

  chat: (payload: CopilotChatRequest, signal?: AbortSignal) =>
    apiRequest<CopilotChatResponse>('/api/v1/copilot/chat', {
      method: 'POST',
      body: payload,
      timeoutMs: 30000,
      signal,
    }),
};
