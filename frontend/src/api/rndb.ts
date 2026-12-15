const metadataEndpoint = import.meta.env.VITE_RNDB_METADATA_ENDPOINT?.trim() ?? "";
const recordsEndpoint = import.meta.env.VITE_RNDB_RECORDS_ENDPOINT?.trim() ?? "";

export const rndbIntegration = {
  metadataEndpoint,
  recordsEndpoint,
  isConfigured: Boolean(metadataEndpoint || recordsEndpoint),
};
