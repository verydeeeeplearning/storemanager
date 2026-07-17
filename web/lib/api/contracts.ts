// Stable application-facing re-exports from the generated FastAPI contract.
// Add aliases incrementally as BFF routes replace handwritten DTOs.

import type { components } from './generated';

export {
  API_OPERATIONS,
  OPENAPI_PATH_COUNT,
  OPENAPI_SCHEMA_COUNT,
  OPENAPI_SHA256,
  OPENAPI_VERSION,
} from './generated';
export type { ApiMethod, ApiPath, SchemaName, components } from './generated';

export type BriefingDTO = components['schemas']['BriefingDTO'];
export type ManagerCaseDTO = components['schemas']['CaseDetailDTO'];
export type OperationSessionDTO = components['schemas']['OperationSessionFeatureEnvelopeDTO'];
export type ScheduleDTO = components['schemas']['ScheduleDetailEnvelopeDTO'];
export type MarginDTO = components['schemas']['MarginFeatureEnvelopeDTO'];
export type GrantDossierDTO = components['schemas']['GrantDossierFeatureEnvelopeDTO'];
export type CustomerCaseDTO = components['schemas']['CustomerCaseDTO'];
export type IncidentDTO = components['schemas']['IncidentDTO'];
export type CampaignOpportunityDTO = components['schemas']['CampaignOpportunityFeatureEnvelopeDTO'];
