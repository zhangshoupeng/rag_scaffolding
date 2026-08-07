"use client";

import { useCallback, useEffect, useState } from "react";

import { api, ApiError } from "@/lib/api";
import type { Principal } from "@/lib/types";
import { AuthScreen } from "@/components/auth-screen";
import { Workspace } from "@/components/workspace";

export default function Home() {
  const [principal, setPrincipal] = useState<Principal | null>(null);
  const [initialized, setInitialized] = useState<boolean | null>(null);
  const [bootError, setBootError] = useState("");

  const refresh = useCallback(async () => {
    setBootError("");
    try {
      const status = await api<{ initialized: boolean }>("/auth/status");
      setInitialized(status.initialized);
      if (status.initialized) {
        setPrincipal(await api<Principal>("/auth/me"));
      }
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) return;
      setBootError(error instanceof Error ? error.message : "无法连接 API");
    }
  }, []);

  useEffect(() => {
    const timeout = window.setTimeout(() => void refresh(), 0);
    return () => window.clearTimeout(timeout);
  }, [refresh]);

  if (initialized === null) {
    if (bootError) {
      return (
        <main className="boot-screen boot-error">
          <div className="brand-mark">R</div>
          <div>
            <strong>工作区暂时无法连接</strong>
            <span>{bootError}</span>
          </div>
          <button className="secondary-button" onClick={() => void refresh()}>重试</button>
        </main>
      );
    }
    return (
      <main className="boot-screen">
        <div className="brand-mark">R</div>
        <span>正在加载工作区</span>
      </main>
    );
  }
  if (!principal) {
    return <AuthScreen initialized={initialized} onAuthenticated={setPrincipal} />;
  }
  return <Workspace principal={principal} onPrincipalChange={setPrincipal} />;
}
