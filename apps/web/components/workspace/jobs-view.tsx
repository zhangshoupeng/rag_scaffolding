import { FileClock, RefreshCw } from "lucide-react";

import { api } from "@/lib/api";
import type { Job } from "@/lib/types";

import type { Notify } from "./types";
import { Empty, errorMessage, formatDate, SectionTitle, Status } from "./ui";

export function JobsView({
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
