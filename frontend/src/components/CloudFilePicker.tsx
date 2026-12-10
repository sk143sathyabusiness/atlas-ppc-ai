import { useCallback, useEffect, useState } from "react";
import { useRole } from "../auth/RoleContext";
import { api, ApiError } from "../api/client";
import { detectSource } from "../lib/source";
import { formatBytes } from "../lib/progress";
import {
  Panel,
  Pill,
  Loading,
  ErrorNote,
  EmptyState,
} from "../components/ui";
import {
  CLOUD_PROVIDERS,
  type CloudFile,
  type CloudProvider,
  type CloudProviderStatus,
} from "../lib/cloud";

interface Props {
  onClose: () => void;
  onFileSelected: (provider: CloudProvider, file: CloudFile) => void;
}

export function CloudFilePicker({ onClose, onFileSelected }: Props) {
  const { writable } = useRole();
  const [providers, setProviders] = useState<CloudProviderStatus[]>([]);
  const [connected, setConnected] = useState<Set<string>>(new Set());
  const [selected, setSelected] = useState<CloudProvider | null>(null);
  const [files, setFiles] = useState<CloudFile[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<unknown>(null);

  useEffect(() => {
    void (async () => {
      // Providers and tokens are independent: fetch them in parallel.
      const [providersResult, tokensResult] = await Promise.allSettled([
        api.cloudProviders(),
        api.cloudTokens(),
      ]);
      if (providersResult.status === "fulfilled") {
        setProviders(providersResult.value);
      } else {
        setError(providersResult.reason);
      }
      if (tokensResult.status === "fulfilled") {
        setConnected(new Set(tokensResult.value.map((token) => token.provider)));
      }
    })();
  }, []);

  const loadFiles = useCallback(async (provider: CloudProvider) => {
    setLoading(true);
    setError(null);
    try {
      setFiles(await api.cloudFiles(provider));
    } catch (cause) {
      setError(cause);
      setFiles([]);
    } finally {
      setLoading(false);
    }
  }, []);

  async function connect(provider: CloudProvider) {
    setError(null);
    try {
      const { auth_url } = await api.cloudAuthUrl(provider);
      window.location.href = auth_url;
    } catch (cause) {
      setError(cause);
    }
  }

  async function open(provider: CloudProvider) {
    setSelected(provider);
    setFiles([]);
    if (!connected.has(provider)) return;
    await loadFiles(provider);
  }

  const notConnected = selected !== null && !connected.has(selected);

  return (
    <Panel
      title="Import from cloud"
      subtitle="Pick a drive, then the workbook to ingest"
      actions={
        <button
          type="button"
          onClick={onClose}
          className="border border-line px-2 py-1 text-[11px] font-semibold text-slate-600 hover:border-slate-400"
        >
          Close
        </button>
      }
    >
      {!writable ? (
        <p className="py-6 text-center text-xs text-slate-500">
          Switch to a role that can write to import from a drive.
        </p>
      ) : (
        <div className="space-y-3">
          {selected ? (
            <div className="flex items-center justify-between gap-2">
              <button
                type="button"
                onClick={() => {
                  setSelected(null);
                  setFiles([]);
                  setError(null);
                }}
                className="text-[11px] font-semibold text-sky-700 hover:underline"
              >
                Back to drives
              </button>
              <span className="text-[11px] text-slate-500">
                {CLOUD_PROVIDERS[selected].icon} {CLOUD_PROVIDERS[selected].label}
              </span>
            </div>
          ) : (
            <div className="grid gap-2 sm:grid-cols-3">
              {providers.map((provider) => {
                const meta = CLOUD_PROVIDERS[provider.id];
                const isConnected = connected.has(provider.id);
                return (
                  <div
                    key={provider.id}
                    className="flex flex-col gap-2 border border-line bg-[#fbf9f4] p-3"
                  >
                    <div className="flex items-center gap-2">
                      <span aria-hidden className="text-lg">
                        {meta.icon}
                      </span>
                      <span className="text-xs font-semibold text-ink">{meta.label}</span>
                    </div>
                    <div className="flex items-center gap-2 text-[10px] text-slate-500">
                      {isConnected ? <Pill tone="good">Connected</Pill> : null}
                      {provider.configured ? null : <span>Not configured</span>}
                    </div>
                    {isConnected ? (
                      <button
                        type="button"
                        onClick={() => void open(provider.id)}
                        className="btn-primary text-[11px]"
                      >
                        Browse files
                      </button>
                    ) : (
                      <button
                        type="button"
                        disabled={!provider.configured}
                        onClick={() => void connect(provider.id)}
                        className="btn-primary text-[11px] disabled:opacity-50"
                      >
                        Connect
                      </button>
                    )}
                  </div>
                );
              })}
            </div>
          )}

          {error ? <ErrorNote error={error instanceof ApiError ? error : error} /> : null}

          {selected ? (
            notConnected ? (
              <p className="py-6 text-center text-xs text-slate-500">
                This drive is not connected yet. Connect it first, then come back.
              </p>
            ) : loading ? (
              <Loading label="Loading drive files" />
            ) : files.length === 0 ? (
              <EmptyState
                title="No workbook files found"
                hint="Upload .xlsx, .xlsm or .xlsb files to the drive first."
              />
            ) : (
              <div className="max-h-80 overflow-auto">
                <table className="table-base text-xs">
                  <thead>
                    <tr>
                      <th>File</th>
                      <th className="whitespace-nowrap">Modified</th>
                      <th className="whitespace-nowrap text-right">Size</th>
                      <th className="whitespace-nowrap">Detected source</th>
                    </tr>
                  </thead>
                  <tbody>
                    {files.map((file) => {
                      const source = detectSource(file.name);
                      return (
                        <tr key={file.id} className="cursor-pointer hover:bg-slate-50">
                          <td className="max-w-[220px] truncate font-medium">
                            <button
                              type="button"
                              className="text-left"
                              onClick={() => onFileSelected(selected, file)}
                            >
                              {file.name}
                            </button>
                          </td>
                          <td className="whitespace-nowrap text-slate-500">
                            {new Date(file.modifiedTime).toLocaleString()}
                          </td>
                          <td className="num whitespace-nowrap text-right text-slate-500">
                            {formatBytes(file.size)}
                          </td>
                          <td>
                            {source ? (
                              <Pill tone="good">{source}</Pill>
                            ) : (
                              <Pill tone="bad">Unknown</Pill>
                            )}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )
          ) : null}
        </div>
      )}
    </Panel>
  );
}
