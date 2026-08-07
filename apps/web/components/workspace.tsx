"use client";

import {
  Activity,
  AppWindow,
  ArrowRight,
  BookOpen,
  Building2,
  Bot,
  Check,
  CheckCircle2,
  ChevronDown,
  CircleAlert,
  CircleDot,
  Clock3,
  Copy,
  Database,
  Eye,
  FileClock,
  FilePlus2,
  FileText,
  Gauge,
  KeyRound,
  Layers3,
  Link2,
  LogOut,
  Menu,
  MessageSquareText,
  Plus,
  Pencil,
  RefreshCw,
  Search,
  Send,
  ServerCog,
  ShieldCheck,
  ScrollText,
  Settings2,
  Trash2,
  Upload,
  X,
  UserMinus,
  UserPlus,
} from "lucide-react";
import {
  FormEvent,
  ReactNode,
  useCallback,
  useEffect,
  useRef,
  useState,
} from "react";

import { api, streamChat } from "@/lib/api";
import type {
  Citation,
  ApiKeyCreated,
  ApiKeySummary,
  AuditEvent,
  Document,
  DocumentChunks,
  EmbeddingProfile,
  Job,
  KnowledgeBase,
  KnowledgeBaseGrant,
  Member,
  Principal,
  Provider,
  RagApp,
  VectorBackend,
  VectorBackendType,
} from "@/lib/types";

type Notice = { tone: "success" | "error"; message: string };
type Notify = (message: string, tone?: Notice["tone"]) => void;

type View =
  | "overview"
  | "knowledge"
  | "apps"
  | "chat"
  | "jobs"
  | "evaluations"
  | "organization"
  | "settings";

const navigation: Array<{
  id: View;
  label: string;
  description: string;
  icon: typeof Gauge;
}> = [
  {
    id: "overview",
    label: "概览",
    description: "进度、资源与运行状态",
    icon: Gauge,
  },
  {
    id: "knowledge",
    label: "知识库",
    description: "管理语料和索引",
    icon: Database,
  },
  {
    id: "apps",
    label: "RAG 应用",
    description: "配置并发布问答应用",
    icon: AppWindow,
  },
  {
    id: "chat",
    label: "问答调试",
    description: "验证回答与引用",
    icon: MessageSquareText,
  },
  {
    id: "jobs",
    label: "摄取任务",
    description: "跟踪文档处理流水线",
    icon: FileClock,
  },
  {
    id: "evaluations",
    label: "评测",
    description: "量化检索和回答质量",
    icon: Activity,
  },
  {
    id: "organization",
    label: "组织与权限",
    description: "租户、成员、授权与审计",
    icon: ShieldCheck,
  },
  {
    id: "settings",
    label: "模型与设置",
    description: "模型、向量库和索引",
    icon: Settings2,
  },
];

export function Workspace({
  principal,
  onPrincipalChange,
}: {
  principal: Principal;
  onPrincipalChange: (principal: Principal | null) => void;
}) {
  const [view, setView] = useState<View>("overview");
  const [mobileOpen, setMobileOpen] = useState(false);
  const [knowledgeBases, setKnowledgeBases] = useState<KnowledgeBase[]>([]);
  const [apps, setApps] = useState<RagApp[]>([]);
  const [jobs, setJobs] = useState<Job[]>([]);
  const [providers, setProviders] = useState<Provider[]>([]);
  const [vectorBackends, setVectorBackends] = useState<VectorBackend[]>([]);
  const [embeddingProfiles, setEmbeddingProfiles] = useState<
    EmbeddingProfile[]
  >([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState<Notice | null>(null);
  const noticeTimer = useRef<number | null>(null);

  const notify = useCallback<Notify>((message, tone = "success") => {
    setNotice({ message, tone });
    if (noticeTimer.current) window.clearTimeout(noticeTimer.current);
    noticeTimer.current = window.setTimeout(() => setNotice(null), 4500);
  }, []);

  const refresh = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const [kbData, appData, jobData, providerData, backendData, profileData] =
        await Promise.all([
          api<KnowledgeBase[]>("/knowledge-bases"),
          api<RagApp[]>("/rag-apps"),
          api<Job[]>("/jobs"),
          api<Provider[]>("/providers"),
          api<VectorBackend[]>("/vector-backends"),
          api<EmbeddingProfile[]>("/providers/embedding-profiles"),
        ]);
      setKnowledgeBases(kbData);
      setApps(appData);
      setJobs(jobData);
      setProviders(providerData);
      setVectorBackends(backendData);
      setEmbeddingProfiles(profileData);
    } catch (caught) {
      setError(
        caught instanceof Error ? caught.message : "工作区加载失败",
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const timeout = window.setTimeout(() => void refresh(), 0);
    return () => {
      window.clearTimeout(timeout);
      if (noticeTimer.current) window.clearTimeout(noticeTimer.current);
    };
  }, [refresh]);

  async function switchTenant(tenantId: string) {
    try {
      const next = await api<Principal>(`/auth/switch/${tenantId}`, {
        method: "POST",
      });
      onPrincipalChange(next);
      await refresh();
      notify("已切换租户工作区");
    } catch (caught) {
      notify(errorMessage(caught), "error");
    }
  }

  async function logout() {
    try {
      await api("/auth/logout", { method: "POST" });
      onPrincipalChange(null);
    } catch (caught) {
      notify(errorMessage(caught), "error");
    }
  }

  const active = navigation.find((item) => item.id === view)!;
  const shared = {
    knowledgeBases,
    apps,
    jobs,
    providers,
    vectorBackends,
    embeddingProfiles,
    refresh,
    setView,
    notify,
    principal,
    onPrincipalChange,
  };

  return (
    <div className="workspace-shell">
      <aside className={`sidebar ${mobileOpen ? "mobile-open" : ""}`}>
        <div className="sidebar-head">
          <div className="wordmark compact">
            <span>R</span>
            <div>
              <b>RAG Console</b>
              <small>知识工作台</small>
            </div>
          </div>
          <button
            className="icon-button mobile-only"
            title="关闭导航"
            onClick={() => setMobileOpen(false)}
          >
            <X size={18} />
          </button>
        </div>
        <nav>
          <p className="nav-label">构建与调试</p>
          {navigation.slice(0, 4).map((item) => (
            <button
              key={item.id}
              className={view === item.id ? "active" : ""}
              onClick={() => {
                setView(item.id);
                setMobileOpen(false);
              }}
            >
              <item.icon size={18} strokeWidth={1.8} />
              {item.label}
              {item.id === "jobs" &&
                jobs.filter((job) => job.status === "failed").length > 0 && (
                  <i>{jobs.filter((job) => job.status === "failed").length}</i>
                )}
            </button>
          ))}
          <p className="nav-label secondary-label">运行与配置</p>
          {navigation.slice(4).map((item) => (
            <button
              key={item.id}
              className={view === item.id ? "active" : ""}
              onClick={() => {
                setView(item.id);
                setMobileOpen(false);
              }}
            >
              <item.icon size={18} strokeWidth={1.8} />
              {item.label}
              {item.id === "jobs" &&
                jobs.filter((job) => job.status === "failed").length > 0 && (
                  <i>{jobs.filter((job) => job.status === "failed").length}</i>
                )}
            </button>
          ))}
        </nav>
        <div className="sidebar-foot">
          <div className="user-avatar">
            {principal.display_name.slice(0, 1).toUpperCase()}
          </div>
          <div>
            <strong>{principal.display_name}</strong>
            <span>{roleLabel(principal.role)}</span>
          </div>
          <button
            className="icon-button"
            title="退出登录"
            onClick={() => void logout()}
          >
            <LogOut size={17} />
          </button>
        </div>
      </aside>

      <div className="workspace-main">
        <header className="topbar">
          <button
            className="icon-button mobile-only"
            title="打开导航"
            onClick={() => setMobileOpen(true)}
          >
            <Menu size={20} />
          </button>
          <div className="page-title">
            <p className="eyebrow">{active.label}</p>
            <h1>{active.label}</h1>
            <span>{active.description}</span>
          </div>
          <div className="topbar-actions">
            <label className="tenant-select">
              <BookOpen size={16} />
              <select
                value={principal.tenant_id}
                onChange={(event) => void switchTenant(event.target.value)}
              >
                {principal.tenants.map((tenant) => (
                  <option key={tenant.id} value={tenant.id}>
                    {tenant.name}
                  </option>
                ))}
              </select>
              <ChevronDown size={14} />
            </label>
            <button
              className="icon-button"
              title="刷新"
              onClick={() => void refresh()}
            >
              <RefreshCw size={17} />
            </button>
          </div>
        </header>
        <main className="content">
          {error && (
            <div className="alert">
              <CircleAlert size={18} />
              {error}
            </div>
          )}
          {loading ? (
            <Loading />
          ) : (
            <>
              {view === "overview" && <Overview {...shared} />}
              {view === "knowledge" && <KnowledgeView {...shared} />}
              {view === "apps" && <AppsView {...shared} />}
              {view === "chat" && <ChatView apps={apps} />}
              {view === "jobs" && (
                <JobsView jobs={jobs} refresh={refresh} notify={notify} />
              )}
              {view === "evaluations" && (
                <EvaluationView apps={apps} notify={notify} />
              )}
              {view === "organization" && (
                <OrganizationView
                  principal={principal}
                  knowledgeBases={knowledgeBases}
                  refresh={refresh}
                  notify={notify}
                  onPrincipalChange={onPrincipalChange}
                />
              )}
              {view === "settings" && <SettingsView {...shared} />}
            </>
          )}
          {notice && (
            <div className={`toast ${notice.tone}`} role="status">
              {notice.tone === "success" ? (
                <CheckCircle2 size={18} />
              ) : (
                <CircleAlert size={18} />
              )}
              <span>{notice.message}</span>
              <button
                className="icon-button"
                title="关闭提示"
                onClick={() => setNotice(null)}
              >
                <X size={15} />
              </button>
            </div>
          )}
        </main>
      </div>
    </div>
  );
}

function Overview({
  knowledgeBases,
  apps,
  jobs,
  providers,
  vectorBackends,
  embeddingProfiles,
  setView,
}: {
  knowledgeBases: KnowledgeBase[];
  apps: RagApp[];
  jobs: Job[];
  providers: Provider[];
  vectorBackends: VectorBackend[];
  embeddingProfiles: EmbeddingProfile[];
  setView: (view: View) => void;
}) {
  const ready = jobs.filter((job) => job.status === "ready").length;
  const active = jobs.filter(
    (job) => !["ready", "failed", "cancelled"].includes(job.status),
  ).length;
  const setupSteps: Array<{
    title: string;
    description: string;
    done: boolean;
    view: View;
    action: string;
  }> = [
    {
      title: "准备索引配置",
      description: "选择模型服务、向量库并组合为向量模型配置",
      done: embeddingProfiles.length > 0 || knowledgeBases.length > 0,
      view: "settings",
      action: "配置模型与向量库",
    },
    {
      title: "创建知识库",
      description: "确定切片大小，并绑定同一套索引配置",
      done: knowledgeBases.length > 0,
      view: "knowledge",
      action: "创建知识库",
    },
    {
      title: "添加文档",
      description: "上传文件或抓取网页，等待摄取任务完成",
      done: ready > 0,
      view: "knowledge",
      action: "添加内容",
    },
    {
      title: "创建并发布应用",
      description: "绑定知识库、检索参数和生成模型",
      done: apps.some((app) => app.published),
      view: "apps",
      action: "创建应用",
    },
  ];
  const completed = setupSteps.filter((step) => step.done).length;
  const next = setupSteps.find((step) => !step.done);
  const recentJobs = jobs.slice(0, 4);

  return (
    <div className="view-stack">
      <section className="setup-board">
        <div className="setup-intro">
          <p className="eyebrow">工作区启动清单</p>
          <h2>{next ? `下一步：${next.title}` : "第一条 RAG 链路已经就绪"}</h2>
          <p>
            {next
              ? next.description
              : "可以进入问答调试，用真实问题检查召回内容和引用。"}
          </p>
          <button
            className="primary-button small"
            onClick={() => setView(next?.view ?? "chat")}
          >
            {next?.action ?? "开始问答调试"}
            <ArrowRight size={16} />
          </button>
        </div>
        <div className="setup-status">
          <div className="setup-progress-head">
            <span>链路完成度</span>
            <strong>
              {completed} / {setupSteps.length}
            </strong>
          </div>
          <div className="setup-progress-track">
            <i style={{ width: `${(completed / setupSteps.length) * 100}%` }} />
          </div>
          <div className="setup-steps">
            {setupSteps.map((step, index) => (
              <button key={step.title} onClick={() => setView(step.view)}>
                <span className={step.done ? "done" : ""}>
                  {step.done ? <Check size={14} /> : index + 1}
                </span>
                <small>{step.title}</small>
              </button>
            ))}
          </div>
        </div>
      </section>

      <section className="summary-strip">
        <Metric
          label="知识库"
          value={knowledgeBases.length}
          note={knowledgeBases.length ? "正在使用" : "等待创建"}
          icon={<Database />}
        />
        <Metric
          label="已发布应用"
          value={apps.filter((app) => app.published).length}
          note={`共 ${apps.length} 个应用`}
          icon={<AppWindow />}
        />
        <Metric
          label="完成摄取"
          value={ready}
          note={`${active} 个处理中`}
          icon={<FileClock />}
        />
        <Metric
          label="模型端点"
          value={providers.length}
          note={`${vectorBackends.length} 个向量库配置`}
          icon={<ServerCog />}
        />
      </section>
      <div className="overview-grid">
        <section className="band">
          <SectionTitle
            eyebrow="最近任务"
            title="文档摄取"
            description="查看文件从排队、解析到写入向量库的状态。"
          />
          {recentJobs.length ? (
            <div className="recent-list">
              {recentJobs.map((job) => (
                <button key={job.id} onClick={() => setView("jobs")}>
                  <span className="recent-icon">
                    {job.status === "ready" ? (
                      <CheckCircle2 size={17} />
                    ) : job.status === "failed" ? (
                      <CircleAlert size={17} />
                    ) : (
                      <Clock3 size={17} />
                    )}
                  </span>
                  <span className="grow">
                    <strong>摄取任务 · {job.id.slice(0, 8)}</strong>
                    <small>
                      {job.stage} · {formatDate(job.created_at)}
                    </small>
                  </span>
                  <Status value={job.status} />
                </button>
              ))}
            </div>
          ) : (
            <Empty
              icon={<FileClock />}
              title="还没有摄取任务"
              description="上传第一份文档后，处理状态会显示在这里。"
            />
          )}
        </section>

        <section className="band">
          <SectionTitle
            eyebrow="运行状态"
            title="服务与资源"
            description="当前租户可用的基础组件。"
          />
          <div className="health-list">
            <span>
              <i className="health-dot ok" />
              <b>API 与数据库</b>
              <small>运行正常</small>
            </span>
            <span>
              <i className="health-dot ok" />
              <b>模型端点</b>
              <small>{providers.length || "本地回退"}</small>
            </span>
            <span>
              <i className={`health-dot ${active ? "working" : "ok"}`} />
              <b>任务队列</b>
              <small>{active ? `${active} 个运行中` : "空闲"}</small>
            </span>
          </div>
          <button className="text-button" onClick={() => setView("settings")}>
            查看模型与存储配置
            <ArrowRight size={15} />
          </button>
        </section>
      </div>
    </div>
  );
}

function KnowledgeView({
  knowledgeBases,
  embeddingProfiles,
  refresh,
  notify,
}: {
  knowledgeBases: KnowledgeBase[];
  embeddingProfiles: EmbeddingProfile[];
  refresh: () => Promise<void>;
  notify: Notify;
}) {
  const [showCreate, setShowCreate] = useState(!knowledgeBases.length);
  const [selected, setSelected] = useState(knowledgeBases[0]?.id ?? "");
  const [ingestMode, setIngestMode] = useState<"file" | "url">("file");
  const [documents, setDocuments] = useState<Document[]>([]);
  const [documentsLoading, setDocumentsLoading] = useState(false);
  const [previewDocument, setPreviewDocument] = useState<Document | null>(null);
  const [documentChunks, setDocumentChunks] = useState<DocumentChunks | null>(
    null,
  );
  const [chunksLoading, setChunksLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const selectedId = selected || knowledgeBases[0]?.id || "";
  const selectedKnowledgeBase = knowledgeBases.find(
    (item) => item.id === selectedId,
  );

  const loadDocuments = useCallback(async () => {
    if (!selectedId) {
      setDocuments([]);
      return;
    }
    setDocumentsLoading(true);
    try {
      setDocuments(
        await api<Document[]>(`/knowledge-bases/${selectedId}/documents`),
      );
    } catch (caught) {
      notify(errorMessage(caught), "error");
    } finally {
      setDocumentsLoading(false);
    }
  }, [notify, selectedId]);

  useEffect(() => {
    const timeout = window.setTimeout(() => void loadDocuments(), 0);
    return () => window.clearTimeout(timeout);
  }, [loadDocuments]);

  useEffect(() => {
    if (!previewDocument) return;
    function closeOnEscape(event: KeyboardEvent) {
      if (event.key === "Escape") setPreviewDocument(null);
    }
    document.addEventListener("keydown", closeOnEscape);
    return () => document.removeEventListener("keydown", closeOnEscape);
  }, [previewDocument]);

  async function create(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    const form = new FormData(event.currentTarget);
    try {
      const created = await api<KnowledgeBase>("/knowledge-bases", {
        method: "POST",
        body: JSON.stringify({
          name: form.get("name"),
          description: form.get("description"),
          embedding_profile_id: form.get("embedding_profile_id") || null,
          chunk_strategy: form.get("chunk_strategy"),
          chunk_size: Number(form.get("chunk_size")),
          chunk_overlap: Number(form.get("chunk_overlap")),
        }),
      });
      setSelected(created.id);
      setShowCreate(false);
      notify(`知识库“${created.name}”已创建`);
      await refresh();
    } catch (caught) {
      notify(errorMessage(caught), "error");
    } finally {
      setBusy(false);
    }
  }

  async function upload(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!selectedId) return;
    setBusy(true);
    const data = new FormData(event.currentTarget);
    try {
      await api(`/knowledge-bases/${selectedId}/documents/upload`, {
        method: "POST",
        body: data,
      });
      event.currentTarget.reset();
      notify("文件已加入摄取队列，可在下方或任务页查看状态");
      await Promise.all([refresh(), loadDocuments()]);
    } catch (caught) {
      notify(errorMessage(caught), "error");
    } finally {
      setBusy(false);
    }
  }

  async function addUrl(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!selectedId) return;
    setBusy(true);
    const data = new FormData(event.currentTarget);
    try {
      await api(`/knowledge-bases/${selectedId}/documents/url`, {
        method: "POST",
        body: JSON.stringify({
          url: data.get("url"),
          max_pages: Number(data.get("max_pages")),
          max_depth: Number(data.get("max_depth")),
        }),
      });
      event.currentTarget.reset();
      notify("网页抓取已加入摄取队列");
      await Promise.all([refresh(), loadDocuments()]);
    } catch (caught) {
      notify(errorMessage(caught), "error");
    } finally {
      setBusy(false);
    }
  }

  async function uploadVersion(document: Document, file: File) {
    setBusy(true);
    const data = new FormData();
    data.append("file", file);
    try {
      await api(`/documents/${document.id}/versions/upload`, {
        method: "POST",
        body: data,
      });
      notify(`文档“${document.name}”的新版本已加入摄取队列`);
      await Promise.all([refresh(), loadDocuments()]);
    } catch (caught) {
      notify(errorMessage(caught), "error");
    } finally {
      setBusy(false);
    }
  }

  async function refreshUrlDocument(document: Document) {
    setBusy(true);
    try {
      await api(`/documents/${document.id}/refresh`, {
        method: "POST",
        body: JSON.stringify({ max_pages: 20, max_depth: 1 }),
      });
      notify(`网页“${document.name}”已加入刷新队列`);
      await Promise.all([refresh(), loadDocuments()]);
    } catch (caught) {
      notify(errorMessage(caught), "error");
    } finally {
      setBusy(false);
    }
  }

  async function removeDocument(document: Document) {
    if (!window.confirm(`确定删除“${document.name}”吗？相关检索内容将失效。`)) {
      return;
    }
    try {
      await api(`/documents/${document.id}`, { method: "DELETE" });
      notify(`文档“${document.name}”已删除`);
      await loadDocuments();
    } catch (caught) {
      notify(errorMessage(caught), "error");
    }
  }

  async function openChunkPreview(document: Document) {
    if (!document.active_version_id) {
      notify("文档处理完成后才能预览切片", "error");
      return;
    }
    setPreviewDocument(document);
    setDocumentChunks(null);
    setChunksLoading(true);
    try {
      setDocumentChunks(
        await api<DocumentChunks>(`/documents/${document.id}/chunks?limit=200`),
      );
    } catch (caught) {
      setPreviewDocument(null);
      notify(errorMessage(caught), "error");
    } finally {
      setChunksLoading(false);
    }
  }

  return (
    <div className="view-stack">
      <section className="band">
        <div className="section-heading action-heading">
          <SectionTitle
            eyebrow="知识资源"
            title="知识库与文档"
            description="先选择知识库，再从右侧添加和检查内容。"
          />
          <button
            className="primary-button small"
            onClick={() => setShowCreate((value) => !value)}
          >
            {showCreate ? <X size={16} /> : <Plus size={16} />}
            {showCreate ? "收起表单" : "新建知识库"}
          </button>
        </div>
        {showCreate && (
          <form className="create-panel" onSubmit={create}>
            <div className="form-intro">
              <Layers3 size={20} />
              <div>
                <strong>新建知识库</strong>
                <span>索引配置在写入文档后不应随意更换。</span>
              </div>
            </div>
            <label>
              名称
              <input name="name" required placeholder="产品与交付手册" />
            </label>
            <label>
              描述
              <input
                name="description"
                placeholder="面向客户成功团队的内部知识"
              />
            </label>
            <label>
              索引配置
              <select name="embedding_profile_id">
                <option value="">本地开发默认</option>
                {embeddingProfiles.map((profile) => (
                  <option key={profile.id} value={profile.id}>
                    {profile.name}
                  </option>
                ))}
              </select>
            </label>
            <label>
              切片策略
              <input
                name="chunk_strategy"
                defaultValue="token_window"
                pattern="[a-z][a-z0-9_]{0,39}"
                required
              />
            </label>
            <label>
              切片大小
              <input
                name="chunk_size"
                type="number"
                min="128"
                max="2048"
                defaultValue="512"
                required
              />
            </label>
            <label>
              重叠字符
              <input
                name="chunk_overlap"
                type="number"
                min="0"
                max="512"
                defaultValue="80"
                required
              />
            </label>
            <div className="form-actions">
              <button
                type="button"
                className="secondary-button"
                onClick={() => setShowCreate(false)}
              >
                取消
              </button>
              <button className="primary-button small" disabled={busy}>
                {busy ? "创建中" : "创建知识库"}
              </button>
            </div>
          </form>
        )}
        {!knowledgeBases.length ? (
          <Empty
            icon={<Database />}
            title="还没有知识库"
            description="使用上方表单创建知识库，然后添加第一份文档。"
          />
        ) : (
          <div className="knowledge-workspace">
            <aside className="knowledge-list" aria-label="知识库列表">
              <p className="list-label">知识库 {knowledgeBases.length}</p>
              {knowledgeBases.map((kb) => (
                <button
                  className={selectedId === kb.id ? "selected" : ""}
                  key={kb.id}
                  onClick={() => setSelected(kb.id)}
                >
                  <Database size={17} />
                  <span>
                    <strong>{kb.name}</strong>
                    <small>{kb.description || "暂无描述"}</small>
                  </span>
                  <ArrowRight size={15} />
                </button>
              ))}
            </aside>

            {selectedKnowledgeBase && (
              <div className="knowledge-detail">
                <header className="resource-head">
                  <div>
                    <div className="title-line">
                      <h3>{selectedKnowledgeBase.name}</h3>
                      <Status value={selectedKnowledgeBase.status} />
                    </div>
                    <p>{selectedKnowledgeBase.description || "暂无描述"}</p>
                  </div>
                  <dl>
                    <div>
                      <dt>策略</dt>
                      <dd>{selectedKnowledgeBase.chunk_strategy}</dd>
                    </div>
                    <div>
                      <dt>切片</dt>
                      <dd>
                        {selectedKnowledgeBase.chunk_size} /{" "}
                        {selectedKnowledgeBase.chunk_overlap}
                      </dd>
                    </div>
                    <div>
                      <dt>索引配置</dt>
                      <dd>
                        {embeddingProfiles.find(
                          (profile) =>
                            profile.id ===
                            selectedKnowledgeBase.embedding_profile_id,
                        )?.name || "本地默认"}
                      </dd>
                    </div>
                    <div>
                      <dt>文档</dt>
                      <dd>{documents.length}</dd>
                    </div>
                  </dl>
                </header>

                <div className="resource-toolbar">
                  <div className="segmented-control" aria-label="添加内容方式">
                    <button
                      className={ingestMode === "file" ? "active" : ""}
                      onClick={() => setIngestMode("file")}
                    >
                      <Upload size={15} />
                      上传文件
                    </button>
                    <button
                      className={ingestMode === "url" ? "active" : ""}
                      onClick={() => setIngestMode("url")}
                    >
                      <Link2 size={15} />
                      抓取网页
                    </button>
                  </div>
                </div>

                {ingestMode === "file" ? (
                  <form className="ingest-form" onSubmit={upload}>
                    <div className="ingest-copy">
                      <FilePlus2 size={21} />
                      <span>
                        <strong>选择要加入此知识库的文件</strong>
                        <small>
                          支持 PDF、Office、Markdown、HTML、TXT，最大 50 MB
                        </small>
                      </span>
                    </div>
                    <input name="file" type="file" required />
                    <button className="primary-button small" disabled={busy}>
                      {busy ? "正在提交" : "加入摄取队列"}
                    </button>
                  </form>
                ) : (
                  <form className="ingest-form url-ingest" onSubmit={addUrl}>
                    <label className="grow">
                      起始网址
                      <input
                        name="url"
                        type="url"
                        required
                        placeholder="https://docs.example.com/start"
                      />
                    </label>
                    <label>
                      最多页面
                      <input
                        name="max_pages"
                        type="number"
                        min="1"
                        max="100"
                        defaultValue="20"
                        required
                      />
                    </label>
                    <label>
                      链接深度
                      <input
                        name="max_depth"
                        type="number"
                        min="0"
                        max="2"
                        defaultValue="1"
                        required
                      />
                    </label>
                    <button className="primary-button small" disabled={busy}>
                      {busy ? "正在提交" : "开始抓取"}
                    </button>
                  </form>
                )}

                <div className="document-section">
                  <div className="document-heading">
                    <div>
                      <p className="eyebrow">已添加内容</p>
                      <h3>文档</h3>
                    </div>
                    <button
                      className="icon-button"
                      title="刷新文档列表"
                      onClick={() => void loadDocuments()}
                    >
                      <RefreshCw size={16} />
                    </button>
                  </div>
                  {documentsLoading ? (
                    <p className="inline-loading">
                      <RefreshCw size={15} /> 正在加载文档
                    </p>
                  ) : documents.length ? (
                    <div className="document-list">
                      {documents.map((document) => (
                        <div className="document-row" key={document.id}>
                          <span className="document-icon">
                            {document.source_type === "url" ? (
                              <Link2 size={17} />
                            ) : (
                              <FileText size={17} />
                            )}
                          </span>
                          <span className="grow">
                            <strong>{document.name}</strong>
                            <small>
                              {document.source_type === "url" ? "网页" : "文件"}{" "}
                              · {formatDate(document.created_at)}
                            </small>
                          </span>
                          <Status
                            value={
                              document.active_version_id
                                ? "ready"
                                : "processing"
                            }
                          />
                          {document.source_type === "url" ? (
                            <button
                              className="icon-button"
                              title="重新抓取网页"
                              disabled={busy}
                              onClick={() => void refreshUrlDocument(document)}
                            >
                              <RefreshCw size={15} />
                            </button>
                          ) : (
                            <label
                              className="icon-button"
                              title="上传新版本"
                              aria-disabled={busy}
                            >
                              <Upload size={15} />
                              <input
                                type="file"
                                hidden
                                disabled={busy}
                                onChange={(event) => {
                                  const file = event.currentTarget.files?.[0];
                                  event.currentTarget.value = "";
                                  if (file) void uploadVersion(document, file);
                                }}
                              />
                            </label>
                          )}
                          <button
                            className="icon-button"
                            title={
                              document.active_version_id
                                ? "预览切片"
                                : "处理完成后可预览"
                            }
                            disabled={!document.active_version_id}
                            onClick={() => void openChunkPreview(document)}
                          >
                            <Eye size={15} />
                          </button>
                          <button
                            className="icon-button danger-button"
                            title="删除文档"
                            onClick={() => void removeDocument(document)}
                          >
                            <Trash2 size={15} />
                          </button>
                        </div>
                      ))}
                    </div>
                  ) : (
                    <div className="small-empty">
                      <FileText size={20} />
                      <span>这个知识库还没有内容</span>
                    </div>
                  )}
                </div>
              </div>
            )}
          </div>
        )}
      </section>
      {previewDocument && (
        <div
          className="preview-backdrop"
          role="presentation"
          onMouseDown={() => setPreviewDocument(null)}
        >
          <section
            className="chunk-preview-dialog"
            role="dialog"
            aria-modal="true"
            aria-labelledby="chunk-preview-title"
            onMouseDown={(event) => event.stopPropagation()}
          >
            <header className="chunk-preview-header">
              <div>
                <p className="eyebrow">切片预览</p>
                <h2 id="chunk-preview-title">{previewDocument.name}</h2>
                <span>
                  {documentChunks
                    ? `共 ${documentChunks.total} 个切片`
                    : "正在读取切片"}
                </span>
              </div>
              <button
                className="icon-button"
                title="关闭预览"
                onClick={() => setPreviewDocument(null)}
              >
                <X size={18} />
              </button>
            </header>
            {chunksLoading ? (
              <div className="chunk-preview-loading">
                <RefreshCw size={18} /> 正在加载切片
              </div>
            ) : documentChunks?.items.length ? (
              <div className="chunk-preview-list">
                {documentChunks.items.map((chunk) => (
                  <article className="chunk-preview-item" key={chunk.id}>
                    <header>
                      <strong>切片 {chunk.ordinal + 1}</strong>
                      <span>{chunk.token_count} 个词元</span>
                    </header>
                    <p className="chunk-preview-content">{chunk.content}</p>
                    {(chunk.section || chunk.page_number !== null) && (
                      <footer>
                        {chunk.section && <span>章节：{chunk.section}</span>}
                        {chunk.page_number !== null && (
                          <span>第 {chunk.page_number} 页</span>
                        )}
                      </footer>
                    )}
                  </article>
                ))}
              </div>
            ) : (
              <div className="chunk-preview-empty">
                <FileText size={22} />
                <strong>暂时没有可预览的切片</strong>
                <span>文档可能仍在处理，完成后请刷新文档列表。</span>
              </div>
            )}
          </section>
        </div>
      )}
    </div>
  );
}

function AppsView({
  apps,
  knowledgeBases,
  providers,
  refresh,
  setView,
  notify,
}: {
  apps: RagApp[];
  knowledgeBases: KnowledgeBase[];
  providers: Provider[];
  refresh: () => Promise<void>;
  setView: (view: View) => void;
  notify: Notify;
}) {
  const [showCreate, setShowCreate] = useState(false);
  const [busy, setBusy] = useState(false);
  async function create(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    const form = new FormData(event.currentTarget);
    const provider = String(form.get("chat_provider_id") || "");
    try {
      const created = await api<RagApp>("/rag-apps", {
        method: "POST",
        body: JSON.stringify({
          name: form.get("name"),
          slug: form.get("slug"),
          knowledge_base_ids: [form.get("knowledge_base_id")],
          chat_provider_id: provider || null,
          chat_model: form.get("chat_model") || "",
          system_prompt: form.get("system_prompt"),
          retrieval_config: {
            dense_top_k: 50,
            lexical_top_k: 50,
            rerank_top_k: 30,
            final_top_k: Number(form.get("final_top_k")),
            minimum_score: Number(form.get("minimum_score")),
            history_messages: Number(form.get("history_messages")),
          },
        }),
      });
      setShowCreate(false);
      notify(`应用“${created.name}”已创建，可以发布或直接调试`);
      await refresh();
    } catch (caught) {
      notify(errorMessage(caught), "error");
    } finally {
      setBusy(false);
    }
  }
  async function publish(app: RagApp) {
    try {
      await api(`/rag-apps/${app.id}/publish`, {
        method: "POST",
        body: JSON.stringify({ published: !app.published }),
      });
      notify(app.published ? "应用已取消发布" : "应用已发布");
      await refresh();
    } catch (caught) {
      notify(errorMessage(caught), "error");
    }
  }
  return (
    <div className="view-stack">
      {!knowledgeBases.length && (
        <section className="prerequisite-banner">
          <CircleDot size={20} />
          <div>
            <strong>创建应用前需要至少一个知识库</strong>
            <span>知识库提供应用可检索的内容范围。</span>
          </div>
          <button
            className="secondary-button"
            onClick={() => setView("knowledge")}
          >
            前往知识库
            <ArrowRight size={15} />
          </button>
        </section>
      )}
      <section className="band">
        <div className="section-heading action-heading">
          <SectionTitle
            eyebrow="应用交付"
            title="RAG 应用"
            description="将知识库、检索策略、回答规则和生成模型组合为可发布应用。"
          />
          <button
            className="primary-button small"
            disabled={!knowledgeBases.length}
            onClick={() => setShowCreate((value) => !value)}
          >
            {showCreate ? <X size={16} /> : <Plus size={16} />}
            {showCreate ? "收起表单" : "新建应用"}
          </button>
        </div>
        {showCreate && (
          <form className="app-create-form" onSubmit={create}>
            <div className="form-section-heading">
              <span>01</span>
              <div>
                <strong>应用信息</strong>
                <small>名称用于展示，标识用于 API 调用。</small>
              </div>
            </div>
            <div className="form-section-fields">
              <label>
                应用名称
                <input name="name" required placeholder="交付知识助手" />
              </label>
              <label>
                应用标识
                <input
                  name="slug"
                  required
                  pattern="[a-z0-9][a-z0-9-]{1,98}[a-z0-9]"
                  placeholder="delivery-assistant"
                />
              </label>
            </div>
            <div className="form-section-heading">
              <span>02</span>
              <div>
                <strong>检索与生成</strong>
                <small>开发环境可使用本地提取式回答，无需模型密钥。</small>
              </div>
            </div>
            <div className="form-section-fields">
              <label>
                知识库
                <select name="knowledge_base_id">
                  {knowledgeBases.map((kb) => (
                    <option key={kb.id} value={kb.id}>
                      {kb.name}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                生成端点
                <select name="chat_provider_id">
                  <option value="">本地提取式回退</option>
                  {providers
                    .filter((item) => item.capabilities.includes("chat"))
                    .map((item) => (
                      <option key={item.id} value={item.id}>
                        {item.name}
                      </option>
                    ))}
                </select>
              </label>
              <label>
                模型名
                <input name="chat_model" placeholder="由端点提供" />
              </label>
              <label>
                返回片段数
                <input
                  name="final_top_k"
                  type="number"
                  min="1"
                  max="30"
                  defaultValue="8"
                  required
                />
              </label>
              <label>
                最低相关度
                <input
                  name="minimum_score"
                  type="number"
                  min="0"
                  max="1"
                  step="0.01"
                  defaultValue="0.05"
                  required
                />
              </label>
              <label>
                历史消息数
                <input
                  name="history_messages"
                  type="number"
                  min="0"
                  max="50"
                  defaultValue="12"
                  required
                />
              </label>
              <label className="full-field">
                回答规则
                <textarea
                  name="system_prompt"
                  rows={3}
                  defaultValue="仅根据提供的上下文回答，并为结论标注来源。"
                />
              </label>
            </div>
            <div className="form-actions">
              <button
                className="secondary-button"
                type="button"
                onClick={() => setShowCreate(false)}
              >
                取消
              </button>
              <button className="primary-button small" disabled={busy}>
                {busy ? "正在保存" : "保存应用"}
              </button>
            </div>
          </form>
        )}
        {apps.length ? (
          <div className="app-list">
            {apps.map((app) => (
              <article className="app-row" key={app.id}>
                <div className="app-icon">
                  <Bot size={20} />
                </div>
                <div className="grow">
                  <div className="title-line">
                    <h3>{app.name}</h3>
                    <Status value={app.published ? "published" : "draft"} />
                  </div>
                  <p className="mono">
                    /{app.slug} · v{app.version}
                  </p>
                </div>
                <div className="app-meta">
                  <span>{app.knowledge_base_ids.length} 个知识库</span>
                  <span>{app.chat_model || "本地提取式回答"}</span>
                </div>
                <div className="row-actions">
                  <button
                    className="secondary-button"
                    onClick={() => setView("chat")}
                  >
                    <MessageSquareText size={15} />
                    调试
                  </button>
                  <button
                    className="secondary-button"
                    onClick={() => void publish(app)}
                  >
                    {app.published ? "取消发布" : "发布"}
                  </button>
                </div>
              </article>
            ))}
          </div>
        ) : (
          <Empty
            icon={<AppWindow />}
            title="还没有 RAG 应用"
            description="先创建知识库，再把检索配置发布成应用。"
          />
        )}
      </section>
    </div>
  );
}

interface ChatMessage {
  role: "user" | "assistant";
  content: string;
  citations?: Citation[];
}

function ChatView({ apps }: { apps: RagApp[] }) {
  const [appId, setAppId] = useState(apps[0]?.id ?? "");
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [busy, setBusy] = useState(false);
  const [selectedCitation, setSelectedCitation] = useState<Citation | null>(
    null,
  );
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const selectedAppId = appId || apps[0]?.id || "";
  async function send(event: FormEvent) {
    event.preventDefault();
    const question = inputRef.current?.value.trim();
    if (!question || !selectedAppId || busy) return;
    inputRef.current!.value = "";
    setMessages((current) => [
      ...current,
      { role: "user", content: question },
      { role: "assistant", content: "", citations: [] },
    ]);
    setBusy(true);
    try {
      await streamChat(selectedAppId, question, conversationId, {
        onToken: (token) =>
          setMessages((current) =>
            current.map((message, index) =>
              index === current.length - 1
                ? { ...message, content: message.content + token }
                : message,
            ),
          ),
        onCitations: (citations) =>
          setMessages((current) =>
            current.map((message, index) =>
              index === current.length - 1
                ? { ...message, citations: citations as Citation[] }
                : message,
            ),
          ),
        onDone: (payload) => setConversationId(payload.conversation_id),
      });
    } catch (caught) {
      setMessages((current) =>
        current.map((message, index) =>
          index === current.length - 1
            ? {
                ...message,
                content: caught instanceof Error ? caught.message : "请求失败",
              }
            : message,
        ),
      );
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="chat-layout">
      <div className="chat-main">
        <div className="chat-toolbar">
          <label>
            应用
            <select
              value={selectedAppId}
              onChange={(event) => {
                setAppId(event.target.value);
                setMessages([]);
                setConversationId(null);
              }}
            >
              {apps.map((app) => (
                <option value={app.id} key={app.id}>
                  {app.name}
                  {app.published ? "" : "（草稿）"}
                </option>
              ))}
            </select>
          </label>
          <span className="trace-state">
            <i />
            链路追踪已启用
          </span>
        </div>
        <div className="messages">
          {!messages.length && (
            <Empty
              icon={<MessageSquareText />}
              title="检索调试台"
              description="输入一个问题，查看生成答案及实际召回的证据。"
            />
          )}
          {messages.map((message, index) => (
            <div className={`message ${message.role}`} key={index}>
              <span className="message-role">
                {message.role === "user" ? "你" : "RAG"}
              </span>
              <div>
                <p>{message.content || "正在组织证据…"}</p>
                {message.citations && message.citations.length > 0 && (
                  <div className="citation-chips">
                    {message.citations.map((citation) => (
                      <button
                        key={citation.chunk_id}
                        onClick={() => setSelectedCitation(citation)}
                      >
                        [{citation.ordinal}] {citation.document_name}
                      </button>
                    ))}
                  </div>
                )}
              </div>
            </div>
          ))}
        </div>
        <form className="composer" onSubmit={send}>
          <textarea
            ref={inputRef}
            rows={2}
            placeholder={
              apps.length ? "询问已摄取的企业知识…" : "请先创建 RAG 应用"
            }
            disabled={!apps.length || busy}
            onKeyDown={(event) => {
              if (event.key === "Enter" && !event.shiftKey) {
                event.preventDefault();
                event.currentTarget.form?.requestSubmit();
              }
            }}
          />
          <button
            className="send-button"
            disabled={!apps.length || busy}
            title="发送"
          >
            <Send size={18} />
          </button>
        </form>
      </div>
      <aside className="evidence-panel">
        <div className="evidence-head">
          <div>
            <p className="eyebrow">证据</p>
            <h2>证据详情</h2>
          </div>
          {selectedCitation && (
            <button
              className="icon-button"
              title="关闭"
              onClick={() => setSelectedCitation(null)}
            >
              <X size={17} />
            </button>
          )}
        </div>
        {selectedCitation ? (
          <div className="evidence-body">
            <span className="citation-index">[{selectedCitation.ordinal}]</span>
            <h3>{selectedCitation.document_name}</h3>
            <p className="evidence-meta">
              {selectedCitation.section || "文档片段"}
              {selectedCitation.page_number
                ? ` · 第 ${selectedCitation.page_number} 页`
                : ""}
            </p>
            <blockquote>{selectedCitation.quote}</blockquote>
            <p className="mono">相关度 {selectedCitation.score.toFixed(4)}</p>
          </div>
        ) : (
          <div className="evidence-empty">
            <Search size={22} />
            <p>点击答案后的引用查看原文片段和检索分数。</p>
          </div>
        )}
      </aside>
    </section>
  );
}

function JobsView({
  jobs,
  refresh,
  notify,
}: {
  jobs: Job[];
  refresh: () => Promise<void>;
  notify: Notify;
}) {
  async function retry(job: Job) {
    try {
      await api(`/jobs/${job.id}/retry`, { method: "POST" });
      notify("任务已重新加入队列");
      await refresh();
    } catch (caught) {
      notify(errorMessage(caught), "error");
    }
  }
  return (
    <section className="band">
      <SectionTitle
        eyebrow="摄取流水线"
        title="摄取任务"
        description="解析、切片、向量化与索引的持久化状态。"
      />
      {jobs.length ? (
        <div className="data-table jobs-table">
          <div className="table-head">
            <span>任务</span>
            <span>阶段</span>
            <span>进度</span>
            <span>尝试</span>
            <span />
          </div>
          {jobs.map((job) => (
            <div className="table-row" key={job.id}>
              <span>
                <b className="mono">{job.id.slice(0, 8)}</b>
                <small>{formatDate(job.created_at)}</small>
              </span>
              <span>
                <Status value={job.status} />
                <small>{job.error_message}</small>
              </span>
              <span>
                <div className="progress">
                  <i style={{ width: `${job.progress * 100}%` }} />
                </div>
                <small>{Math.round(job.progress * 100)}%</small>
              </span>
              <span>{job.attempts}</span>
              <span>
                {job.status === "failed" && (
                  <button
                    className="icon-button"
                    title="重试"
                    onClick={() => void retry(job)}
                  >
                    <RefreshCw size={16} />
                  </button>
                )}
              </span>
            </div>
          ))}
        </div>
      ) : (
        <Empty
          icon={<FileClock />}
          title="还没有任务"
          description="上传文档后可以在这里跟踪每个处理阶段。"
        />
      )}
    </section>
  );
}

function EvaluationView({ apps, notify }: { apps: RagApp[]; notify: Notify }) {
  const [datasets, setDatasets] = useState<
    Array<{ id: string; name: string; description: string }>
  >([]);
  const [result, setResult] = useState<Record<string, number> | null>(null);
  const load = useCallback(
    () => api<typeof datasets>("/evaluation-datasets").then(setDatasets),
    [],
  );
  useEffect(() => {
    void load().catch((caught) => notify(errorMessage(caught), "error"));
  }, [load, notify]);
  async function create(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const values = Object.fromEntries(new FormData(event.currentTarget));
    try {
      await api("/evaluation-datasets", {
        method: "POST",
        body: JSON.stringify(values),
      });
      event.currentTarget.reset();
      notify("评测集已创建");
      await load();
    } catch (caught) {
      notify(errorMessage(caught), "error");
    }
  }
  async function run(datasetId: string) {
    if (!apps[0]) return;
    try {
      const response = await api<{ metrics: Record<string, number> }>(
        `/evaluation-datasets/${datasetId}/runs`,
        { method: "POST", body: JSON.stringify({ rag_app_id: apps[0].id }) },
      );
      setResult(response.metrics);
      notify("评测运行完成");
    } catch (caught) {
      notify(errorMessage(caught), "error");
    }
  }
  return (
    <div className="view-stack">
      <section className="band">
        <SectionTitle
          eyebrow="评测"
          title="离线评测集"
          description="用版本化问题集量化每次检索配置变更。"
        />
        <form className="inline-form" onSubmit={create}>
          <label>
            名称
            <input name="name" required placeholder="交付手册回归集" />
          </label>
          <label className="grow">
            描述
            <input name="description" placeholder="发布前检索质量门禁" />
          </label>
          <button className="primary-button small">
            <Plus size={16} />
            创建
          </button>
        </form>
        {datasets.length ? (
          <div className="app-list">
            {datasets.map((dataset) => (
              <article className="app-row" key={dataset.id}>
                <div className="app-icon">
                  <Activity size={20} />
                </div>
                <div className="grow">
                  <h3>{dataset.name}</h3>
                  <p>{dataset.description || "暂无描述"}</p>
                </div>
                <button
                  className="secondary-button"
                  disabled={!apps.length}
                  onClick={() => void run(dataset.id)}
                >
                  运行首个应用
                </button>
              </article>
            ))}
          </div>
        ) : (
          <Empty
            icon={<Activity />}
            title="还没有评测集"
            description="创建数据集后，通过 API 添加问题、期望答案和相关文档。"
          />
        )}
      </section>
      {result && (
        <section className="summary-strip eval-results">
          {Object.entries(result).map(([key, value]) => (
            <Metric
              key={key}
              label={key.replaceAll("_", " ")}
              value={typeof value === "number" ? value.toFixed(3) : value}
              note="最近一次运行"
              icon={<Activity />}
            />
          ))}
        </section>
      )}
    </div>
  );
}

function OrganizationView({
  principal,
  knowledgeBases,
  refresh,
  notify,
  onPrincipalChange,
}: {
  principal: Principal;
  knowledgeBases: KnowledgeBase[];
  refresh: () => Promise<void>;
  notify: Notify;
  onPrincipalChange: (principal: Principal | null) => void;
}) {
  type OrganizationTab = "tenant" | "members" | "access" | "keys" | "audit";
  const [tab, setTab] = useState<OrganizationTab>("tenant");
  const [members, setMembers] = useState<Member[]>([]);
  const [grants, setGrants] = useState<KnowledgeBaseGrant[]>([]);
  const [keys, setKeys] = useState<ApiKeySummary[]>([]);
  const [audit, setAudit] = useState<AuditEvent[]>([]);
  const [selectedKb, setSelectedKb] = useState(knowledgeBases[0]?.id ?? "");
  const [busy, setBusy] = useState(false);
  const [createdKey, setCreatedKey] = useState<ApiKeyCreated | null>(null);
  const canAdmin = principal.role === "owner" || principal.role === "admin";
  const currentTenant = principal.tenants.find(
    (tenant) => tenant.id === principal.tenant_id,
  );
  const activeKnowledgeBaseId = knowledgeBases.some((item) => item.id === selectedKb)
    ? selectedKb
    : knowledgeBases[0]?.id ?? "";

  const loadMembers = useCallback(async () => {
    try {
      setMembers(await api<Member[]>("/members"));
    } catch (caught) {
      notify(errorMessage(caught), "error");
    }
  }, [notify]);

  const loadAdminData = useCallback(async () => {
    if (!canAdmin) return;
    try {
      const [keyData, auditData] = await Promise.all([
        api<ApiKeySummary[]>("/auth/api-keys"),
        api<AuditEvent[]>("/audit-events?limit=100"),
      ]);
      setKeys(keyData);
      setAudit(auditData);
    } catch (caught) {
      notify(errorMessage(caught), "error");
    }
  }, [canAdmin, notify]);

  const loadGrants = useCallback(async () => {
    if (!canAdmin || !activeKnowledgeBaseId) return;
    try {
      setGrants(
        await api<KnowledgeBaseGrant[]>(
          `/knowledge-bases/${activeKnowledgeBaseId}/grants`,
        ),
      );
    } catch (caught) {
      notify(errorMessage(caught), "error");
    }
  }, [activeKnowledgeBaseId, canAdmin, notify]);

  useEffect(() => {
    const timeout = window.setTimeout(() => {
      void loadMembers();
      void loadAdminData();
    }, 0);
    return () => window.clearTimeout(timeout);
  }, [loadAdminData, loadMembers, principal.tenant_id]);

  useEffect(() => {
    const timeout = window.setTimeout(() => void loadGrants(), 0);
    return () => window.clearTimeout(timeout);
  }, [loadGrants]);

  async function submit(
    event: FormEvent<HTMLFormElement>,
    action: () => Promise<void>,
  ) {
    event.preventDefault();
    setBusy(true);
    try {
      await action();
    } catch (caught) {
      notify(errorMessage(caught), "error");
    } finally {
      setBusy(false);
    }
  }

  async function createTenant(event: FormEvent<HTMLFormElement>) {
    await submit(event, async () => {
      const form = new FormData(event.currentTarget);
      const tenant = await api<{ id: string }>("/tenants", {
        method: "POST",
        body: JSON.stringify({
          name: form.get("name"),
          slug: form.get("slug"),
        }),
      });
      const next = await api<Principal>(`/auth/switch/${tenant.id}`, {
        method: "POST",
      });
      onPrincipalChange(next);
      await refresh();
      notify("已创建并切换到新租户");
      event.currentTarget.reset();
    });
  }

  async function updateTenant(event: FormEvent<HTMLFormElement>) {
    await submit(event, async () => {
      const form = new FormData(event.currentTarget);
      await api("/tenants/current", {
        method: "PATCH",
        body: JSON.stringify({ name: form.get("name"), slug: form.get("slug") }),
      });
      const next = await api<Principal>("/auth/me");
      onPrincipalChange(next);
      notify("租户信息已更新");
    });
  }

  async function inviteMember(event: FormEvent<HTMLFormElement>) {
    await submit(event, async () => {
      const form = new FormData(event.currentTarget);
      await api<Member>("/members", {
        method: "POST",
        body: JSON.stringify({
          email: form.get("email"),
          display_name: form.get("display_name"),
          role: form.get("role"),
          temporary_password: form.get("temporary_password") || undefined,
        }),
      });
      await loadMembers();
      await loadAdminData();
      notify("成员已加入当前租户");
      event.currentTarget.reset();
    });
  }

  async function changeRole(userId: string, role: string) {
    try {
      await api(`/members/${userId}`, {
        method: "PATCH",
        body: JSON.stringify({ role }),
      });
      await loadMembers();
      await loadAdminData();
      notify("成员角色已更新");
    } catch (caught) {
      notify(errorMessage(caught), "error");
    }
  }

  async function removeMember(userId: string) {
    if (!window.confirm("确认移除这个成员？其租户访问权限会立即失效。")) return;
    try {
      await api(`/members/${userId}`, { method: "DELETE" });
      await loadMembers();
      await loadAdminData();
      notify("成员已移除");
    } catch (caught) {
      notify(errorMessage(caught), "error");
    }
  }

  async function grantAccess(event: FormEvent<HTMLFormElement>) {
    await submit(event, async () => {
      const form = new FormData(event.currentTarget);
      await api(`/knowledge-bases/${activeKnowledgeBaseId}/grants`, {
        method: "POST",
        body: JSON.stringify({ user_id: form.get("user_id"), permission: "read" }),
      });
      await loadGrants();
      await loadAdminData();
      notify("知识库访问权限已授予");
    });
  }

  async function revokeAccess(userId: string) {
    try {
      await api(`/knowledge-bases/${activeKnowledgeBaseId}/grants/${userId}`, {
        method: "DELETE",
      });
      await loadGrants();
      await loadAdminData();
      notify("知识库访问权限已撤销");
    } catch (caught) {
      notify(errorMessage(caught), "error");
    }
  }

  async function createKey(event: FormEvent<HTMLFormElement>) {
    await submit(event, async () => {
      const form = new FormData(event.currentTarget);
      const key = await api<ApiKeyCreated>("/auth/api-keys", {
        method: "POST",
        body: JSON.stringify({ name: form.get("name"), scopes: ["chat:write"] }),
      });
      setCreatedKey(key);
      await loadAdminData();
      notify("API 密钥已创建，请立即复制明文");
      event.currentTarget.reset();
    });
  }

  async function revokeKey(id: string) {
    if (!window.confirm("确认撤销这个 API 密钥？撤销后无法恢复。")) return;
    try {
      await api(`/auth/api-keys/${id}`, { method: "DELETE" });
      await loadAdminData();
      notify("API 密钥已撤销");
    } catch (caught) {
      notify(errorMessage(caught), "error");
    }
  }

  async function leaveTenant() {
    if (!window.confirm("确认离开当前租户？离开后需要管理员再次邀请你才能回来。")) return;
    try {
      await api("/tenants/current/membership", { method: "DELETE" });
      onPrincipalChange(null);
    } catch (caught) {
      notify(errorMessage(caught), "error");
    }
  }

  const tabs: Array<{ id: OrganizationTab; label: string; icon: typeof Building2 }> = [
    { id: "tenant", label: "租户", icon: Building2 },
    { id: "members", label: "成员与角色", icon: UserPlus },
    { id: "access", label: "知识库授权", icon: ShieldCheck },
    { id: "keys", label: "API 密钥", icon: KeyRound },
    { id: "audit", label: "审计日志", icon: ScrollText },
  ];

  return (
    <div className="view-stack organization-view">
      <section className="org-hero">
        <div>
          <p className="eyebrow">租户管理</p>
          <h2>组织与权限工作台</h2>
          <p>租户是隔离边界，成员角色决定操作能力，知识库授权决定访客能看到的内容。</p>
        </div>
        <div className="org-hero-meta">
          <span className="status good"><i />当前租户</span>
          <strong>{currentTenant?.name ?? principal.tenant_id}</strong>
          <small>{currentTenant?.slug ?? principal.tenant_id} · {roleLabel(principal.role)}</small>
        </div>
      </section>
      <div className="org-tabs" role="tablist" aria-label="组织管理">
        {tabs.map((item) => (
          <button
            key={item.id}
            role="tab"
            aria-selected={tab === item.id}
            className={tab === item.id ? "active" : ""}
            onClick={() => setTab(item.id)}
          >
            <item.icon size={16} /> {item.label}
          </button>
        ))}
      </div>

      {tab === "tenant" && (
        <div className="organization-grid">
          <section className="band">
            <SectionTitle eyebrow="当前上下文" title="我的租户" description="同一个账号可以加入多个租户，切换后所有数据和配置都按租户重新加载。" />
            <div className="tenant-cards">
              {principal.tenants.map((tenant) => (
                <button
                  className={`tenant-card ${tenant.id === principal.tenant_id ? "selected" : ""}`}
                  key={tenant.id}
                  onClick={async () => {
                    if (tenant.id === principal.tenant_id) return;
                    const next = await api<Principal>(`/auth/switch/${tenant.id}`, { method: "POST" });
                    onPrincipalChange(next);
                    await refresh();
                    notify("已切换租户工作区");
                  }}
                >
                  <span className="tenant-card-mark"><Building2 size={18} /></span>
                  <span className="grow"><strong>{tenant.name}</strong><small>{tenant.slug}</small></span>
                  <span className="role-chip">{roleLabel(tenant.role)}</span>
                </button>
              ))}
            </div>
          </section>
          <section className="band">
            <SectionTitle eyebrow="新增边界" title="创建租户" description="创建后你会成为新租户所有者，并自动切换到新工作区。" />
            <form className="stacked-form" onSubmit={createTenant}>
              <label>租户名称<input name="name" required placeholder="华东交付团队" /></label>
              <label>租户标识（Slug）<input name="slug" required pattern="[a-z0-9][a-z0-9-]{1,78}[a-z0-9]" placeholder="east-delivery" /></label>
              <button className="primary-button small" disabled={busy}><Plus size={16} />创建并进入</button>
            </form>
          </section>
          {canAdmin && currentTenant && (
            <section className="band">
              <SectionTitle eyebrow="租户设置" title="更新当前租户" description="名称和 slug 会出现在登录、切换器和审计记录中。" />
              <form className="stacked-form" onSubmit={updateTenant}>
                <label>租户名称<input name="name" required defaultValue={currentTenant.name} /></label>
                <label>租户标识（Slug）<input name="slug" required defaultValue={currentTenant.slug} pattern="[a-z0-9][a-z0-9-]{1,78}[a-z0-9]" /></label>
                <div className="row-actions"><button className="secondary-button" disabled={busy}><Pencil size={15} />保存租户信息</button><button type="button" className="secondary-button danger-button" onClick={() => void leaveTenant()}><LogOut size={15} />离开租户</button></div>
              </form>
            </section>
          )}
          {!canAdmin && currentTenant && (
            <section className="band">
            <SectionTitle eyebrow="成员关系" title="离开当前租户" description="离开后当前账号的会话会结束，需要租户管理员再次邀请才能恢复访问。" />
              <button className="secondary-button danger-button" onClick={() => void leaveTenant()}><LogOut size={15} />离开租户</button>
            </section>
          )}
        </div>
      )}

      {tab === "members" && (
        <section className="band">
          <div className="section-heading action-heading">
            <SectionTitle eyebrow="成员列表" title={`成员（${members.length}）`} description="角色是租户级能力；所有者和管理员可以管理组织，编辑者可以构建内容，访客只能访问被授权知识库。" />
          </div>
          {canAdmin && (
            <form className="form-grid org-invite-form" onSubmit={inviteMember}>
              <label>邮箱<input name="email" type="email" required placeholder="member@company.com" /></label>
              <label>显示名称<input name="display_name" required placeholder="成员姓名" /></label>
              <label>角色<select name="role" defaultValue="viewer"><option value="viewer">访客 · 受限访问</option><option value="editor">编辑者 · 内容编辑</option><option value="admin">管理员 · 组织管理</option>{principal.role === "owner" && <option value="owner">所有者 · 全部权限</option>}</select></label>
              <label>临时密码（新账号必填）<input name="temporary_password" type="password" minLength={12} placeholder="至少 12 位" /></label>
              <div className="form-actions"><button className="primary-button small" disabled={busy}><UserPlus size={15} />邀请成员</button></div>
            </form>
          )}
          <div className="member-list">
            {members.map((member) => (
              <div className="member-row" key={member.user_id}>
                <div className="user-avatar">{member.display_name.slice(0, 1).toUpperCase()}</div>
                <div className="grow"><strong>{member.display_name}</strong><small>{member.email} · 加入于 {formatDate(member.created_at)}</small></div>
                {canAdmin ? (
                  <select value={member.role} onChange={(event) => void changeRole(member.user_id, event.target.value)} disabled={(member.user_id === principal.user_id && member.role === "owner") || (member.role === "owner" && principal.role !== "owner")} aria-label={`${member.display_name} 的角色`}>
                    <option value="viewer">访客</option><option value="editor">编辑者</option><option value="admin">管理员</option><option value="owner" disabled={principal.role !== "owner"}>所有者</option>
                  </select>
                ) : <span className="role-chip">{roleLabel(member.role)}</span>}
                {canAdmin && member.user_id !== principal.user_id && !(member.role === "owner" && principal.role !== "owner") && <button className="icon-button danger-button" title="移除成员" onClick={() => void removeMember(member.user_id)}><UserMinus size={16} /></button>}
              </div>
            ))}
          </div>
        </section>
      )}

      {tab === "access" && (
        <section className="band">
          <SectionTitle eyebrow="知识库访问" title="知识库授权" description="管理员和编辑者默认访问当前租户全部知识库；访客只有获得只读授权后才能检索和对话。" />
          {!canAdmin ? <Empty icon={<ShieldCheck />} title="需要租户管理员权限" description="你可以在这里查看自己的角色，但只有所有者和管理员能修改知识库授权。" /> : knowledgeBases.length === 0 ? <Empty icon={<Database />} title="还没有知识库" description="先在知识库工作台创建资源，再为访客授权。" /> : (
            <div className="access-layout">
              <div>
                <label>选择知识库<select value={activeKnowledgeBaseId} onChange={(event) => setSelectedKb(event.target.value)}>{knowledgeBases.map((kb) => <option key={kb.id} value={kb.id}>{kb.name}</option>)}</select></label>
                <div className="grant-callout"><ShieldCheck size={18} /><span><strong>{grants.length} 个显式授权</strong><small>当前知识库的访客访问名单</small></span></div>
              </div>
              <div>
                <form className="inline-form grant-form" onSubmit={grantAccess}>
                  <label>授予成员<select name="user_id" required defaultValue=""> <option value="" disabled>选择访客</option>{members.filter((member) => member.role === "viewer" && !grants.some((grant) => grant.user_id === member.user_id)).map((member) => <option key={member.user_id} value={member.user_id}>{member.display_name} · {member.email}</option>)}</select></label>
                  <button className="primary-button small" disabled={busy}><ShieldCheck size={15} />授予只读</button>
                </form>
                <div className="grant-list">{grants.map((grant) => <div className="grant-row" key={grant.id}><div className="grow"><strong>{grant.display_name}</strong><small>{grant.email}</small></div><span className="role-chip">只读</span><button className="icon-button danger-button" title="撤销授权" onClick={() => void revokeAccess(grant.user_id)}><Trash2 size={15} /></button></div>)}</div>
              </div>
            </div>
          )}
        </section>
      )}

      {tab === "keys" && (
        <section className="band">
          <SectionTitle eyebrow="程序化访问" title="API 密钥" description="为当前租户的服务集成创建密钥。明文只在创建时返回一次，撤销后不可恢复。" />
          {!canAdmin ? <Empty icon={<KeyRound />} title="需要租户管理员权限" description="API 密钥属于租户级凭证，只有所有者和管理员可以管理。" /> : <>
            {createdKey && <div className="secret-banner"><div><strong>新密钥：{createdKey.name}</strong><span className="mono">{createdKey.key}</span></div><button className="secondary-button small" onClick={() => void navigator.clipboard?.writeText(createdKey.key)}><Copy size={14} />复制</button><button className="icon-button" title="关闭" onClick={() => setCreatedKey(null)}><X size={15} /></button></div>}
            <form className="inline-form" onSubmit={createKey}><label>密钥名称<input name="name" required placeholder="生产聊天服务" /></label><button className="primary-button small" disabled={busy}><Plus size={15} />创建密钥</button></form>
            <div className="key-list">{keys.map((key) => <div className="key-row" key={key.id}><KeyRound size={17} /><div className="grow"><strong>{key.name}</strong><small className="mono">{key.key_prefix}•••• · 创建于 {formatDate(key.created_at)}</small></div><Status value={key.revoked_at ? "cancelled" : "secured"} />{!key.revoked_at && <button className="icon-button danger-button" title="撤销 API 密钥" onClick={() => void revokeKey(key.id)}><Trash2 size={15} /></button>}</div>)}</div>
          </>}
        </section>
      )}

      {tab === "audit" && (
        <section className="band">
          <SectionTitle eyebrow="审计记录" title="审计日志" description="组织和资源变更都会记录操作人、动作、资源与时间，便于追踪租户边界内的操作。" />
          {!canAdmin ? <Empty icon={<ScrollText />} title="需要租户管理员权限" description="审计日志包含组织级信息，只有所有者和管理员可以查看。" /> : audit.length === 0 ? <Empty icon={<ScrollText />} title="还没有审计事件" description="创建成员、知识库或 API 密钥后，操作会显示在这里。" /> : <div className="audit-list">{audit.map((event) => <div className="audit-row" key={event.id}><div className="audit-time">{formatDate(event.created_at)}</div><div className="grow"><strong>{event.action}</strong><small>{event.actor_display_name || event.actor_email || "系统"} · 资源类型：{event.resource_type}{event.resource_id ? ` · ${event.resource_id.slice(0, 8)}` : ""}</small></div><span className="mono">{Object.keys(event.details || {}).length ? JSON.stringify(event.details) : "-"}</span></div>)}</div>}
        </section>
      )}
    </div>
  );
}

function roleLabel(role: string) {
  return ({ owner: "所有者", admin: "管理员", editor: "编辑者", viewer: "访客" })[role] ?? role;
}

function SettingsView({
  providers,
  vectorBackends,
  embeddingProfiles,
  refresh,
  notify,
}: {
  providers: Provider[];
  vectorBackends: VectorBackend[];
  embeddingProfiles: EmbeddingProfile[];
  refresh: () => Promise<void>;
  notify: Notify;
}) {
  const [tab, setTab] = useState<"providers" | "vectors" | "profiles">(
    providers.length
      ? vectorBackends.length
        ? "profiles"
        : "vectors"
      : "providers",
  );
  const [showProviderSecret, setShowProviderSecret] = useState(false);
  const [showVectorSecret, setShowVectorSecret] = useState(false);
  const [backendType, setBackendType] = useState<VectorBackendType>("pgvector");
  const [health, setHealth] = useState<Record<string, boolean>>({});
  const [busy, setBusy] = useState(false);

  async function createProvider(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    const form = new FormData(event.currentTarget);
    const capabilities = [
      form.get("chat") ? "chat" : null,
      form.get("embedding") ? "embedding" : null,
    ].filter(Boolean);
    try {
      await api("/providers", {
        method: "POST",
        body: JSON.stringify({
          name: form.get("name"),
          provider_type: "openai_compatible",
          base_url: form.get("base_url"),
          api_key: form.get("api_key") || null,
          capabilities,
          extra: {},
        }),
      });
      event.currentTarget.reset();
      notify("模型端点已添加");
      await refresh();
    } catch (caught) {
      notify(errorMessage(caught), "error");
    } finally {
      setBusy(false);
    }
  }

  async function createBackend(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    const form = new FormData(event.currentTarget);
    try {
      await api("/vector-backends", {
        method: "POST",
        body: JSON.stringify({
          name: form.get("name"),
          backend_type: backendType,
          endpoint: backendType === "pgvector" ? null : form.get("endpoint"),
          api_key:
            backendType === "pgvector" ? null : form.get("api_key") || null,
          collection_prefix: form.get("collection_prefix") || "rag",
          config: { auth_type: form.get("auth_type") || "bearer" },
        }),
      });
      event.currentTarget.reset();
      setBackendType("pgvector");
      notify("向量数据库配置已添加");
      await refresh();
    } catch (caught) {
      notify(errorMessage(caught), "error");
    } finally {
      setBusy(false);
    }
  }

  async function createProfile(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    const form = new FormData(event.currentTarget);
    try {
      await api("/providers/embedding-profiles", {
        method: "POST",
        body: JSON.stringify({
          name: form.get("name"),
          provider_id: form.get("provider_id") || null,
          vector_backend_id: form.get("vector_backend_id") || null,
          model: form.get("model"),
          dimensions: Number(form.get("dimensions")),
          metric: form.get("metric"),
          index_config: {
            m: Number(form.get("m")),
            ef_construction: Number(form.get("ef_construction")),
          },
        }),
      });
      event.currentTarget.reset();
      notify("向量模型配置已创建，可在新知识库中使用");
      await refresh();
    } catch (caught) {
      notify(errorMessage(caught), "error");
    } finally {
      setBusy(false);
    }
  }

  async function checkHealth(backend: VectorBackend) {
    try {
      const result = await api<{ ok: boolean }>(
        `/vector-backends/${backend.id}/health`,
      );
      setHealth((current) => ({ ...current, [backend.id]: result.ok }));
      notify(
        result.ok ? "向量数据库连接正常" : "向量数据库连接失败",
        result.ok ? "success" : "error",
      );
    } catch (caught) {
      setHealth((current) => ({ ...current, [backend.id]: false }));
      notify(errorMessage(caught), "error");
    }
  }

  return (
    <div className="settings-page" data-tab={tab}>
      <section className="settings-header">
        <div>
          <p className="eyebrow">基础设施配置</p>
          <h2>模型、向量存储与索引配置</h2>
          <p>按顺序完成三步；本地开发也可以直接使用内置回退配置。</p>
        </div>
        <div className="settings-tabs" role="tablist" aria-label="配置类型">
          <button
            role="tab"
            aria-selected={tab === "providers"}
            className={tab === "providers" ? "active" : ""}
            onClick={() => setTab("providers")}
          >
            <span>{providers.length ? <Check size={14} /> : "1"}</span>
            模型服务
            <small>{providers.length} 个</small>
          </button>
          <button
            role="tab"
            aria-selected={tab === "vectors"}
            className={tab === "vectors" ? "active" : ""}
            onClick={() => setTab("vectors")}
          >
            <span>{vectorBackends.length ? <Check size={14} /> : "2"}</span>
            向量存储
            <small>{vectorBackends.length} 个</small>
          </button>
          <button
            role="tab"
            aria-selected={tab === "profiles"}
            className={tab === "profiles" ? "active" : ""}
            onClick={() => setTab("profiles")}
          >
            <span>{embeddingProfiles.length ? <Check size={14} /> : "3"}</span>
            向量模型配置
            <small>{embeddingProfiles.length} 个</small>
          </button>
        </div>
      </section>

      <div className="settings-grid">
        <section
          className={`band settings-editor ${tab !== "providers" ? "hidden" : ""}`}
        >
          <SectionTitle
            eyebrow="步骤 1"
            title="添加模型服务"
            description="连接兼容 OpenAI 对话或向量协议的模型网关。"
          />
          <form className="stacked-form" onSubmit={createProvider}>
            <label>
              端点名称
              <input name="name" required placeholder="生产模型网关" />
            </label>
            <fieldset className="capability-fieldset">
              <legend>用途</legend>
              <label>
                <input name="chat" type="checkbox" defaultChecked />
                对话生成
              </label>
              <label>
                <input name="embedding" type="checkbox" defaultChecked />
                文本向量化
              </label>
            </fieldset>
            <label>
              服务地址
              <input
                name="base_url"
                type="url"
                required
                placeholder="https://provider.example.com/v1"
              />
            </label>
            <label>
              API 密钥
              <div className="secret-input">
                <input
                  name="api_key"
                  type={showProviderSecret ? "text" : "password"}
                  placeholder="仅加密保存"
                />
                <button
                  type="button"
                  className="icon-button"
                  title="显示或隐藏"
                  onClick={() => setShowProviderSecret((value) => !value)}
                >
                  <KeyRound size={16} />
                </button>
              </div>
            </label>
            <button className="primary-button small" disabled={busy}>
              <Plus size={16} />
              {busy ? "正在添加" : "添加端点"}
            </button>
          </form>
        </section>

        <section
          className={`band settings-editor ${tab !== "vectors" ? "hidden" : ""}`}
        >
          <SectionTitle
            eyebrow="步骤 2"
            title="添加向量数据库"
            description="连接 pgvector、Qdrant、Milvus 或 OpenSearch。"
          />
          <form className="stacked-form" onSubmit={createBackend}>
            <label>
              配置名称
              <input name="name" required placeholder="主向量存储" />
            </label>
            <label>
              后端类型
              <select
                value={backendType}
                onChange={(event) =>
                  setBackendType(event.target.value as VectorBackendType)
                }
              >
                <option value="pgvector">pgvector</option>
                <option value="qdrant">Qdrant</option>
                <option value="milvus">Milvus</option>
                <option value="opensearch">OpenSearch</option>
              </select>
            </label>
            <label>
              服务地址
              <input
                name="endpoint"
                type="url"
                required={backendType !== "pgvector"}
                disabled={backendType === "pgvector"}
                placeholder="https://vector.example.com"
              />
            </label>
            <label>
              集合前缀
              <input
                name="collection_prefix"
                defaultValue="rag"
                pattern="[A-Za-z0-9_-]+"
              />
            </label>
            <label>
              认证方式
              <select name="auth_type" disabled={backendType === "pgvector"}>
                <option value="bearer">Bearer 令牌</option>
                <option value="api-key">API 密钥请求头</option>
                <option value="basic">Basic（用户名:密码）</option>
              </select>
            </label>
            <label>
              凭证
              <div className="secret-input">
                <input
                  name="api_key"
                  disabled={backendType === "pgvector"}
                  type={showVectorSecret ? "text" : "password"}
                  placeholder="仅加密保存"
                />
                <button
                  type="button"
                  className="icon-button"
                  title="显示或隐藏"
                  onClick={() => setShowVectorSecret((value) => !value)}
                >
                  <KeyRound size={16} />
                </button>
              </div>
            </label>
            <button className="primary-button small" disabled={busy}>
              <Plus size={16} />
              {busy ? "正在添加" : "添加向量库"}
            </button>
          </form>
        </section>

        <section
          className={`band settings-editor ${tab !== "profiles" ? "hidden" : ""}`}
        >
          <SectionTitle
            eyebrow="步骤 3"
            title="组合向量模型配置"
            description="模型、维度与向量库绑定后作为不可变索引边界。"
          />
          <form className="stacked-form" onSubmit={createProfile}>
            <label>
              配置名称
              <input name="name" required placeholder="中文文档 1024 维" />
            </label>
            <label>
              向量模型端点
              <select name="provider_id">
                <option value="">本地开发哈希模型</option>
                {providers
                  .filter((provider) =>
                    provider.capabilities.includes("embedding"),
                  )
                  .map((provider) => (
                    <option key={provider.id} value={provider.id}>
                      {provider.name}
                    </option>
                  ))}
              </select>
            </label>
            <label>
              向量数据库
              <select name="vector_backend_id">
                <option value="">内置 pgvector</option>
                {vectorBackends.map((backend) => (
                  <option key={backend.id} value={backend.id}>
                    {backend.name} · {backend.backend_type}
                  </option>
                ))}
              </select>
            </label>
            <label>
              模型名称
              <input
                name="model"
                required
                defaultValue="local-hash-development"
              />
            </label>
            <label>
              向量维度
              <input
                name="dimensions"
                type="number"
                min="1"
                max="65535"
                defaultValue="384"
                required
              />
            </label>
            <label>
              相似度算法
              <select name="metric" defaultValue="cosine">
                <option value="cosine">余弦相似度</option>
                <option value="dot">点积</option>
                <option value="l2">欧氏距离（L2）</option>
              </select>
            </label>
            <div className="compact-inputs">
              <label>
                HNSW M<input name="m" type="number" min="2" defaultValue="16" />
              </label>
              <label>
                ef 构建参数
                <input
                  name="ef_construction"
                  type="number"
                  min="4"
                  defaultValue="64"
                />
              </label>
            </div>
            <button className="primary-button small" disabled={busy}>
              <Plus size={16} />
              {busy ? "正在创建" : "创建 Profile"}
            </button>
          </form>
        </section>

        <section className="band settings-inventory">
          <SectionTitle
            eyebrow="当前租户"
            title={
              tab === "providers"
                ? "已配置的模型服务"
                : tab === "vectors"
                  ? "已配置的向量存储"
                : "可用的向量模型配置"
            }
            description="这里的配置仅在当前租户内可见和使用。"
          />
          <div className="provider-list">
            {providers.map((provider) => (
              <div className="provider-row provider-config" key={provider.id}>
                <div className="app-icon">
                  <ServerCog size={19} />
                </div>
                <div>
                  <strong>{provider.name}</strong>
                  <span>{provider.base_url}</span>
                </div>
                <Status value={provider.has_api_key ? "secured" : "no key"} />
              </div>
            ))}
            {vectorBackends.map((backend) => (
              <div className="provider-row vector-config" key={backend.id}>
                <div className="app-icon">
                  <Database size={19} />
                </div>
                <div>
                  <strong>{backend.name}</strong>
                  <span>
                    {backend.backend_type} ·{" "}
                    {backend.endpoint || "应用数据库"}
                  </span>
                </div>
                <div className="row-actions">
                  {backend.id in health && (
                    <Status value={health[backend.id] ? "ready" : "failed"} />
                  )}
                  <button
                    className="icon-button"
                    title="检查连接"
                    onClick={() => void checkHealth(backend)}
                  >
                    <Activity size={16} />
                  </button>
                </div>
              </div>
            ))}
            {embeddingProfiles.map((profile) => (
              <div className="provider-row profile-config" key={profile.id}>
                <div className="app-icon">
                  <Gauge size={19} />
                </div>
                <div>
                  <strong>{profile.name}</strong>
                  <span>
                    {profile.model} · {profile.dimensions}d · {profile.metric}
                  </span>
                </div>
                <Status value="active" />
              </div>
            ))}
          </div>
          {((tab === "providers" && !providers.length) ||
            (tab === "vectors" && !vectorBackends.length) ||
            (tab === "profiles" && !embeddingProfiles.length)) && (
            <Empty
              icon={<ServerCog />}
              title="当前步骤还没有配置"
              description="填写右侧表单即可添加；本地开发默认值仍可用于流程验证。"
            />
          )}
        </section>
      </div>
    </div>
  );
}

function SectionTitle({
  eyebrow,
  title,
  description,
}: {
  eyebrow: string;
  title: string;
  description?: string;
}) {
  return (
    <div className="section-title">
      <p className="eyebrow">{eyebrow}</p>
      <h2>{title}</h2>
      {description && <p>{description}</p>}
    </div>
  );
}
function Metric({
  label,
  value,
  note,
  icon,
}: {
  label: string;
  value: ReactNode;
  note: string;
  icon: ReactNode;
}) {
  return (
    <div className="metric">
      <div className="metric-icon">{icon}</div>
      <p>{label}</p>
      <strong>{value}</strong>
      <span>{note}</span>
    </div>
  );
}
function Status({ value }: { value: string }) {
  const normalized = value.toLowerCase();
  const good = [
    "active",
    "ready",
    "published",
    "secured",
    "completed",
  ].includes(normalized);
  const bad = ["failed", "cancelled"].includes(normalized);
  const labels: Record<string, string> = {
    active: "可用",
    ready: "已就绪",
    published: "已发布",
    secured: "已加密",
    completed: "已完成",
    processing: "处理中",
    queued: "排队中",
    draft: "草稿",
    failed: "失败",
    cancelled: "已取消",
    "no key": "无密钥",
  };
  return (
    <span
      className={`status ${good ? "good" : bad ? "bad" : "neutral"}`}
      title={labels[normalized] ?? value}
    >
      <i />
      {labels[normalized] ?? value}
    </span>
  );
}
function Empty({
  icon,
  title,
  description,
}: {
  icon: ReactNode;
  title: string;
  description: string;
}) {
  return (
    <div className="empty-state">
      <div>{icon}</div>
      <h3>{title}</h3>
      <p>{description}</p>
    </div>
  );
}
function Loading() {
  return (
    <div className="loading">
      <RefreshCw size={20} />
      正在加载工作区数据
    </div>
  );
}
function formatDate(value: string) {
  return new Intl.DateTimeFormat("zh-CN", {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  }).format(new Date(value));
}

function errorMessage(caught: unknown) {
  return caught instanceof Error ? caught.message : "操作失败，请稍后重试";
}
