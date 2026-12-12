import { useState } from "react";

import {
  useMerchandiserContext,
  useMerchandiserOrders,
  useMerchandiserSendAccess,
  usePortalPreview,
} from "../api/hooks";
import { Loading, PageHeader } from "../components/ui";
import { PortalOrderView } from "./Portal";

export default function ClientView() {
  const context = useMerchandiserContext();
  const [buyerKey, setBuyerKey] = useState<string | null>(null);
  const [selectedOrder, setSelectedOrder] = useState<string | null>(null);
  const ordersQuery = useMerchandiserOrders(buyerKey);
  const previewQuery = usePortalPreview(selectedOrder, buyerKey);
  const sendAccess = useMerchandiserSendAccess();
  const [note, setNote] = useState("");

  if (context.isLoading) {
    return (
      <div className="mx-auto min-h-dvh bg-shell px-4 py-10">
        <Loading label="Loading merchandizer context..." />
      </div>
    );
  }

  if (context.isError || !context.data) {
    return (
      <div className="mx-auto min-h-dvh bg-shell px-4 py-10">
        <p className="text-sm text-slate-500">
          Could not load the merchandizer context.
          {context.error
            ? ` ${context.error instanceof Error ? context.error.message : "request failed"}`
            : ""}
        </p>
      </div>
    );
  }

  const data = context.data;
  if (!data.merchandiser || data.buyers.length === 0) {
    return (
      <div className="mx-auto min-h-dvh bg-shell px-4 py-10">
        <p className="text-sm text-slate-500">
          You are not a merchandizer with handled buyers.
        </p>
      </div>
    );
  }

  const orders = ordersQuery.data?.orders ?? [];
  const payload = previewQuery.data;

  return (
    <div className="mx-auto min-h-dvh bg-shell px-4 py-6 sm:px-6">
      <PageHeader
        title="Merchandizer client view"
        subtitle="Read-only preview of what your buyers' clients see, plus portal access emails."
        step="client"
        source="your handled buyers · same data the portal link serves"
      />

      <div className="flex flex-wrap gap-2">
        {data.buyers.map((key) => (
          <button
            key={key}
            type="button"
            className={`btn-secondary px-2 py-1 text-[11px] ${buyerKey === key ? "bg-accent text-white" : ""}`}
            onClick={() => {
              setBuyerKey(key);
              setSelectedOrder(null);
            }}
          >
            {key}
          </button>
        ))}
      </div>

      <div className="mt-4">
        <button
          type="button"
          className="btn-primary px-3 py-1.5 text-[11px]"
          disabled={!buyerKey || sendAccess.isPending}
          onClick={() => {
            if (buyerKey) {
              setNote("");
              void sendAccess
                .mutateAsync(buyerKey)
                .then((result) => {
                  setNote(
                    `Sent ${result.sent}, skipped ${result.skipped}, failed ${result.failed}.`,
                  );
                })
                .catch(() => {
                  setNote("Send failed.");
                });
            }
          }}
        >
          {sendAccess.isPending ? "Sending..." : "Send portal access"}
        </button>
        {note ? <p className="mt-2 text-[11px] text-slate-500">{note}</p> : null}
      </div>

      {buyerKey && ordersQuery.isLoading ? (
        <div className="mt-4">
          <Loading label="Loading orders..." />
        </div>
      ) : null}

      {buyerKey && orders.length === 0 ? (
        <p className="mt-4 text-sm text-slate-500">No orders for this buyer.</p>
      ) : null}

      {buyerKey && orders.length > 0 ? (
        <div className="mt-4 flex flex-wrap gap-2">
          {orders.map((row) => (
            <button
              key={row.order_key}
              type="button"
              className={`btn-secondary px-2 py-1 text-[11px] ${selectedOrder === row.order_key ? "bg-accent text-white" : ""}`}
              onClick={() => setSelectedOrder(row.order_key)}
            >
              {row.order_no || row.order_key}
            </button>
          ))}
        </div>
      ) : null}

      {payload ? (
        <div className="mt-6">
          <PortalOrderView
            order={payload.order}
            queries={payload.queries}
            buyer={payload.buyer}
          />
        </div>
      ) : null}
    </div>
  );
}
