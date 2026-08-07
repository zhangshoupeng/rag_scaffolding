const API_URL = (process.env.NEXT_PUBLIC_API_URL ?? "").replace(/\/$/, "");

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

type ValidationIssue = {
  loc?: Array<string | number>;
  msg?: string;
};

export function formatApiErrorDetail(detail: unknown): string {
  if (typeof detail === "string" && detail.trim()) return detail;
  if (Array.isArray(detail)) {
    const issues = detail
      .map((item: ValidationIssue) => {
        if (!item || typeof item !== "object") return "";
        const field = item.loc?.filter((part) => part !== "body").join(".");
        return [field, item.msg].filter(Boolean).join(": ");
      })
      .filter(Boolean);
    if (issues.length) return issues.join("；");
  }
  if (detail && typeof detail === "object" && "message" in detail) {
    const message = (detail as { message?: unknown }).message;
    if (typeof message === "string") return message;
  }
  return "请求失败，请检查填写内容后重试";
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  if (init.body && !(init.body instanceof FormData))
    headers.set("Content-Type", "application/json");
  const response = await fetch(`${API_URL}/api/v1${path}`, {
    ...init,
    headers,
    credentials: "include",
  });
  if (!response.ok) {
    const body = await response
      .json()
      .catch(() => ({ detail: response.statusText }));
    throw new ApiError(response.status, formatApiErrorDetail(body.detail));
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

export async function streamChat(
  appId: string,
  message: string,
  conversationId: string | null,
  handlers: {
    onToken: (token: string) => void;
    onCitations: (citations: unknown[]) => void;
    onDone: (payload: { conversation_id: string; message_id: string }) => void;
  },
): Promise<void> {
  const response = await fetch(`${API_URL}/api/v1/chat`, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      app_id: appId,
      message,
      conversation_id: conversationId,
    }),
  });
  if (!response.ok) {
    const body = await response
      .json()
      .catch(() => ({ detail: response.statusText }));
    throw new ApiError(response.status, formatApiErrorDetail(body.detail));
  }
  if (!response.body) throw new ApiError(response.status, "服务未返回流式内容");
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const frames = buffer.split("\n\n");
    buffer = frames.pop() ?? "";
    for (const frame of frames) {
      const event = frame.match(/^event: (.+)$/m)?.[1];
      const raw = frame.match(/^data: (.+)$/m)?.[1];
      if (!event || !raw) continue;
      const payload = JSON.parse(raw);
      if (event === "token") handlers.onToken(payload.content);
      if (event === "retrieval") handlers.onCitations(payload.citations);
      if (event === "done") handlers.onDone(payload);
      if (event === "error") {
        await reader.cancel();
        throw new ApiError(500, payload.message || "回答生成失败，请稍后重试");
      }
    }
  }
}
