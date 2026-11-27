export type DocumentStatus = "uploaded" | "processing" | "indexed" | "failed";

export interface DocumentItem {
  id: string;
  file_name: string;
  file_size: number;
  file_hash: string;
  status: DocumentStatus;
  total_pages: number;
  total_chunks: number;
  error_message: string | null;
  created_at: string;
  updated_at: string;
}

export interface ChunkPreview {
  id: string;
  chunk_index: number;
  page_number: number;
  token_count: number;
  content: string;
}

export interface DocumentDetail extends DocumentItem {
  chunks: ChunkPreview[];
}

export interface DocumentList {
  items: DocumentItem[];
  total: number;
  limit: number;
  offset: number;
}

export interface Source {
  ref: number;
  document_id: string;
  file_name: string;
  page_number: number;
  chunk_index: number;
  similarity: number;
  snippet: string;
}

export interface ChatMessage {
  id: string;
  conversation_id: string;
  role: "user" | "assistant";
  content: string;
  sources: Source[];
  created_at: string;
  /** client-only flags */
  pending?: boolean;
  error?: boolean;
}

export interface ChatResponse {
  conversation_id: string;
  user_message: ChatMessage;
  message: ChatMessage;
  found: boolean;
  retrieved_chunks: number;
}

export interface Conversation {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
  message_count: number;
}

export interface History {
  conversation: Conversation | null;
  messages: ChatMessage[];
}

export interface Stats {
  total_documents: number;
  indexed_documents: number;
  processing_documents: number;
  failed_documents: number;
  total_chunks: number;
  total_questions: number;
  total_conversations: number;
  storage_bytes: number;
  recent_documents: DocumentItem[];
}

export interface Health {
  status: "ok" | "degraded";
  version: string;
  environment: string;
  checks: Record<string, string>;
  config: Record<string, string | number>;
}

export interface ApiErrorBody {
  error: string;
  message: string;
  details?: Record<string, unknown>;
}
