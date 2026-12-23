export interface UnavailableFeatureSpec {
  id: 'exposure' | 'household' | 'impact' | 'copilot';
  title: string;
  subtitle: string;
  backendEndpointFile: string;
  expectedRoutePrefix: string;
  relatedBackendModules: string[];
  description: string;
}

export const UNAVAILABLE_FEATURES: Record<UnavailableFeatureSpec['id'], UnavailableFeatureSpec> = {
  exposure: {
    id: 'exposure',
    title: 'Personal Exposure Analysis',
    subtitle: 'Backend endpoint not yet mounted',
    backendEndpointFile: 'backend/app/api/v1/endpoints/exposure.py (0 bytes)',
    expectedRoutePrefix: '/api/v1/exposure',
    relatedBackendModules: [
      'backend/app/engines/exposure.py (domain math engine exists)',
      'backend/app/models/exposure.py (0 bytes)',
      'backend/app/schemas/exposure.py (0 bytes)',
    ],
    description:
      'Although the pure mathematical dose engine exists in backend/app/engines/exposure.py, the HTTP router, Pydantic schemas, and PostgreSQL exposure persistence tables are currently empty placeholders. Per AIRZA integrity rules, this page does not fabricate API responses or compute backend-owned exposure metrics locally.',
  },
  household: {
    id: 'household',
    title: 'Household Intelligence',
    subtitle: 'Backend endpoint not yet mounted',
    backendEndpointFile: 'backend/app/api/v1/endpoints/household.py (0 bytes)',
    expectedRoutePrefix: '/api/v1/household',
    relatedBackendModules: [
      'backend/app/models/household.py (ORM table exists)',
      'backend/app/api/v1/endpoints/household.py (0 bytes)',
    ],
    description:
      'The PostgreSQL households table is defined, but CRUD endpoints and household vulnerability aggregation routes are not implemented in FastAPI yet.',
  },
  impact: {
    id: 'impact',
    title: 'Personal Impact Tracker',
    subtitle: 'Backend endpoint not yet mounted',
    backendEndpointFile: 'backend/app/api/v1/endpoints/impact.py (0 bytes)',
    expectedRoutePrefix: '/api/v1/impact',
    relatedBackendModules: [
      'backend/app/engines/impact.py (domain reduction engine exists)',
      'backend/app/decision/what_if.py (0 bytes)',
    ],
    description:
      'The HTTP API for cumulative exposure reduction tracking and what-if simulation is not yet implemented on the FastAPI backend.',
  },
  copilot: {
    id: 'copilot',
    title: 'AIRZA Copilot',
    subtitle: 'LLM & Copilot endpoints not yet implemented',
    backendEndpointFile: 'backend/app/api/v1/endpoints/copilot.py (0 bytes)',
    expectedRoutePrefix: '/api/v1/copilot',
    relatedBackendModules: [
      'backend/app/llm/client.py (0 bytes)',
      'backend/app/llm/copilot.py (0 bytes)',
      'backend/app/llm/guardrails.py (0 bytes)',
      'backend/app/llm/prompts.py (0 bytes)',
      'backend/app/llm/tools.py (0 bytes)',
    ],
    description:
      'The conversational AI backend (app/llm/* and /api/v1/copilot) is currently an unimplemented placeholder. AIRZA never generates fake AI responses in the browser.',
  },
};
