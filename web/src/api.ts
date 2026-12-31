import type { HandoverDetail, HandoverRecord, HandoverSession, Health, Session } from "./types";

export async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, { credentials: "same-origin", ...init });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      detail = typeof body.detail === "string" ? body.detail : detail;
    } catch {
      /* ignore */
    }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

export const api = {
  health: () => request<Health>("/api/health"),
  sessions: () => request<Session[]>("/api/sessions"),
  getSession: (id: string) => request<Session>(`/api/sessions/${id}`),
  createSession: (payload: { store_name: string; checklist_id: string; operator: string }) =>
    request<Session>("/api/sessions", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  capture: (id: string, checkpointId: string, file: Blob, source: string, roi?: number[]) => {
    const form = new FormData();
    form.append("checkpoint_id", checkpointId);
    form.append("source", source);
    if (roi) form.append("roi", JSON.stringify(roi));
    form.append("file", file, "capture.jpg");
    return request<{ id: string; verdict: string; reason: string; confidence: number }>(
      `/api/sessions/${id}/capture`,
      { method: "POST", body: form },
    );
  },
  confirm: (id: string, checkpointId: string, action: "confirm" | "reject" | "resolved", note: string) =>
    request(`/api/sessions/${id}/confirm`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ checkpoint_id: checkpointId, action, note }),
    }),
  complete: (id: string) =>
    request<Session>(`/api/sessions/${id}/complete`, { method: "POST" }),
  handoverBoard: (offset: number) =>
    request<{ sessions: HandoverSession[]; has_next: boolean }>(`/api/handovers?offset=${offset}`),
  handoverAssign: (payload: {
    sender: string; recipient: string; note: string;
    items: {session_id: string; revision: string}[];
  }) => request<{ assigned: number }>("/api/handovers/assign", {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload),
  }),
  handover: (id: string) => request<HandoverDetail>(`/api/sessions/${id}/handover`),
  handoverCreate: (id: string, payload: {
    sender: string; recipient: string; note: string; previous_handover_id: string | null;
  }) => request<HandoverRecord>(`/api/sessions/${id}/handover`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload),
  }),
  handoverAck: (id: string, recordId: string, acknowledgedBy: string) =>
    request<HandoverRecord>(`/api/sessions/${id}/handover/${recordId}/ack`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ acknowledged_by: acknowledgedBy }),
    }),
  verify: (id: string) =>
    request<{ valid: boolean; count: number; chain_hash: string; matches_session: boolean }>(
      `/api/verify/${id}`,
    ),
  samples: () => request<{ name: string; url: string }[]>("/api/samples"),
};
