"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { Pencil, Plus, Search, Trash2, Check, X, DatabaseZap, Sparkles, Loader2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Badge } from "@/components/ui/badge";
import { apiFetch, ApiError } from "@/lib/api";
import { describeSeedResult, seedSampleNotes } from "@/lib/sampleNotes";
import type { Note, NoteSearchResponse } from "@/types/workspace";

export default function NotesPage() {
  const [notes, setNotes] = useState<Note[]>([]);
  const [title, setTitle] = useState("");
  const [content, setContent] = useState("");
  const [tagsInput, setTagsInput] = useState("");
  const [search, setSearch] = useState("");
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editTitle, setEditTitle] = useState("");
  const [editContent, setEditContent] = useState("");
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [seeding, setSeeding] = useState(false);
  const [seedMessage, setSeedMessage] = useState<string | null>(null);
  // Semantic search ("meaning" search). Keyword search above is unchanged.
  const [mode, setMode] = useState<"keyword" | "semantic">("keyword");
  const [semQuery, setSemQuery] = useState("");
  const [semLoading, setSemLoading] = useState(false);
  const [semError, setSemError] = useState<string | null>(null);
  const [semResponse, setSemResponse] = useState<NoteSearchResponse | null>(null);
  const [highlightId, setHighlightId] = useState<string | null>(null);
  const searchSeq = useRef(0); // lets a newer search ignore the answer of an older one

  async function loadNotes() {
    setLoading(true);
    try {
      const data = await apiFetch<Note[]>("/api/notes");
      setNotes(data);
      setError(null);
    } catch (err) {
      setError(
        err instanceof ApiError && err.status === 401
          ? "Please sign in at /auth to manage your notes."
          : "Could not load notes from FastAPI backend."
      );
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadNotes();
  }, []);

  async function handleCreate(e: React.FormEvent) {
    e.preventDefault();
    if (!title.trim() || !content.trim() || submitting) return;
    setSubmitting(true);
    const tags = tagsInput
      .split(",")
      .map((t) => t.trim())
      .filter(Boolean);

    try {
      const created = await apiFetch<Note>("/api/notes", {
        method: "POST",
        body: JSON.stringify({ title: title.trim(), content: content.trim(), tags }),
      });
      setNotes((prev) => [created, ...prev]);
      setTitle("");
      setContent("");
      setTagsInput("");
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save note.");
    } finally {
      setSubmitting(false);
    }
  }

  function startEdit(note: Note) {
    setEditingId(note.id);
    setEditTitle(note.title);
    setEditContent(note.content);
  }

  async function saveEdit(id: string) {
    try {
      const updated = await apiFetch<Note>(`/api/notes/${id}`, {
        method: "PATCH",
        body: JSON.stringify({ title: editTitle.trim(), content: editContent.trim() }),
      });
      setNotes((prev) => prev.map((n) => (n.id === id ? updated : n)));
      setEditingId(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update note.");
    }
  }

  async function deleteNote(id: string) {
    try {
      await apiFetch<void>(`/api/notes/${id}`, { method: "DELETE" });
      setNotes((prev) => prev.filter((n) => n.id !== id));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete note.");
    }
  }

  // Adds the sample notes through the normal authenticated API. Safe to run repeatedly:
  // notes whose title already exists are skipped, and existing notes are never changed.
  async function handleSeed() {
    if (seeding) return;
    setSeeding(true);
    setSeedMessage(null);
    setError(null);
    try {
      const result = await seedSampleNotes({
        listNotes: () => apiFetch<Note[]>("/api/notes"),
        createNote: (note) =>
          apiFetch<Note>("/api/notes", { method: "POST", body: JSON.stringify(note) }),
      });
      setSeedMessage(describeSeedResult(result));
      await loadNotes();
    } catch (err) {
      setError(
        err instanceof ApiError && err.status === 401
          ? "Please sign in at /auth before loading sample notes."
          : err instanceof Error
          ? err.message
          : "Could not load sample notes."
      );
    } finally {
      setSeeding(false);
    }
  }

  async function handleSemanticSearch(e: React.FormEvent) {
    e.preventDefault();
    const query = semQuery.trim();
    if (!query || semLoading) return;
    const seq = ++searchSeq.current;
    setSemLoading(true);
    setSemError(null);
    try {
      const response = await apiFetch<NoteSearchResponse>("/api/notes/search", {
        method: "POST",
        body: JSON.stringify({ query }),
      });
      if (seq === searchSeq.current) setSemResponse(response);
    } catch (err) {
      if (seq === searchSeq.current) {
        setSemResponse(null);
        setSemError(
          err instanceof ApiError && err.status === 401
            ? "Please sign in at /auth to use semantic search."
            : err instanceof Error
            ? err.message
            : "Semantic search failed."
        );
      }
    } finally {
      if (seq === searchSeq.current) setSemLoading(false);
    }
  }

  // Opens the original note: scrolls to its card in the list below and highlights it briefly.
  function openNote(id: string) {
    setHighlightId(id);
    document.getElementById(`note-${id}`)?.scrollIntoView({ behavior: "smooth", block: "center" });
    window.setTimeout(() => setHighlightId((current) => (current === id ? null : current)), 2500);
  }

  const filtered = notes.filter((n) => {
    const q = search.trim().toLowerCase();
    if (!q) return true;
    return (
      n.title.toLowerCase().includes(q) ||
      n.content.toLowerCase().includes(q) ||
      n.tags.some((t) => t.toLowerCase().includes(q))
    );
  });

  // In Semantic Search mode the list shows every note, so a result can be opened in place.
  const visibleNotes = mode === "keyword" ? filtered : notes;
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold">Notes</h1>
          <p className="text-sm text-slate-600">Capture study notes and project ideas.</p>
        </div>
        <div className="flex w-full flex-col gap-2 sm:w-auto sm:flex-row sm:items-center">
          <Button variant="outline" size="sm" onClick={handleSeed} disabled={seeding}>
            <DatabaseZap className="h-4 w-4 mr-1" />
            {seeding ? "Loading samples..." : "Load sample notes"}
          </Button>
          <div className="inline-flex rounded-lg border bg-white p-0.5" role="group" aria-label="Search mode">
            <Button
              type="button"
              size="sm"
              variant={mode === "keyword" ? "default" : "ghost"}
              onClick={() => setMode("keyword")}
            >
              Keyword
            </Button>
            <Button
              type="button"
              size="sm"
              variant={mode === "semantic" ? "default" : "ghost"}
              onClick={() => setMode("semantic")}
            >
              <Sparkles className="h-4 w-4 mr-1" />
              Semantic Search
            </Button>
          </div>
          {mode === "keyword" ? (
            <div className="relative w-full sm:w-64">
              <Search className="h-4 w-4 text-slate-400 absolute left-3 top-2.5" />
              <Input
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search notes or tags..."
                className="pl-9"
              />
            </div>
          ) : null}
        </div>
      </div>
      {mode === "semantic" ? (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Search by meaning</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            <form onSubmit={handleSemanticSearch} className="flex gap-2">
              <Input
                value={semQuery}
                onChange={(e) => setSemQuery(e.target.value)}
                placeholder="Describe what you are looking for, e.g. how computers learn from examples"
                maxLength={500}
              />
              <Button type="submit" disabled={semLoading || !semQuery.trim()}>
                {semLoading ? <Loader2 className="h-4 w-4 animate-spin" /> : <Search className="h-4 w-4" />}
                <span className="ml-1">Search</span>
              </Button>
            </form>
            {semError ? (
              <div role="alert" className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700">
                {semError} You can switch to Keyword search instead.
              </div>
            ) : null}
            {semLoading ? (
              <p className="text-sm text-slate-500">
                Searching... the first search also prepares your notes, which can take a few seconds.
              </p>
            ) : null}
            {semResponse && !semLoading ? (
              <div className="space-y-2">
                {semResponse.prototype ? (
                  <p className="text-xs text-amber-700 bg-amber-50 border border-amber-200 rounded px-2 py-1">
                    Prototype search: similarity is calculated inside the app, not by Atlas Vector Search.
                    Scores compare notes with each other and are not percentages.
                  </p>
                ) : null}
                {semResponse.indexing.pending > 0 ? (
                  <p className="text-xs text-slate-600">
                    {semResponse.indexing.pending} note(s) are still being prepared. Search again to include them.
                  </p>
                ) : null}
                {semResponse.indexing.failed > 0 ? (
                  <p className="text-xs text-slate-600">
                    {semResponse.indexing.failed} note(s) could not be prepared and were left out.
                  </p>
                ) : null}
                {semResponse.results.length === 0 ? (
                  <p className="text-sm text-slate-600">
                    {semResponse.message ?? "No matching notes were found."}
                  </p>
                ) : (
                  <ol className="space-y-2">
                    {semResponse.results.map((r, i) => (
                      <li key={r.id}>
                        <button
                          type="button"
                          onClick={() => openNote(r.id)}
                          className="w-full rounded-lg border bg-white p-3 text-left transition-colors hover:bg-slate-50"
                        >
                          <div className="flex items-start justify-between gap-3">
                            <span className="font-semibold">
                              {i + 1}. {r.title}
                            </span>
                            <Badge variant="secondary" title="Relative similarity from 0 to 1">
                              similarity {r.score.toFixed(2)}
                            </Badge>
                          </div>
                          <p className="mt-1 text-sm text-slate-600">{r.snippet}</p>
                          <span className="mt-1 block text-xs text-blue-600">Open note</span>
                        </button>
                      </li>
                    ))}
                  </ol>
                )}
              </div>
            ) : null}
          </CardContent>
        </Card>
      ) : null}
      {seedMessage ? (
        <div
          role="status"
          className="rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-800"
        >
          {seedMessage}
        </div>
      ) : null}

      {error ? (
        <div className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700 flex items-center justify-between">
          <span>{error}</span>
          <Link href="/auth" className="font-semibold underline">Sign in</Link>
        </div>
      ) : null}

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Create a Note</CardTitle>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleCreate} className="space-y-3">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <Input
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder="Note title (e.g. FastAPI CORS Rules)"
                required
              />
              <Input
                value={tagsInput}
                onChange={(e) => setTagsInput(e.target.value)}
                placeholder="Tags comma-separated (e.g. backend, day1)"
              />
            </div>
            <Textarea
              rows={3}
              value={content}
              onChange={(e) => setContent(e.target.value)}
              placeholder="Write your note content..."
              required
            />
            <Button type="submit" disabled={submitting}>
              <Plus className="h-4 w-4 mr-1" />
              {submitting ? "Saving..." : "Save Note"}
            </Button>
          </form>
        </CardContent>
      </Card>

      {loading ? (
        <p className="text-sm text-slate-500">Loading notes...</p>
      ) : visibleNotes.length === 0 ? (
        <Card>
          <CardContent className="p-6 text-center text-sm text-slate-500">
            No notes found. Create one above to get started.
          </CardContent>
        </Card>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {visibleNotes.map((note) => (
            <Card
              key={note.id}
              id={`note-${note.id}`}
              className={highlightId === note.id ? "ring-2 ring-blue-500 transition-shadow" : undefined}
            >
              <CardContent className="p-4 space-y-3">
                {editingId === note.id ? (
                  <div className="space-y-2">
                    <Input value={editTitle} onChange={(e) => setEditTitle(e.target.value)} />
                    <Textarea
                      rows={3}
                      value={editContent}
                      onChange={(e) => setEditContent(e.target.value)}
                    />
                    <div className="flex gap-2">
                      <Button size="sm" onClick={() => saveEdit(note.id)}>
                        <Check className="h-4 w-4 mr-1" /> Save
                      </Button>
                      <Button size="sm" variant="outline" onClick={() => setEditingId(null)}>
                        <X className="h-4 w-4 mr-1" /> Cancel
                      </Button>
                    </div>
                  </div>
                ) : (
                  <>
                    <div className="flex items-start justify-between gap-2">
                      <h3 className="font-semibold text-base">{note.title}</h3>
                      <div className="flex items-center gap-1 shrink-0">
                        <Button variant="ghost" size="icon" onClick={() => startEdit(note)}>
                          <Pencil className="h-4 w-4 text-slate-500" />
                        </Button>
                        <Button variant="ghost" size="icon" onClick={() => deleteNote(note.id)}>
                          <Trash2 className="h-4 w-4 text-red-500" />
                        </Button>
                      </div>
                    </div>
                    <p className="text-sm text-slate-600 whitespace-pre-wrap">{note.content}</p>
                    {note.tags.length > 0 ? (
                      <div className="flex flex-wrap gap-1.5">
                        {note.tags.map((tag) => (
                          <Badge key={tag} variant="secondary">#{tag}</Badge>
                        ))}
                      </div>
                    ) : null}
                  </>
                )}
              </CardContent>
            </Card>
          ))}
        </div>
      )}
    </div>
  );
}