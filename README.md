# RAG Scaffolding

面向企业文档问答的工程化 RAG 平台脚手架。它不是单次演示链路，而是一套包含数据摄取、混合检索、引用问答、多租户权限、离线评测和生产部署资产的可扩展基线。

<!-- scaffold:generated-profile -->

<!-- scaffold:template-source:start -->

## Generate A Project

本仓库本身是可运行参考实现，也是 Copier 模板。使用交互式问答生成新项目：

```bash
uvx --from copier copier copy --trust \
  https://github.com/zhangshoupeng/rag_scaffolding.git ./my-rag
```

可配置项目/包名、环境变量前缀、镜像仓库、端口和许可证，并可裁剪 Web、ClamAV、Helm 与本地观测栈。生成项目保留 `.copier-answers.yml`，模板发布新版本后可在干净的 Git 工作区执行 `copier update --trust`。

也可以从已安装的 API 包使用统一命令：

```bash
uv run --package rag-scaffolding-api rag-scaffold init ./my-rag
uv run --package rag-scaffolding-api rag-scaffold doctor
```

<!-- scaffold:template-source:end -->

## Included

- 多租户、本地账号、OIDC、RBAC、知识库授权基础模型和 PostgreSQL RLS
- PDF、Office、Markdown、HTML、文本与图片 OCR 摄取，原文件保存到 S3/MinIO

<!-- scaffold:clamav:start -->

- ClamAV 上传文件扫描

<!-- scaffold:clamav:end -->

- Transactional outbox、Celery 幂等重试、文档版本和原子索引切换
- PostgreSQL 全文检索、可插拔 pgvector/Qdrant/Milvus/OpenSearch 向量检索、RRF 融合与可选 Rerank
- Provider-neutral Chat、Embedding、Rerank 接口和 OpenAI-compatible API
- 流式问答、结构化引用、用户反馈、检索评测与审计事件
- 每租户资源配额、存储计量和 Redis 对话限流，工作台展示实时用量

<!-- scaffold:web:start -->

- 模块化 Next.js 管理工作台和连接真实 API 的 Playwright 端到端测试

<!-- scaffold:web:end -->

- Docker Compose、Redis/MinIO 故障恢复集成测试和 OpenTelemetry 埋点

<!-- scaffold:helm:start -->

- Kubernetes Helm Chart

<!-- scaffold:helm:end -->
<!-- scaffold:observability:start -->

- 本地 OpenTelemetry Collector、Prometheus、Tempo 和 Grafana

<!-- scaffold:observability:end -->

## Quick Start

要求 Docker 29+ 和 Compose。第一次启动会构建包含 Docling 的 Worker，耗时取决于网络与机器配置。

```bash
cp .env.example .env
# Replace RAG_SECRET_KEY and generate RAG_ENCRYPTION_KEY before exposing the service:
# uv run python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
docker compose up --build -d
```

`make doctor` 检查本机工具、Compose、端口和密钥；`make migrate` 执行本地迁移，`EMAIL=owner@example.com make seed` 可非 UI 初始化。

<!-- scaffold:web:start -->

打开 <http://localhost:3000> 初始化首个租户。进入“组织与权限”可以创建/切换租户、邀请成员、调整角色、按知识库授权 viewer、管理 API Key 和查看审计日志。

如果在 WSL 中运行且 Windows 无法访问 `localhost`，不要复用旧的 WSL IP。执行下面的命令获取当前地址，或直接打开 Web 工作台：

```bash
make urls
make open-web
```

<!-- scaffold:web:end -->

没有启用 Web 时，可运行 `rag-scaffold seed --email owner@example.com` 创建首个租户。API 文档位于 <http://localhost:8000/api/v1/docs>，MinIO 控制台位于 <http://localhost:9001>。

<!-- scaffold:observability:start -->

开启本地观测栈：

```bash
RAG_OTEL_ENDPOINT=http://otel-collector:4317 docker compose --profile observability up -d
```

Grafana 使用 <http://localhost:3001>，Prometheus 使用 <http://localhost:9090>。
<!-- scaffold:observability:end -->

## Local Development

```bash
uv sync --package rag-scaffolding-api --extra dev
<!-- scaffold:web:start -->
cd apps/web && npm install
<!-- scaffold:web:end -->

# Terminal 1: lightweight SQLite development API
RAG_DATABASE_URL=sqlite+aiosqlite:///./rag.db \
  uv run uvicorn rag_scaffolding.main:app --reload --app-dir apps/api/src

<!-- scaffold:web:start -->
# Terminal 2
cd apps/web && npm run dev
<!-- scaffold:web:end -->
```

SQLite 模式用于 UI 和单元测试，不包含 PostgreSQL RLS、全文索引和 HNSW 性能特性。生产行为必须在 Compose 或 PostgreSQL 集成环境中验证。

## Main Flow

1. 创建知识库，可选绑定不可变的 Embedding Profile。
2. 上传文件或提交公开 URL。API 保存原始输入并创建幂等摄取任务；已有文件可上传新版本，URL 文档可重新抓取。
3. Worker 扫描、解析、切片、Embedding 和索引，新版本全部成功后才切为 active；URL 内容未变化时复用已有版本。
4. 创建 RAG App，绑定同一 Embedding Profile 下的知识库、Prompt 和模型配置。
5. 发布应用，通过 Web 调试台、原生 SSE 或 `/v1/chat/completions` 调用。
6. 使用评测集比较检索配置版本，通过引用和用户反馈定位问题。

## Tenant Control Plane

租户隔离有三层：JWT/API Key 中的当前租户、每个资源查询的 `tenant_id` 谓词，以及 PostgreSQL RLS。`owner/admin/editor` 默认拥有当前租户全部知识库权限；`viewer` 必须在“组织与权限 -> 知识库授权”被授予 `read`，才能看到知识库、文档和关联 RAG App。成员、租户、权限、密钥和资源变更会写入审计日志。

Compose 会用 `RAG_APP_PASSWORD` 创建非表所有者的 `rag_app` 运行账号，迁移仍使用 `rag`。请在暴露服务前替换 `.env` 中的数据库密码和应用密钥，并在生产环境执行两个租户的真实隔离测试。

## Tenant Quotas

API 在创建成员、知识库、文档、文档版本和 RAG App 前执行租户级配额检查；上传文件和 URL 抓取结果都会计入存储字节数。`GET /api/v1/usage` 返回当前租户的真实用量和限制，Web 概览使用该接口展示数据。资源超过限制返回 `409 quota_exceeded`，对话超过每分钟限制返回 `429 rate_limit_exceeded` 和 `Retry-After`。

配额通过 `RAG_QUOTA_MEMBERS`、`RAG_QUOTA_KNOWLEDGE_BASES`、`RAG_QUOTA_DOCUMENTS`、`RAG_QUOTA_RAG_APPS`、`RAG_QUOTA_STORAGE_BYTES` 和 `RAG_QUOTA_CHAT_REQUESTS_PER_MINUTE` 配置。每项按租户独立计算，设为 `0` 表示不限制。生产环境的对话限流依赖 Redis；Redis 不可用时 API 返回 `503 quota_backend_unavailable`，避免静默绕过限流。

## Provider And Vector Contracts

核心代码不依赖厂商 SDK：

- Chat 和 Embedding 使用 OpenAI-compatible `/chat/completions`、`/embeddings`。
- Rerank 使用带 `query`、`documents`、`top_n` 的 HTTP `/rerank` 契约。
- 未配置模型时，开发模式使用确定性哈希 Embedding 与提取式回答，不代表生产质量。
- Knowledge Base 的 Embedding Profile 记录模型和维度。更换模型必须新建 Profile 并重建索引。
- 向量库是租户级配置，Embedding Profile 绑定向量库、维度、距离度量和索引参数。
- PostgreSQL 始终保存文档、Chunk 文本和权限元数据；选择外部向量库时，只有向量与过滤字段写入外部集合。
- 向量适配器统一实现建索引、批量写入、过滤检索、按文档版本删除和健康检查。
- `RAG_PLUGIN_MODULES` 可加载业务扩展模块，注册文档解析器、命名切片策略或对象存储实现。

国内模型网关可通过各厂商兼容地址或企业统一网关接入；仓库不写死供应商、模型名和价格。向量库配置与支持矩阵见 [Vector Stores](docs/vector-stores.md)。

## APIs

- 管理 API：`/api/v1/tenants`、`/api/v1/members`、`/api/v1/knowledge-bases/{id}/grants`、`/api/v1/audit-events`、`/api/v1/auth/api-keys`、`/api/v1/usage`，以及 `/api/v1/knowledge-bases`、`/documents`、`/providers`、`/vector-backends`、`/rag-apps`、`/evaluation-datasets`
- 文档版本：`GET /api/v1/documents/{id}/versions`、`POST /api/v1/documents/{id}/versions/upload`、`POST /api/v1/documents/{id}/refresh`
- 原生流式问答：`POST /api/v1/chat`，事件为 `retrieval`、`token`、`done`、`error`；配置模型时 `token` 直接来自 Provider 流
- 兼容接口：`POST /v1/chat/completions`，`model` 使用已发布 RAG App 的 slug
- 完整引用：`GET /api/v1/messages/{message_id}/citations`
- 健康检查：`/health/live`、`/health/ready`

API Key 只在创建时返回一次，数据库仅保存 SHA-256 摘要。浏览器使用 HttpOnly Session Cookie。

原生聊天通过 `conversation_id` 续接历史消息，`retrieval_config.history_messages` 控制进入模型上下文的最近消息数，默认 12、最大 50。OpenAI-compatible 接口使用请求中最后一条用户消息之前的 `user`/`assistant` 消息作为历史上下文。

删除文档或知识库后，active version 会在请求内立即失效。API 在同一数据库事务写入 outbox，独立 dispatcher 至少一次派发任务，因此 Redis 在提交瞬间不可用也不会丢任务。Worker 随后幂等清理对象存储原文件、外部向量、Chunk 和关联引用。

## Production

<!-- scaffold:helm:start -->

Helm Chart 位于 `deploy/helm/rag-scaffolding`。
<!-- scaffold:helm:end -->

生产环境必须提供：

- PostgreSQL 17 + pgvector，迁移账号与非表所有者运行账号分离
- Redis、S3-compatible Object Storage 和外部模型服务

<!-- scaffold:clamav:start -->

- ClamAV 文件扫描服务

<!-- scaffold:clamav:end -->
<!-- scaffold:helm:start -->

- 名为 `rag-scaffolding-secrets` 的 Kubernetes Secret，键名见 `values.yaml`

<!-- scaffold:helm:end -->

- Ingress TLS、OIDC issuer/client、稳定的 `RAG_SECRET_KEY` 和 Fernet `RAG_ENCRYPTION_KEY`

数据库运行账号不能拥有表，否则 PostgreSQL 表所有者会绕过普通 RLS。部署后用两个租户的真实运行账号执行隔离测试。

API 和 Worker 在 `RAG_ENV=production` 时会拒绝默认 JWT 密钥、空或非法 Fernet 密钥、SQLite、自动建表、非 HTTPS 前端地址和通配 CORS。迁移进程只读取数据库配置，不触发运行时校验。

## Quality Commands

```bash
make lint
make test
make test-e2e
make test-full-stack
docker compose config --quiet
<!-- scaffold:helm:start -->
helm lint deploy/helm/rag-scaffolding
<!-- scaffold:helm:end -->
```

`make test-e2e` 启动隔离的真实 FastAPI/SQLite 与 Next.js 服务，并用浏览器完成租户初始化、知识库、应用和流式问答链路。`make test-full-stack` 使用专用 PostgreSQL、Redis、MinIO 和 Celery Worker，主动中断 Redis/MinIO 后验证 outbox 与任务重试恢复；测试结束会删除专用容器和卷。

CI 还会从空 PostgreSQL 运行迁移，用非 owner 账号执行双租户 RLS 测试，并生成默认/最小两套 Copier 项目。

推送 `vX.Y.Z` tag 会构建并发布 API、Worker
<!-- scaffold:web:start -->

、Web
<!-- scaffold:web:end -->

镜像，附带 BuildKit provenance/SBOM，同时创建 GitHub Release并上传源码模板、SPDX JSON
<!-- scaffold:helm:start -->

和 Helm Chart
<!-- scaffold:helm:end -->

。

详细边界和数据流见 [Architecture](docs/architecture.md)，安全要求见 [Security](SECURITY.md)。
