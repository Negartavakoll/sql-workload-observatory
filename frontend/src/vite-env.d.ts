/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_API_BASE_URL?: string;
  readonly VITE_API_PROXY_TARGET?: string;
  readonly VITE_RNDB_METADATA_ENDPOINT?: string;
  readonly VITE_RNDB_RECORDS_ENDPOINT?: string;
}

