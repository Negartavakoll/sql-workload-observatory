import {
  AlertTriangle,
  Construction,
  Database,
  FolderTree,
  Lock,
  RefreshCw,
  Search,
  Server,
  Table2,
} from "lucide-react";
import { rndbIntegration } from "../api/rndb";
import { PageHeader } from "../components/PageHeader";
import { SectionCard } from "../components/SectionCard";

export function RndbExplorerPage() {
  const endpointRows = [
    { label: "Metadata endpoint", value: rndbIntegration.metadataEndpoint },
    { label: "Records endpoint", value: rndbIntegration.recordsEndpoint },
  ];

  return (
    <div className="page-stack">
      <PageHeader
        eyebrow="Database browser"
        title="RNDB Explorer"
        description="A schema-driven browser shell ready for real metadata and record endpoints. No database data is fabricated."
      />

      <SectionCard className="pending-banner">
        <div className="pending-icon" aria-hidden="true">
          <Construction size={28} />
        </div>
        <div className="pending-copy">
          <span className="pending-kicker">Database integration pending</span>
          <h2>No RNDB metadata or record API is available yet</h2>
          <p>
            The current Spring Boot backend exposes experiment discovery, reports, manifests, and
            live snapshots. It has no confirmed endpoint for database schemas, tables, columns, or
            records. This screen deliberately makes no request and shows no sample rows.
          </p>
        </div>
      </SectionCard>

      <div className="rndb-layout">
        <SectionCard
          title="Schema"
          description="Schemas, tables, and columns will appear here."
          className="schema-panel"
          actions={<FolderTree size={17} className="muted-icon" />}
        >
          <label className="search-field search-field-disabled">
            <Search size={16} />
            <input type="search" placeholder="Search tables and columns" disabled />
          </label>
          <div className="schema-placeholder" aria-disabled="true">
            <div className="skeleton-line wide" />
            <div className="skeleton-line" />
            <div className="skeleton-line short" />
            <p>
              <Lock size={14} />
              Waiting for a confirmed metadata contract
            </p>
          </div>
          <button className="button button-secondary full-width" type="button" disabled>
            <RefreshCw size={15} />
            Refresh schema
          </button>
        </SectionCard>

        <SectionCard
          title="Records"
          description="Read-only table preview with paging and filters."
          className="records-panel"
          actions={<Table2 size={17} className="muted-icon" />}
        >
          <div className="records-placeholder">
            <Database size={34} />
            <strong>No table selected</strong>
            <p>
              Select a table after the backend publishes metadata and record endpoints. The browser
              will render columns from the schema instead of hard-coded fields.
            </p>
            <button className="button button-primary" type="button" disabled>
              Load rows
            </button>
          </div>
        </SectionCard>
      </div>

      <div className="two-column-grid">
        <SectionCard
          title="Integration status"
          description="Configuration is read from Vite environment variables. Set values are displayed but never called."
          actions={<Server size={17} className="muted-icon" />}
        >
          <dl className="meta-grid">
            {endpointRows.map((row) => (
              <div key={row.label}>
                <dt>{row.label}</dt>
                <dd className={row.value ? "mono" : "muted"}>{row.value || "Not configured"}</dd>
              </div>
            ))}
          </dl>
          <p className="inline-note">
            <AlertTriangle size={15} />
            {rndbIntegration.isConfigured
              ? "Endpoints are configured, but the response contract is not confirmed. The UI will not call them until it is."
              : "No endpoints are configured. The explorer remains in its pending state."}
          </p>
          <p className="footnote">
            Environment keys: <code>VITE_RNDB_METADATA_ENDPOINT</code> and{" "}
            <code>VITE_RNDB_RECORDS_ENDPOINT</code>.
          </p>
        </SectionCard>

        <SectionCard
          title="Required backend contract"
          description="The browser shell is schema-driven; these responses must exist before records can load."
        >
          <ul className="contract-list">
            <li>
              <Database size={16} />
              Schemas, tables, views, and column metadata with types and nullability.
            </li>
            <li>
              <Table2 size={16} />
              A read-only record query with paging, sorting, and safe filters.
            </li>
            <li>
              <Lock size={16} />
              Identifier validation and a read-only database account.
            </li>
            <li>
              <Server size={16} />
              Explicit error codes for unavailable metadata, missing tables, and query failures.
            </li>
          </ul>
        </SectionCard>
      </div>
    </div>
  );
}
