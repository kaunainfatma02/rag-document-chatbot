/**
 * Typed client for the DocuMind FastAPI backend.
 * The browser only ever talks to the backend; no API keys exist in the frontend.
 */
import { API_URL } from "@/lib/utils";
import type {
  ApiErrorBody,
  ChatMessage,
  ChatResponse,
  Conversation,
  DocumentDetail,
  DocumentItem,
  DocumentList,
  DocumentStatus,
  Health,
  History,
  Stats,
} from "@/types";

export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string, public details?: Record<string, unknown>) {
    super(message);
  }
}

async function parseError(res: Response): Promise<ApiError> {
  let body: Partial<ApiErrorBody> = {};
  try {
    body = await res.json();
  } catch {
    /* non-JSON error */
  }
  return new ApiError(res.status, body.error || "http_error", body.message || `Request failed (${res.status})`, body.details);
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${API_URL}${path}`, {
      ...init,
      headers: { ...(init?.body && !(init.body instanceof FormData) ? { "Content-Type": "application/json" } : {}), ...init?.headers },
      cache: "no-store",
    });
  } catch {
    throw new ApiError(0, "network_error", "Cannot reach the DocuMind API. Check that the backend is running.");
  }
  if (!res.ok) throw await parseError(res);
  return res.json() as Promise<T>;
}

// ------------------------------------------------------------------ documents
export const api = {
  health: () => request<Health>("/api/health"),
  stats: () => request<Stats>("/api/stats"),

  listDocuments: (params: { search?: string; status?: DocumentStatus; limit?: number } = {}) => {
    const q = new URLSearchParams();
    if (params.search) q.set("search", params.search);
    if (params.status) q.set("status", params.status);
    q.set("limit", String(params.limit ?? 200));
    return request<DocumentList>(`/api/documents?${q}`);
  },
  getDocument: (id: string) => request<DocumentDetail>(`/api/documents/${id}`),
  deleteDocument: (id: string) => request<{ detail: string }>(`/api/documents/${id}`, { method: "DELETE" }),
  reprocessDocument: (id: string) => request<DocumentItem>(`/api/documents/${id}/reprocess`, { method: "POST" }),
  fileUrl: (id: string) => request<{ url: string; expires_in: number }>(`/api/documents/${id}/file-url`),

  // -------------------------------------------------------------------- chat
  ask: (body: ChatRequestBody) => request<ChatResponse>("/api/chat", { method: "POST", body: JSON.stringify(body) }),
  conversations: () => request<Conversation[]>("/api/chat/conversations"),
  history: (conversationId?: string) =>
    request<History>(`/api/chat/history${conversationId ? `?conversation_id=${conversationId}` : ""}`),
  clearHistory: (conversationId?: string) =>
    request<{ deleted_conversations: number }>(
      `/api/chat/history${conversationId ? `?conversation_id=${conversationId}` : ""}`,
      { method: "DELETE" },
    ),
};

export interface ChatRequestBody {
  question: string;
  conversation_id?: string | null;
  document_ids?: string[] | null;
  top_k?: number | null;
}

/** Upload one PDF with progress reporting (fetch can't report upload progress, XHR can). */
export function uploadDocument(
  file: File,
  onProgress: (percent: number) => void,
  signal?: AbortSignal,
): Promise<DocumentItem> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", `${API_URL}/api/documents/upload`);
    xhr.upload.onprogress = (e) => e.lengthComputable && onProgress(Math.round((e.loaded / e.total) * 100));
    xhr.onload = () => {
      let body: unknown = null;
      try {
        body = JSON.parse(xhr.responseText);
      } catch {
        /* ignore */
      }
      if (xhr.status >= 200 && xhr.status < 300) resolve(body as DocumentItem);
      else {
        const b = (body || {}) as Partial<ApiErrorBody>;
        reject(new ApiError(xhr.status, b.error || "upload_failed", b.message || `Upload failed (${xhr.status})`, b.details));
      }
    };
    xhr.onerror = () => reject(new ApiError(0, "network_error", "Network error during upload"));
    xhr.onabort = () => reject(new ApiError(0, "aborted", "Upload cancelled"));
    signal?.addEventListener("abort", () => xhr.abort());
    const form = new FormData();
    form.append("file", file, file.name);
    xhr.send(form);
  });
}

export interface StreamHandlers {
  onMeta?: (data: { conversation_id: string; user_message: ChatMessage }) => void;
  onToken: (text: string) => void;
  onDone: (data: { message: ChatMessage; found: boolean; retrieved_chunks: number }) => void;
}

/** POST /api/chat/stream and parse the Server-Sent Events it returns. */
export async function streamChat(body: ChatRequestBody, handlers: StreamHandlers, signal?: AbortSignal) {
  let res: Response;
  try {
    res = await fetch(`${API_URL}/api/chat/stream`, {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
      body: JSON.stringify(body),
      signal,
    });
  } catch (e) {
    if ((e as Error).name === "AbortError") throw e;
    throw new ApiError(0, "network_error", "Cannot reach the DocuMind API.");
  }
  if (!res.ok || !res.body) throw await parseError(res);

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let sep: number;
    while ((sep = buffer.indexOf("\n\n")) !== -1) {
      const block = buffer.slice(0, sep);
      buffer = buffer.slice(sep + 2);
      let event = "message";
      let data = "";
      for (const line of block.split("\n")) {
        if (line.startsWith("event:")) event = line.slice(6).trim();
        else if (line.startsWith("data:")) data += line.slice(5).trim();
      }
      if (!data) continue;
      const payload = JSON.parse(data);
      if (event === "meta") handlers.onMeta?.(payload);
      else if (event === "token") handlers.onToken(payload.text);
      else if (event === "done") handlers.onDone(payload);
      else if (event === "error") throw new ApiError(502, "stream_error", payload.message);
    }
  }
}

/** Open the original PDF at a page. The tab is opened synchronously to avoid popup blockers. */
export async function openDocumentAtPage(documentId: string, page?: number) {
  const win = window.open("about:blank", "_blank");
  try {
    const { url } = await api.fileUrl(documentId);
    const target = page ? `${url}#page=${page}` : url;
    if (win) win.location.href = target;
    else window.location.href = target;
  } catch (e) {
    win?.close();
    throw e;
  }
}
