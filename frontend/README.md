# DB Workload Analyzer Frontend

React 19 + TypeScript + Vite dashboard for the Spring Boot workload analyzer API.

## Development

Run npm install, then npm run dev. The dev server listens on port 5173 and proxies /api to the backend (default http://localhost:8080).
Copy .env.example to .env to override VITE_API_PROXY_TARGET or VITE_API_BASE_URL.

## Scripts

- npm run dev: Vite dev server with the /api proxy
- npm run build: TypeScript project build plus production bundle
- npm run preview: serve the production bundle on port 4173
- npm run typecheck: TypeScript only
- npm test: Vitest

## Routes

- / and /live and /live/:experimentId
- /experiments and /experiments/:experimentId
- /compare and /rndb

## API integration

All experiment endpoints are read-only and match the Spring Boot controllers:

- GET /api/experiments
- GET /api/experiments/{id}/status
- GET /api/experiments/{id}/manifest
- GET /api/experiments/{id}/summary
- GET /api/experiments/{id}/windows
- GET /api/experiments/{id}/requests
- GET /api/experiments/{id}/live (SSE, event name snapshot)

VITE_RNDB_METADATA_ENDPOINT and VITE_RNDB_RECORDS_ENDPOINT are reserved for the future RNDB contract.
The explorer does not call them until the response schema is confirmed.
