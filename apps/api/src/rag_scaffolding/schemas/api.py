from datetime import datetime
from typing import Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    HttpUrl,
    field_validator,
    model_validator,
)

from rag_scaffolding.models.entities import JobStatus, MessageRole, TenantRole


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class BootstrapRequest(BaseModel):
    tenant_name: str = Field(min_length=2, max_length=160)
    tenant_slug: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{1,78}[a-z0-9]$")
    email: EmailStr
    display_name: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=12, max_length=256)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str
    tenant_id: str | None = None


class TenantSummary(ORMModel):
    id: str
    name: str
    slug: str
    role: TenantRole | None = None


class TenantCreate(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    slug: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{1,78}[a-z0-9]$")


class TenantUpdate(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    slug: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{1,78}[a-z0-9]$")


class PrincipalResponse(BaseModel):
    user_id: str
    tenant_id: str
    email: str
    display_name: str
    role: TenantRole
    tenants: list[TenantSummary]


class ApiKeyCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    scopes: list[str] = Field(default_factory=lambda: ["chat:write"])


class ApiKeyCreated(BaseModel):
    id: str
    name: str
    key: str
    key_prefix: str
    scopes: list[str]


class ApiKeyResponse(ORMModel):
    id: str
    name: str
    key_prefix: str
    scopes: list[str]
    last_used_at: datetime | None
    revoked_at: datetime | None
    created_at: datetime


class MemberInvite(BaseModel):
    email: EmailStr
    display_name: str = Field(min_length=1, max_length=120)
    role: TenantRole = TenantRole.viewer
    temporary_password: str | None = Field(default=None, min_length=12, max_length=256)


class MemberRoleUpdate(BaseModel):
    role: TenantRole


class MemberResponse(BaseModel):
    user_id: str
    email: str
    display_name: str
    role: TenantRole
    created_at: datetime


class KnowledgeBaseGrantCreate(BaseModel):
    user_id: str
    permission: Literal["read"] = "read"


class KnowledgeBaseGrantResponse(BaseModel):
    id: str
    knowledge_base_id: str
    user_id: str
    email: str
    display_name: str
    permission: str
    created_at: datetime


class AuditEventResponse(BaseModel):
    id: str
    actor_user_id: str | None
    actor_email: str | None
    actor_display_name: str | None
    action: str
    resource_type: str
    resource_id: str | None
    details: dict[str, Any]
    ip_address: str | None
    created_at: datetime


class ProviderCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    provider_type: Literal["openai_compatible", "http_rerank"]
    base_url: HttpUrl
    api_key: str | None = None
    capabilities: list[Literal["chat", "embedding", "rerank"]]
    extra: dict[str, Any] = Field(default_factory=dict)


class ProviderResponse(ORMModel):
    id: str
    name: str
    provider_type: str
    base_url: str
    capabilities: list[str]
    extra: dict[str, Any]
    has_api_key: bool = False


class VectorBackendCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    backend_type: Literal["pgvector", "qdrant", "milvus", "opensearch"]
    endpoint: HttpUrl | None = None
    api_key: str | None = None
    collection_prefix: str = Field(default="rag", pattern=r"^[A-Za-z0-9_-]{1,60}$")
    config: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def endpoint_matches_backend(self) -> "VectorBackendCreate":
        if self.backend_type != "pgvector" and self.endpoint is None:
            raise ValueError("endpoint is required for an external vector backend")
        if self.backend_type == "pgvector" and self.endpoint is not None:
            raise ValueError("pgvector uses the application database and does not accept endpoint")
        return self


class VectorBackendResponse(ORMModel):
    id: str
    name: str
    backend_type: str
    endpoint: str | None
    collection_prefix: str
    config: dict[str, Any]
    enabled: bool
    has_api_key: bool = False
    capabilities: dict[str, bool] = Field(default_factory=dict)


class VectorBackendHealth(BaseModel):
    backend_id: str
    backend_type: str
    ok: bool
    detail: str


class EmbeddingProfileCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    provider_id: str | None = None
    vector_backend_id: str | None = None
    model: str = Field(min_length=1, max_length=160)
    dimensions: int = Field(ge=1, le=65535)
    metric: Literal["cosine"] = "cosine"
    index_config: dict[str, Any] = Field(default_factory=dict)


class EmbeddingProfileResponse(ORMModel):
    id: str
    name: str
    provider_id: str | None
    vector_backend_id: str | None
    model: str
    dimensions: int
    metric: str
    index_config: dict[str, Any]


class KnowledgeBaseCreate(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    description: str = Field(default="", max_length=4000)
    embedding_profile_id: str | None = None
    chunk_strategy: str = Field(default="token_window", pattern=r"^[a-z][a-z0-9_]{0,39}$")
    chunk_size: int = Field(default=512, ge=128, le=2048)
    chunk_overlap: int = Field(default=80, ge=0, le=512)

    @field_validator("chunk_overlap")
    @classmethod
    def overlap_is_reasonable(cls, value: int, info: Any) -> int:
        size = info.data.get("chunk_size", 512)
        if value >= size:
            raise ValueError("chunk_overlap must be smaller than chunk_size")
        return value


class KnowledgeBaseResponse(ORMModel):
    id: str
    name: str
    description: str
    embedding_profile_id: str | None
    status: str
    chunk_strategy: str
    chunk_size: int
    chunk_overlap: int
    created_at: datetime


class DocumentResponse(ORMModel):
    id: str
    knowledge_base_id: str
    name: str
    source_type: str
    source_uri: str | None
    active_version_id: str | None
    created_at: datetime


class DocumentVersionResponse(ORMModel):
    id: str
    document_id: str
    version: int
    sha256: str
    status: JobStatus
    parsed_metadata: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class ChunkPreviewResponse(ORMModel):
    id: str
    ordinal: int
    content: str
    parent_content: str | None
    token_count: int
    page_number: int | None
    section: str | None
    chunk_metadata: dict[str, Any]


class DocumentChunksResponse(BaseModel):
    document_id: str
    document_name: str
    version_id: str | None
    status: str
    items: list[ChunkPreviewResponse]
    total: int
    limit: int
    offset: int


class UrlIngestRequest(BaseModel):
    url: HttpUrl
    max_pages: int = Field(default=20, ge=1, le=100)
    max_depth: int = Field(default=1, ge=0, le=2)


class UrlRefreshRequest(BaseModel):
    max_pages: int = Field(default=20, ge=1, le=100)
    max_depth: int = Field(default=1, ge=0, le=2)


class JobResponse(ORMModel):
    id: str
    document_version_id: str
    status: JobStatus
    stage: str
    progress: float
    attempts: int
    error_code: str | None
    error_message: str | None
    created_at: datetime
    updated_at: datetime


class RagAppCreate(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    slug: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{1,98}[a-z0-9]$")
    knowledge_base_ids: list[str] = Field(min_length=1)
    chat_provider_id: str | None = None
    chat_model: str = ""
    rerank_provider_id: str | None = None
    rerank_model: str | None = None
    system_prompt: str = "Answer only from the provided context and cite sources."
    retrieval_config: dict[str, Any] = Field(
        default_factory=lambda: {
            "dense_top_k": 50,
            "lexical_top_k": 50,
            "rerank_top_k": 30,
            "final_top_k": 8,
            "minimum_score": 0.05,
            "history_messages": 12,
        }
    )


class RagAppResponse(ORMModel):
    id: str
    name: str
    slug: str
    knowledge_base_ids: list[str]
    chat_provider_id: str | None
    chat_model: str
    rerank_provider_id: str | None
    rerank_model: str | None
    system_prompt: str
    retrieval_config: dict[str, Any]
    version: int
    published: bool
    created_at: datetime


class QuotaValues(BaseModel):
    members: int
    knowledge_bases: int
    documents: int
    rag_apps: int
    storage_bytes: int


class QuotaLimits(QuotaValues):
    chat_requests_per_minute: int


class TenantUsageResponse(BaseModel):
    usage: QuotaValues
    limits: QuotaLimits


class PublishRequest(BaseModel):
    published: bool = True


class ChatRequest(BaseModel):
    app_id: str
    message: str = Field(min_length=1, max_length=20000)
    conversation_id: str | None = None


class CitationResponse(BaseModel):
    ordinal: int
    chunk_id: str
    document_id: str
    document_name: str
    quote: str
    score: float
    page_number: int | None
    section: str | None


class ChatResult(BaseModel):
    conversation_id: str
    message_id: str
    answer: str
    citations: list[CitationResponse]


class OpenAIMessage(BaseModel):
    role: MessageRole
    content: str


class OpenAIChatRequest(BaseModel):
    model: str
    messages: list[OpenAIMessage] = Field(min_length=1)
    stream: bool = False
    temperature: float | None = Field(default=None, ge=0, le=2)


class EvaluationDatasetCreate(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    description: str = ""


class EvaluationCaseCreate(BaseModel):
    question: str = Field(min_length=1)
    expected_answer: str | None = None
    relevant_document_ids: list[str] = Field(default_factory=list)


class EvaluationRunRequest(BaseModel):
    rag_app_id: str


class FeedbackRequest(BaseModel):
    rating: Literal[-1, 1]
    comment: str | None = Field(default=None, max_length=2000)


class EvaluationDatasetResponse(ORMModel):
    id: str
    name: str
    description: str
    created_at: datetime


class EvaluationCaseResponse(ORMModel):
    id: str
    dataset_id: str
    question: str
    expected_answer: str | None
    relevant_document_ids: list[str]
    created_at: datetime


class EvaluationRunResponse(ORMModel):
    id: str
    dataset_id: str
    rag_app_id: str
    status: str
    config_snapshot: dict[str, Any]
    metrics: dict[str, Any]
    created_at: datetime


class FeedbackResponse(ORMModel):
    id: str
    message_id: str
    rating: int
    comment: str | None
    created_at: datetime
