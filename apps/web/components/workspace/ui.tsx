import { RefreshCw } from "lucide-react";
import type { ReactNode } from "react";

export function SectionTitle({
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

export function Metric({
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

export function Status({ value }: { value: string }) {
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

export function Empty({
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

export function Loading() {
  return (
    <div className="loading">
      <RefreshCw size={20} />
      正在加载工作区数据
    </div>
  );
}

export function formatDate(value: string) {
  return new Intl.DateTimeFormat("zh-CN", {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  }).format(new Date(value));
}

export function errorMessage(caught: unknown) {
  return caught instanceof Error ? caught.message : "操作失败，请稍后重试";
}
