/** Cloud drive providers that `frontend/src/api/client.ts` can talk to. */

export type CloudProvider = "google" | "dropbox" | "onedrive";

export interface CloudFile {
  id: string;
  name: string;
  modifiedTime: string;
  size: number;
}

export interface CloudProviderStatus {
  id: CloudProvider;
  configured: boolean;
}

export const CLOUD_PROVIDERS: Record<CloudProvider, { label: string; icon: string }> = {
  google: { label: "Google Drive", icon: "📁" },
  dropbox: { label: "Dropbox", icon: "📦" },
  onedrive: { label: "OneDrive", icon: "☁️" },
};
