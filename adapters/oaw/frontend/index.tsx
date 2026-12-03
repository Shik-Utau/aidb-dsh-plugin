import { useCallback, useEffect, useState } from "react";
import type { FrontendPlugin, PluginViewProps } from "@oaw/plugin-api";
import "./style.css";

type AidbStatus = {
  status: "ready" | "needs_configuration";
  session_id: string;
  workspace: string;
  python?: string | null;
  python_executable: boolean;
  core_available: boolean;
  default_config_path?: string | null;
  binding?: {
    binding_id?: string;
    config_path?: string;
    read_only?: boolean;
  } | null;
};

type QueryRecord = {
  record_id?: string;
  formula?: string;
  domain?: string;
  functional?: string;
  calculation_type?: string;
  e_0_energy?: number;
  [key: string]: unknown;
};

type QueryResult = {
  status: string;
  outcome?: string;
  message?: string;
  repair?: string;
  result_id?: string;
  binding_id?: string;
  total?: number;
  records?: QueryRecord[];
};

const errorText = (err: unknown) => (err instanceof Error ? err.message : String(err));

function Preview({ host, card }: PluginViewProps) {
  const [status, setStatus] = useState<AidbStatus>();
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    host
      .resourceAction("status", {})
      .then((value) => {
        if (active) setStatus(value as AidbStatus);
      })
      .catch((reason) => {
        if (active) setError(errorText(reason));
      });
    return () => {
      active = false;
    };
  }, [host, card.id, card.config]);

  return (
    <div className="aidb-preview">
      <span className="aidb-badge">AIDB · Materials</span>
      {error ? (
        <p role="alert" title={error}>
          Unavailable
        </p>
      ) : !status ? (
        <p role="status">Loading…</p>
      ) : (
        <>
          <strong>{status.status === "ready" ? "Ready" : "Setup required"}</strong>
          <p>
            {status.binding?.config_path
              ? status.binding.config_path
              : status.default_config_path || "No database bound"}
          </p>
        </>
      )}
    </div>
  );
}

export function AidbWorkspace({ host, card }: PluginViewProps) {
  const [status, setStatus] = useState<AidbStatus>();
  const [tab, setTab] = useState<"query" | "config">("query");
  const [pythonPath, setPythonPath] = useState(String(card.config.python ?? ""));
  const [defaultConfigPath, setDefaultConfigPath] = useState(
    String(card.config.default_config_path ?? ""),
  );
  const [workspaceRoot, setWorkspaceRoot] = useState(String(card.config.workspace_root ?? ""));
  const [bindPath, setBindPath] = useState(String(card.config.default_config_path ?? ""));
  const [conditionsJson, setConditionsJson] = useState('{\n  "limit": 20\n}');
  const [queryResult, setQueryResult] = useState<QueryResult>();
  const [detail, setDetail] = useState<Record<string, unknown>>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const refresh = useCallback(async () => {
    const value = (await host.resourceAction("status", {})) as AidbStatus;
    setStatus(value);
    return value;
  }, [host]);

  useEffect(() => {
    setPythonPath(String(card.config.python ?? ""));
    setDefaultConfigPath(String(card.config.default_config_path ?? ""));
    setWorkspaceRoot(String(card.config.workspace_root ?? ""));
    void refresh().catch((reason) => setError(errorText(reason)));
  }, [card.id, card.config, refresh]);

  async function saveConfig() {
    setBusy(true);
    setError("");
    try {
      await host.updateConfig({
        python: pythonPath.trim(),
        default_config_path: defaultConfigPath.trim(),
        workspace_root: workspaceRoot.trim(),
      });
      await refresh();
    } catch (reason) {
      setError(errorText(reason));
    } finally {
      setBusy(false);
    }
  }

  async function bindDatabase() {
    if (!bindPath.trim()) return;
    setBusy(true);
    setError("");
    try {
      const result = (await host.resourceAction("bind", {
        config_path: bindPath.trim(),
      })) as QueryResult;
      if (result.status !== "bound") {
        setError(result.message || `Bind returned: ${result.status}`);
      }
      await refresh();
    } catch (reason) {
      setError(errorText(reason));
    } finally {
      setBusy(false);
    }
  }

  async function runQuery() {
    setBusy(true);
    setError("");
    setDetail(undefined);
    try {
      const conditions = JSON.parse(conditionsJson);
      if (!conditions || typeof conditions !== "object" || Array.isArray(conditions)) {
        throw new Error("Conditions must be a JSON object.");
      }
      const result = (await host.resourceAction("query", {
        conditions,
        deduplicate: true,
      })) as QueryResult;
      setQueryResult(result);
      if (result.status !== "complete" && result.message) {
        setError(result.repair ? `${result.message} (${result.repair})` : result.message);
      }
    } catch (reason) {
      setError(errorText(reason));
    } finally {
      setBusy(false);
    }
  }

  async function inspectRecord(recordId: string) {
    setBusy(true);
    setError("");
    try {
      const value = (await host.resourceAction("detail", {
        record_id: recordId,
        ...(queryResult?.result_id ? { result_id: queryResult.result_id } : {}),
      })) as Record<string, unknown>;
      setDetail(value);
    } catch (reason) {
      setError(errorText(reason));
    } finally {
      setBusy(false);
    }
  }

  const records = queryResult?.records ?? [];

  return (
    <div className="aidb-app">
      <div className="aidb-toolbar">
        <span className="aidb-badge">
          {status?.status === "ready" ? "AIDB · Ready" : "AIDB · Needs setup"}
        </span>
        <div className="aidb-tabs" role="tablist">
          <button
            type="button"
            role="tab"
            aria-selected={tab === "query"}
            onClick={() => setTab("query")}
          >
            Query
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={tab === "config"}
            onClick={() => setTab("config")}
          >
            Runtime
          </button>
        </div>
        <button type="button" onClick={() => void refresh()} disabled={busy}>
          Refresh
        </button>
      </div>

      {error && (
        <p className="aidb-error" role="alert">
          {error}
        </p>
      )}

      {tab === "config" ? (
        <div className="aidb-panel">
          <label className="aidb-field">
            <span>Python 3.12 interpreter</span>
            <input
              type="text"
              value={pythonPath}
              placeholder="/opt/aidb-science/bin/python"
              onChange={(e) => setPythonPath(e.target.value)}
            />
          </label>
          <label className="aidb-field">
            <span>Default AIDB YAML config</span>
            <input
              type="text"
              value={defaultConfigPath}
              placeholder="/data/materials/database.yaml"
              onChange={(e) => setDefaultConfigPath(e.target.value)}
            />
          </label>
          <label className="aidb-field">
            <span>Workspace root override</span>
            <input
              type="text"
              value={workspaceRoot}
              placeholder="(defaults to card storage)"
              onChange={(e) => setWorkspaceRoot(e.target.value)}
            />
          </label>
          <div className="aidb-actions">
            <button type="button" className="aidb-primary" onClick={() => void saveConfig()} disabled={busy}>
              Save
            </button>
          </div>
          {status && <pre className="aidb-pre">{JSON.stringify(status, null, 2)}</pre>}
        </div>
      ) : (
        <div className="aidb-panel">
          <div className="aidb-bind-row">
            <input
              type="text"
              value={bindPath}
              placeholder="/path/to/database.yaml"
              onChange={(e) => setBindPath(e.target.value)}
            />
            <button type="button" onClick={() => void bindDatabase()} disabled={busy}>
              Bind
            </button>
          </div>

          <textarea
            value={conditionsJson}
            onChange={(e) => setConditionsJson(e.target.value)}
            aria-label="AIDB query conditions JSON"
          />

          <div className="aidb-actions">
            <button
              type="button"
              className="aidb-primary"
              onClick={() => void runQuery()}
              disabled={busy}
            >
              Query
            </button>
            {queryResult?.total !== undefined && (
              <span className="aidb-meta">
                {records.length} / {queryResult.total} records
              </span>
            )}
          </div>

          {records.length > 0 && (
            <div className="aidb-table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Record ID</th>
                    <th>Formula</th>
                    <th>Domain</th>
                    <th>Functional</th>
                    <th>Energy (eV)</th>
                  </tr>
                </thead>
                <tbody>
                  {records.map((rec, idx) => (
                    <tr
                      key={rec.record_id ?? idx}
                      onClick={() => rec.record_id && void inspectRecord(rec.record_id)}
                    >
                      <td>{rec.record_id ?? "-"}</td>
                      <td>{rec.formula ?? "-"}</td>
                      <td>{rec.domain ?? "-"}</td>
                      <td>{rec.functional ?? "-"}</td>
                      <td>{typeof rec.e_0_energy === "number" ? rec.e_0_energy.toFixed(4) : "-"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {detail && <pre className="aidb-pre">{JSON.stringify(detail, null, 2)}</pre>}
        </div>
      )}
    </div>
  );
}

export default {
  apiVersion: 1,
  views: {
    preview: Preview,
    aidb: AidbWorkspace,
  },
} satisfies FrontendPlugin;
