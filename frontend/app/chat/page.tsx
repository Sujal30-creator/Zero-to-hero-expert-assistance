"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { Paperclip, Send, Bot, User as UserIcon, Loader2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { apiFetch, ApiError } from "@/lib/api";
import type { ChatResponse, ChatSource, UploadedDocument } from "@/types/workspace";

interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  sources?: ChatSource[];
  isError?: boolean;
}

const MAX_MESSAGE_CHARS = 2000; // matches the backend limit
const HISTORY_TURNS = 10;
const HISTORY_CHARS = 3500; // the backend accepts up to 4000 per turn

export default function ChatPage() {
  const [messages, setMessages] = useState<ChatMessage[]>([
    {
      id: "welcome",
      role: "assistant",
      content:
        "Hi! I'm your Notes Assistant. Ask me a question and I'll answer using only your own notes, and show which notes I used.",
    },
  ]);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [docs, setDocs] = useState<UploadedDocument[]>([]);
  const [uploading, setUploading] = useState(false);
  const bottomRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages, sending]);

  useEffect(() => {
    apiFetch<UploadedDocument[]>("/api/documents")
      .then(setDocs)
      .catch(() => {});
  }, []);

  async function handleFileUpload(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    setUploading(true);
    setError(null);
    try {
      const formData = new FormData();
      formData.append("file", file);
      const uploaded = await apiFetch<UploadedDocument>("/api/documents/upload", {
        method: "POST",
        body: formData,
      });
      setDocs((prev) => [uploaded, ...prev]);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Upload failed.");
    } finally {
      setUploading(false);
      e.target.value = "";
    }
  }

  async function handleSend(e: React.FormEvent) {
    e.preventDefault();
    if (!input.trim() || sending) return;
    const text = input.trim();
    // The conversation so far (without the welcome text or error bubbles) gives follow-ups context.
    const history = messages
      .filter((m) => m.id !== "welcome" && !m.isError)
      .slice(-HISTORY_TURNS)
      .map((m) => ({ role: m.role, content: m.content.slice(0, HISTORY_CHARS) }));
    setInput("");
    setError(null);
    setSending(true);
    setMessages((prev) => [...prev, { id: `u-${Date.now()}`, role: "user", content: text }]);
    try {
      const res = await apiFetch<ChatResponse>("/api/chat", {
        method: "POST",
        body: JSON.stringify({ message: text, history }),
      });
      setMessages((prev) => [
        ...prev,
        { id: `a-${Date.now()}`, role: "assistant", content: res.reply, sources: res.sources },
      ]);
    } catch (err) {
      const message =
        err instanceof ApiError && err.status === 401
          ? "Please sign in at /auth to chat with your notes."
          : err instanceof Error
          ? err.message
          : "Something went wrong. Please try again.";
      setMessages((prev) => [
        ...prev,
        { id: `e-${Date.now()}`, role: "assistant", content: message, isError: true },
      ]);
    } finally {
      setSending(false);
    }
  }

  return (
    <div className="grid grid-cols-1 lg:grid-cols-4 gap-4 h-[calc(100vh-9rem)]">
      <Card className="p-4 flex flex-col gap-3 overflow-y-auto">
        <div className="flex items-center justify-between">
          <h2 className="font-semibold text-sm">Knowledge Files</h2>
          <label className="cursor-pointer text-xs font-medium text-blue-600 hover:underline flex items-center gap-1">
            <Paperclip className="h-3.5 w-3.5" />
            {uploading ? "Uploading..." : "Attach"}
            <input type="file" accept=".pdf,.txt,.md" onChange={handleFileUpload} className="hidden" />
          </label>
        </div>
        <p className="text-xs text-slate-500">
          The assistant answers from your Notes. Uploaded files are not searched yet.
        </p>
        {docs.length === 0 ? (
          <p className="text-xs text-slate-500">No documents uploaded yet.</p>
        ) : (
          <ul className="space-y-2 text-xs">
            {docs.map((d) => (
              <li key={d.id} className="p-2 rounded border bg-slate-50 truncate" title={d.filename}>
                {d.filename}
              </li>
            ))}
          </ul>
        )}
      </Card>

      <Card className="lg:col-span-3 flex flex-col overflow-hidden">
        <div className="px-4 py-2 border-b text-xs text-slate-500">
          Notes Assistant: answers come only from your own notes.
        </div>
        <div className="flex-1 overflow-y-auto p-4 space-y-4">
          {messages.map((m) => (
            <div key={m.id} className={`flex gap-3 ${m.role === "user" ? "justify-end" : ""}`}>
              <div className="max-w-[80%] space-y-2">
                <div
                  className={`flex gap-2.5 rounded-xl px-4 py-2.5 text-sm ${
                    m.role === "user"
                      ? "bg-blue-600 text-white"
                      : m.isError
                      ? "bg-red-50 text-red-700 border border-red-200"
                      : "bg-slate-100 text-slate-800"
                  }`}
                >
                  {m.role === "assistant" ? <Bot className="h-4 w-4 mt-0.5 shrink-0" /> : <UserIcon className="h-4 w-4 mt-0.5 shrink-0" />}
                  <span className="whitespace-pre-wrap break-words">{m.content}</span>
                </div>
                {m.sources && m.sources.length > 0 ? (
                  <div className="text-xs text-slate-600">
                    <p className="mb-1 font-medium">Sources from your notes</p>
                    <div className="flex flex-wrap gap-1.5">
                      {m.sources.map((s) => (
                        <Link key={s.id} href="/notes" title={`Open Notes (similarity ${s.score.toFixed(2)})`}>
                          <Badge variant="secondary">{s.title}</Badge>
                        </Link>
                      ))}
                    </div>
                  </div>
                ) : null}
              </div>
            </div>
          ))}
          {sending && (
            <div className="flex items-center gap-2 text-xs text-slate-500" role="status">
              <Loader2 className="h-3.5 w-3.5 animate-spin" /> Searching your notes and thinking...
            </div>
          )}
          <div ref={bottomRef} />
        </div>
        {error && <p className="px-4 py-2 text-xs text-red-600 bg-red-50 border-t">{error}</p>}
        <form onSubmit={handleSend} className="p-3 border-t flex gap-2">
          <Input
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="Ask a question about your notes..."
            maxLength={MAX_MESSAGE_CHARS}
          />
          <Button type="submit" disabled={sending || !input.trim()}>
            <Send className="h-4 w-4" />
          </Button>
        </form>
      </Card>
    </div>
  );
}