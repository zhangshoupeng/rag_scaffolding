export type TenantRole = "owner" | "admin" | "editor" | "viewer";

export interface Principal {
  user_id: string;
  tenant_id: string;
  email: string;
  display_name: string;
  role: TenantRole;
  tenants: Array<{ id: string; name: string; slug: string; role: TenantRole }>;
}

export interface Member {
  user_id: string;
  email: string;
  display_name: string;
  role: TenantRole;
  created_at: string;
}

export interface ApiKeySummary {
  id: string;
  name: string;
  key_prefix: string;
  scopes: string[];
  last_used_at: string | null;
  revoked_at: string | null;
  created_at: string;
}

export interface ApiKeyCreated {
  id: string;
  name: string;
  key: string;
  key_prefix: string;
  scopes: string[];
}

export interface KnowledgeBaseGrant {
  id: string;
  knowledge_base_id: string;
  user_id: string;
  email: string;
  display_name: string;
  permission: string;
  created_at: string;
}

export interface AuditEvent {
  id: string;
  actor_user_id: string | null;
  actor_email: string | null;
  actor_display_name: string | null;
  action: string;
  resource_type: string;
  resource_id: string | null;
  details: Record<string, unknown>;
  ip_address: string | null;
  created_at: string;
}

export interface KnowledgeBase {
  id: string;
  name: string;
  description: string;
  embedding_profile_id: string | null;
  status: string;
  chunk_strategy: string;
  chunk_size: number;
  chunk_overlap: number;
  created_at: string;
}

export interface Document {
  id: string;
  knowledge_base_id: string;
  name: string;
  source_type: "upload" | "url" | string;
  source_uri: string | null;
  active_version_id: string | null;
  created_at: string;
}

export interface ChunkPreview {
  id: string;
  ordinal: number;
  content: string;
  parent_content: string | null;
  token_count: number;
  page_number: number | null;
  section: string | null;
  chunk_metadata: Record<string, unknown>;
}

export interface DocumentChunks {
  document_id: string;
  document_name: string;
  version_id: string | null;
  status: string;
  items: ChunkPreview[];
  total: number;
  limit: number;
  offset: number;
}

export interface RagApp {
  id: string;
  name: string;
  slug: string;
  knowledge_base_ids: string[];
  chat_provider_id: string | null;
  chat_model: string;
  system_prompt: string;
  retrieval_config: Record<string, number>;
  published: boolean;
  version: number;
  created_at: string;
}

export interface Job {
  id: string;
  status: string;
  stage: string;
  progress: number;
  attempts: number;
  error_message: string | null;
  created_at: string;
}

export interface QuotaValues {
  members: number;
  knowledge_bases: number;
  documents: number;
  rag_apps: number;
  storage_bytes: number;
}

export interface QuotaLimits extends QuotaValues {
  chat_requests_per_minute: number;
}

export interface TenantUsage {
  usage: QuotaValues;
  limits: QuotaLimits;
}

export interface Provider {
  id: string;
  name: string;
  provider_type: "openai_compatible" | "http_rerank";
  base_url: string;
  capabilities: string[];
  has_api_key: boolean;
}

export type VectorBackendType = "pgvector" | "qdrant" | "milvus" | "opensearch";

export interface VectorBackend {
  id: string;
  name: string;
  backend_type: VectorBackendType;
  endpoint: string | null;
  collection_prefix: string;
  config: Record<string, unknown>;
  enabled: boolean;
  has_api_key: boolean;
  capabilities: Record<string, boolean>;
}

export interface EmbeddingProfile {
  id: string;
  name: string;
  provider_id: string | null;
  vector_backend_id: string | null;
  model: string;
  dimensions: number;
  metric: string;
  index_config: Record<string, unknown>;
}

export interface Citation {
  ordinal: number;
  chunk_id: string;
  document_id: string;
  document_name: string;
  quote: string;
  score: number;
  page_number: number | null;
  section: string | null;
}
