import React from "react";
import ReactDOM from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter } from "react-router-dom";

import App from "./App";
import { API_URL } from "./api/client";
import { AuthProvider } from "./auth/AuthContext";
import { RoleProvider } from "./auth/RoleContext";
import "./index.css";

// Free-tier wake-up: a sleeping Render instance takes ~1 min to boot, so
// ping /health in the background on page load while the user reads/picks
// files. Fire-and-forget — failures are ignored, never blocking.
if (typeof fetch !== "undefined") {
  void fetch(`${API_URL}/api/health`, { keepalive: true }).catch(() => undefined);
}

const client = new QueryClient({
  defaultOptions: {
    queries: {
      retry: 1,
      refetchOnWindowFocus: false,
      // Keep composed dashboards warm across route switches so returning
      // to a view paints from cache instead of refetching.
      staleTime: 60_000,
      gcTime: 10 * 60_000,
    },
  },
});

ReactDOM.createRoot(document.getElementById("root") as HTMLElement).render(
  <React.StrictMode>
    <QueryClientProvider client={client}>
      <BrowserRouter>
        <AuthProvider>
          <RoleProvider>
            <App />
          </RoleProvider>
        </AuthProvider>
      </BrowserRouter>
    </QueryClientProvider>
  </React.StrictMode>,
);
