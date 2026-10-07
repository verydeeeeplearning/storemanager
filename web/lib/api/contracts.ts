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
