import { MessageSquareText, Search, Send, X } from "lucide-react";
import { type FormEvent, useRef, useState } from "react";

import { streamChat } from "@/lib/api";
import type { Citation, RagApp } from "@/lib/types";

import { Empty } from "./ui";

interface ChatMessage {
  role: "user" | "assistant";
  content: string;
  citations?: Citation[];
}

export function ChatView({ apps }: { apps: RagApp[] }) {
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
