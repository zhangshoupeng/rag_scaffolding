import {
  AppWindow,
  ArrowRight,
  Check,
  CheckCircle2,
  CircleAlert,
  Clock3,
  Database,
  FileClock,
  ServerCog,
} from "lucide-react";

import type {
  EmbeddingProfile,
  Job,
  KnowledgeBase,
  Provider,
  RagApp,
  TenantUsage,
  VectorBackend,
} from "@/lib/types";

import type { View } from "./types";
import { Empty, formatDate, Metric, SectionTitle, Status } from "./ui";

const quotaResources = [
  { key: "members", label: "成员" },
  { key: "knowledge_bases", label: "知识库" },
  { key: "documents", label: "文档" },
  { key: "rag_apps", label: "RAG 应用" },
  { key: "storage_bytes", label: "文件存储" },
] as const;

export function Overview({
  knowledgeBases,
  apps,
  jobs,
  providers,
  vectorBackends,
  embeddingProfiles,
  usage,
  setView,
}: {
  knowledgeBases: KnowledgeBase[];
  apps: RagApp[];
  jobs: Job[];
  providers: Provider[];
  vectorBackends: VectorBackend[];
  embeddingProfiles: EmbeddingProfile[];
  usage: TenantUsage;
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
            title="服务与租户资源"
            description="基础组件状态与当前租户的真实资源用量。"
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
          <div className="quota-list" aria-label="租户资源用量">
            {quotaResources.map(({ key, label }) => {
              const used = usage.usage[key];
              const limit = usage.limits[key];
              const percent =
                limit > 0 ? Math.min((used / limit) * 100, 100) : 0;
              return (
                <div className="quota-row" key={key}>
                  <span>
                    <b>{label}</b>
                    <small>
                      {formatQuotaValue(key, used)} /{" "}
                      {formatQuotaLimit(key, limit)}
                    </small>
                  </span>
                  <div className="quota-track">
                    <i style={{ width: limit > 0 ? `${percent}%` : "0%" }} />
                  </div>
                </div>
              );
            })}
          </div>
          <p className="quota-rate">
            对话限流：每租户每分钟{" "}
            {formatLimit(usage.limits.chat_requests_per_minute)} 次
          </p>
          <button className="text-button" onClick={() => setView("settings")}>
            查看模型与存储配置
            <ArrowRight size={15} />
          </button>
        </section>
      </div>
    </div>
  );
}

function formatQuotaValue(
  key: (typeof quotaResources)[number]["key"],
  value: number,
) {
  return key === "storage_bytes"
    ? formatBytes(value)
    : value.toLocaleString("zh-CN");
}

function formatQuotaLimit(
  key: (typeof quotaResources)[number]["key"],
  value: number,
) {
  if (value === 0) return "不限";
  return formatQuotaValue(key, value);
}

function formatLimit(value: number) {
  return value === 0 ? "不限" : value.toLocaleString("zh-CN");
}

function formatBytes(value: number) {
  if (value < 1024) return `${value} B`;
  const units = ["KB", "MB", "GB", "TB"];
  let amount = value / 1024;
  let unit = units[0];
  for (let index = 1; index < units.length && amount >= 1024; index += 1) {
    amount /= 1024;
    unit = units[index];
  }
  return `${amount >= 10 ? amount.toFixed(0) : amount.toFixed(1)} ${unit}`;
}
