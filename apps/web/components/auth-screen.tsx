"use client";

import { FormEvent, useState } from "react";
import { ArrowRight, Database, FileSearch, ShieldCheck } from "lucide-react";

import { api } from "@/lib/api";
import type { Principal } from "@/lib/types";

export function AuthScreen({
  initialized,
  onAuthenticated,
}: {
  initialized: boolean;
  onAuthenticated: (principal: Principal) => void;
}) {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    const values = Object.fromEntries(new FormData(event.currentTarget));
    try {
      const path = initialized ? "/auth/login" : "/auth/bootstrap";
      const principal = await api<Principal>(path, {
        method: "POST",
        body: JSON.stringify(values),
      });
      onAuthenticated(principal);
    } catch (caught) {
      setError(
        caught instanceof Error ? caught.message : "认证失败",
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="auth-layout">
      <section className="auth-context">
        <div className="wordmark">
          <span>R</span> RAG Console
        </div>
        <div className="auth-copy">
          <p className="eyebrow">企业知识检索</p>
          <h1>让每个答案都有证据。</h1>
          <p>
            统一摄取企业文档，调试检索链路，并把可追溯的知识问答交付给团队。
          </p>
        </div>
        <div className="auth-capabilities">
          <span>
            <Database size={17} /> 混合检索
          </span>
          <span>
            <FileSearch size={17} /> 来源引用
          </span>
          <span>
            <ShieldCheck size={17} /> 租户隔离
          </span>
        </div>
      </section>
      <section className="auth-form-wrap">
        <form className="auth-form" onSubmit={submit}>
          <header>
            <p className="eyebrow">
              {initialized ? "欢迎回来" : "首次使用"}
            </p>
            <h2>{initialized ? "登录工作区" : "初始化平台"}</h2>
            <p>
              {initialized
                ? "使用组织账号继续。"
                : "创建第一个租户和所有者账号。"}
            </p>
          </header>
          {!initialized && (
            <div className="field-row">
              <label>
                组织名称
                <input
                  name="tenant_name"
                  required
                  placeholder="示例知识团队"
                />
              </label>
              <label>
                组织标识
                <input
                  name="tenant_slug"
                  required
                  pattern="[a-z0-9-]+"
                  placeholder="acme"
                />
              </label>
            </div>
          )}
          {!initialized && (
            <label>
              显示名称
              <input name="display_name" required placeholder="张三" />
            </label>
          )}
          <label>
            邮箱
            <input
              name="email"
              type="email"
              required
              placeholder="you@company.com"
            />
          </label>
          <label>
            密码
            <input
              name="password"
              type="password"
              minLength={12}
              required
              placeholder="至少 12 个字符"
            />
          </label>
          {error && <p className="form-error">{error}</p>}
          <button className="primary-button" disabled={busy}>
            {busy ? "处理中" : initialized ? "登录" : "创建工作区"}
            <ArrowRight size={18} />
          </button>
        </form>
      </section>
    </main>
  );
}
