# RAG Scaffolding

面向企业文档问答的工程化 RAG 平台脚手架。它不是单次演示链路，而是一套包含数据摄取、混合检索、引用问答、多租户权限、离线评测和生产部署资产的可扩展基线。

## Included

- 多租户、本地账号、OIDC、RBAC、知识库授权基础模型和 PostgreSQL RLS
- PDF、Office、Markdown、HTML、文本与图片 OCR 摄取，原文件保存到 S3/MinIO
- 持久化 Celery 任务、幂等重试、文档版本和原子索引切换
- PostgreSQL 全文检索、可插拔 pgvector/Qdrant/Milvus/OpenSearch 向量检索、RRF 融合与可选 Rerank
- Provider-neutral Chat、Embedding、Rerank 接口和 OpenAI-compatible API
- 流式问答、结构化引用、用户反馈、检索评测与审计事件
- Next.js 管理工作台、Docker Compose、Helm 和 OpenTelemetry

## Quick Start

要求 Docker 29+ 和 Compose。第一次启动会构建包含 Docling 的 Worker，耗时取决于网络与机器配置。

```bash
cp .env.example .env
# Replace RAG_SECRET_KEY and generate RAG_ENCRYPTION_KEY before exposing the service:
# uv run python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
docker compose up --build -d
```

打开 <http://localhost:3000> 初始化首个租户。进入“组织与权限”可以创建/切换租户、邀请成员、调整角色、按知识库授权 viewer、管理 API Key 和查看审计日志。API 文档位于 <http://localhost:8000/api/v1/docs>，MinIO 控制台位于 <http://localhost:9001>。

如果在 WSL 中运行且 Windows 无法访问 `localhost`，不要复用旧的 WSL IP。执行下面的命令获取当前地址，或直接打开 Web 工作台：

```bash
make urls
make open-web
```

开启本地观测栈：

```bash
RAG_OTEL_ENDPOINT=http://otel-collector:4317 docker compose --profile observability up -d
```

Grafana 使用 <http://localhost:3001>，Prometheus 使用 <http://localhost:9090>。

## Local Development

```bash
uv sync --package rag-scaffolding-api --extra dev
cd apps/web && npm install

# Terminal 1: lightweight SQLite development API
RAG_DATABASE_URL=sqlite+aiosqlite:///./rag.db \
  uv run uvicorn rag_scaffolding.main:app --reload --app-dir apps/api/src

# Terminal 2
cd apps/web && npm run dev
```

SQLite 模式用于 UI 和单元测试，不包含 PostgreSQL RLS、全文索引和 HNSW 性能特性。生产行为必须在 Compose 或 PostgreSQL 集成环境中验证。

## Main Flow

1. 创建知识库，可选绑定不可变的 Embedding Profile。
2. 上传文件或提交公开 URL。API 保存原始输入并创建幂等摄取任务。
3. Worker 扫描、解析、切片、Embedding 和索引，新版本全部成功后才切为 active。
4. 创建 RAG App，绑定同一 Embedding Profile 下的知识库、Prompt 和模型配置。
5. 发布应用，通过 Web 调试台、原生 SSE 或 `/v1/chat/completions` 调用。
6. 使用评测集比较检索配置版本，通过引用和用户反馈定位问题。

## Tenant Control Plane

租户隔离有三层：JWT/API Key 中的当前租户、每个资源查询的 `tenant_id` 谓词，以及 PostgreSQL RLS。`owner/admin/editor` 默认拥有当前租户全部知识库权限；`viewer` 必须在“组织与权限 -> 知识库授权”被授予 `read`，才能看到知识库、文档和关联 RAG App。成员、租户、权限、密钥和资源变更会写入审计日志。

Compose 会用 `RAG_APP_PASSWORD` 创建非表所有者的 `rag_app` 运行账号，迁移仍使用 `rag`。请在暴露服务前替换 `.env` 中的数据库密码和应用密钥，并在生产环境执行两个租户的真实隔离测试。

## Provider And Vector Contracts

核心代码不依赖厂商 SDK：

- Chat 和 Embedding 使用 OpenAI-compatible `/chat/completions`、`/embeddings`。
- Rerank 使用带 `query`、`documents`、`top_n` 的 HTTP `/rerank` 契约。
- 未配置模型时，开发模式使用确定性哈希 Embedding 与提取式回答，不代表生产质量。
- Knowledge Base 的 Embedding Profile 记录模型和维度。更换模型必须新建 Profile 并重建索引。
- 向量库是租户级配置，Embedding Profile 绑定向量库、维度、距离度量和索引参数。
- PostgreSQL 始终保存文档、Chunk 文本和权限元数据；选择外部向量库时，只有向量与过滤字段写入外部集合。
- 向量适配器统一实现建索引、批量写入、过滤检索、按文档版本删除和健康检查。

国内模型网关可通过各厂商兼容地址或企业统一网关接入；仓库不写死供应商、模型名和价格。向量库配置与支持矩阵见 [Vector Stores](docs/vector-stores.md)。

## APIs

- 管理 API：`/api/v1/tenants`、`/api/v1/members`、`/api/v1/knowledge-bases/{id}/grants`、`/api/v1/audit-events`、`/api/v1/auth/api-keys`，以及 `/api/v1/knowledge-bases`、`/documents`、`/providers`、`/vector-backends`、`/rag-apps`、`/evaluation-datasets`
- 原生流式问答：`POST /api/v1/chat`，事件为 `retrieval`、`token`、`done`
- 兼容接口：`POST /v1/chat/completions`，`model` 使用已发布 RAG App 的 slug
- 完整引用：`GET /api/v1/messages/{message_id}/citations`
- 健康检查：`/health/live`、`/health/ready`

API Key 只在创建时返回一次，数据库仅保存 SHA-256 摘要。浏览器使用 HttpOnly Session Cookie。

## Production

Helm Chart 位于 `deploy/helm/rag-scaffolding`。生产环境必须提供：

- PostgreSQL 17 + pgvector，迁移账号与非表所有者运行账号分离
- Redis、S3-compatible Object Storage、ClamAV 和外部模型服务
- 名为 `rag-scaffolding-secrets` 的 Kubernetes Secret，键名见 `values.yaml`
- Ingress TLS、OIDC issuer/client、稳定的 `RAG_SECRET_KEY` 和 Fernet `RAG_ENCRYPTION_KEY`

数据库运行账号不能拥有表，否则 PostgreSQL 表所有者会绕过普通 RLS。部署后用两个租户的真实运行账号执行隔离测试。

## Quality Commands

```bash
make lint
make test
docker compose config --quiet
helm lint deploy/helm/rag-scaffolding
```

详细边界和数据流见 [Architecture](docs/architecture.md)，安全要求见 [Security](SECURITY.md)。
