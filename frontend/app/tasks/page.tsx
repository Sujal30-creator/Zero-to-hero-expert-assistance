"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { Trash2, Plus } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { apiFetch, ApiError } from "@/lib/api";
import type { Task, TaskPriority, TaskStatus } from "@/types/workspace";

export default function TasksPage() {
  const [tasks, setTasks] = useState<Task[]>([]);
  const [title, setTitle] = useState("");
  const [priority, setPriority] = useState<TaskPriority>("medium");
  const [dueDate, setDueDate] = useState("");
  const [filterStatus, setFilterStatus] = useState<"all" | TaskStatus>("all");
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;

    async function loadTasks() {
      try {
        const data = await apiFetch<Task[]>("/api/tasks");
        if (!active) return;
        setTasks(data);
        setError(null);
      } catch (err) {
        if (!active) return;
        setError(
          err instanceof ApiError && err.status === 401
            ? "Please sign in at /auth to view and manage your tasks."
            : "Could not load tasks from FastAPI backend."
        );
      } finally {
        if (active) setLoading(false);
      }
    }

    void loadTasks();
    return () => {
      active = false;
    };
  }, []);

  async function handleCreate(e: React.FormEvent) {
    e.preventDefault();
    if (!title.trim() || submitting) return;
    setSubmitting(true);
    try {
      const created = await apiFetch<Task>("/api/tasks", {
        method: "POST",
        body: JSON.stringify({
          title: title.trim(),
          priority,
          status: "todo",
          due_date: dueDate || null,
        }),
      });
      setTasks((prev) => [created, ...prev]);
      setTitle("");
      setDueDate("");
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create task.");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleStatusChange(task: Task, status: TaskStatus) {
    try {
      const updated = await apiFetch<Task>(`/api/tasks/${task.id}`, {
        method: "PATCH",
        body: JSON.stringify({ status }),
      });
      setTasks((prev) => prev.map((t) => (t.id === task.id ? updated : t)));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update task.");
    }
  }

  async function handleDelete(id: string) {
    try {
      await apiFetch<void>(`/api/tasks/${id}`, { method: "DELETE" });
      setTasks((prev) => prev.filter((t) => t.id !== id));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete task.");
    }
  }

  const visibleTasks =
    filterStatus === "all" ? tasks : tasks.filter((t) => t.status === filterStatus);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold">Tasks</h1>
          <p className="text-sm text-slate-600">Create, prioritize, and track your daily work.</p>
        </div>
        <select
          value={filterStatus}
          onChange={(e) => setFilterStatus(e.target.value as "all" | TaskStatus)}
          className="h-9 rounded-md border bg-white px-3 text-sm"
        >
          <option value="all">All ({tasks.length})</option>
          <option value="todo">To Do</option>
          <option value="in_progress">In Progress</option>
          <option value="done">Done</option>
        </select>
      </div>

      {error ? (
        <div className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700 flex items-center justify-between">
          <span>{error}</span>
          <Link href="/auth" className="font-semibold underline">Sign in</Link>
        </div>
      ) : null}

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Add a New Task</CardTitle>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleCreate} className="grid grid-cols-1 sm:grid-cols-12 gap-3">
            <Input
              className="sm:col-span-6"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="e.g. Finish FastAPI Pydantic schemas"
              required
            />
            <select
              value={priority}
              onChange={(e) => setPriority(e.target.value as TaskPriority)}
              className="sm:col-span-2 h-9 rounded-md border bg-white px-3 text-sm"
            >
              <option value="low">Low</option>
              <option value="medium">Medium</option>
              <option value="high">High</option>
            </select>
            <Input
              type="date"
              value={dueDate}
              onChange={(e) => setDueDate(e.target.value)}
              className="sm:col-span-2"
            />
            <Button type="submit" disabled={submitting} className="sm:col-span-2">
              <Plus className="h-4 w-4 mr-1" />
              {submitting ? "Saving..." : "Add"}
            </Button>
          </form>
        </CardContent>
      </Card>

      {loading ? (
        <p className="text-sm text-slate-500">Loading tasks...</p>
      ) : visibleTasks.length === 0 ? (
        <Card>
          <CardContent className="p-6 text-center text-sm text-slate-500">
            No tasks match this filter yet. Add your first task above.
          </CardContent>
        </Card>
      ) : (
        <div className="space-y-2">
          {visibleTasks.map((task) => (
            <Card key={task.id}>
              <CardContent className="p-4 flex flex-wrap items-center justify-between gap-3">
                <div className="flex items-center gap-3 min-w-0">
                  <input
                    type="checkbox"
                    checked={task.status === "done"}
                    onChange={() =>
                      handleStatusChange(task, task.status === "done" ? "todo" : "done")
                    }
                    className="h-4 w-4 accent-blue-600"
                  />
                  <div className="min-w-0">
                    <p
                      className={
                        task.status === "done"
                          ? "line-through text-slate-400 font-medium"
                          : "font-medium"
                      }
                    >
                      {task.title}
                    </p>
                    {task.due_date ? (
                      <p className="text-xs text-slate-500">Due: {task.due_date}</p>
                    ) : null}
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  <Badge variant="secondary">{task.priority}</Badge>
                  <select
                    value={task.status}
                    onChange={(e) => handleStatusChange(task, e.target.value as TaskStatus)}
                    className="h-8 rounded-md border bg-white px-2 text-xs"
                  >
                    <option value="todo">To Do</option>
                    <option value="in_progress">In Progress</option>
                    <option value="done">Done</option>
                  </select>
                  <Button
                    variant="ghost"
                    size="icon"
                    onClick={() => handleDelete(task.id)}
                    aria-label="Delete task"
                  >
                    <Trash2 className="h-4 w-4 text-red-500" />
                  </Button>
                </div>
              </CardContent>
            </Card>
          ))}
        </div>
      )}
    </div>
  );
}