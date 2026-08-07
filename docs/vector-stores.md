# Vector Stores

向量数据库不是全局环境变量，而是租户级资源。管理员先创建 Vector Backend，再创建绑定该后端的 Embedding Profile，最后在 Knowledge Base 上选择 Profile。这样同一套部署可以同时服务不同团队、模型维度和向量数据库。

## Support Matrix

| Backend | 向量位置 | 租户/知识库过滤 | 索引 | 认证 |
| --- | --- | --- | --- | --- |
| pgvector | PostgreSQL `chunks.embedding` | SQL 谓词 + RLS | Profile 级 HNSW 表达式索引 | 数据库连接 |
| Qdrant | Profile 独立 Collection | Point payload filter + keyword index | HNSW | Bearer 或 `api-key` |
| Milvus | Profile 独立 Collection | Scalar expression filter + inverted index | HNSW，可用 `index_type` 覆盖 | Bearer token |
| OpenSearch | Profile 独立 Index | filtered k-NN query | `knn_vector` HNSW | Bearer、Basic 或自定义 API key header |

所有实现都支持统一的 `ensure_index`、`upsert`、`search`、`delete_version` 和 `health` 操作。PostgreSQL 全文检索是独立的 LexicalStore，默认与任意向量后端通过 RRF 融合。

## Configuration

可在 Web 的“模型与设置”页面完成配置，也可使用 API：

```json
POST /api/v1/vector-backends
{
  "name": "Production Qdrant",
  "backend_type": "qdrant",
  "endpoint": "https://qdrant.example.com",
  "api_key": "secret",
  "collection_prefix": "rag",
  "config": {
    "auth_type": "api-key",
    "timeout_seconds": 30
  }
}
```

```json
POST /api/v1/providers/embedding-profiles
{
  "name": "Chinese documents 1024d",
  "provider_id": "embedding-provider-uuid",
  "vector_backend_id": "vector-backend-uuid",
  "model": "embedding-model-name",
  "dimensions": 1024,
  "metric": "cosine",
  "index_config": {
    "m": 16,
    "ef_construction": 128
  }
}
```

外部服务地址必须能被 API 和 Worker 容器访问。在 Docker Compose 中不要填写宿主机的 `localhost`；应使用可路由的服务名或网关地址。凭证使用 `RAG_ENCRYPTION_KEY` 加密后保存，响应不会回传明文。

## Backend Options

公共 Profile 参数为 `m` 与 `ef_construction`，适配器会翻译为后端字段。还可以通过 `index_config` 传入：

| Backend | 参数 |
| --- | --- |
| pgvector | `m`, `ef_construction` |
| Qdrant | `m`, `ef_construction`, `full_scan_threshold` |
| Milvus | `index_type`, `m`, `ef_construction` |
| OpenSearch | `engine`, `m`, `ef_construction`, `shards`, `replicas` |

pgvector 的 HNSW `vector` 索引最多支持 2000 维，Profile 创建时会拒绝更大的维度。外部后端的具体上限与启用的索引类型有关，应按实际集群版本验证。

## Consistency Model

摄取先在 PostgreSQL 创建 Chunk ID，再向外部向量库执行幂等 upsert。只有全部批次成功后，`Document.active_version_id` 才切换到新版本。外部搜索返回的每个 ID 都必须再次通过 PostgreSQL 的有效版本和租户过滤，因此失败任务遗留的外部点不会进入回答。重试任务会先按 `document_version_id` 清理旧点。

删除 Vector Backend 时，如果仍有 Embedding Profile 引用它，API 返回 `409`。模型、维度或后端变化应新建 Profile 并重新摄取，避免同一索引混入不兼容向量。
