"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { AtSign, MessageSquare, Trash2, UserCheck } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { useAuth } from "@/components/providers/auth-provider";
import { Button } from "@/components/ui/button";
import { Select, Textarea } from "@/components/ui/form";
import { api, errorMessage } from "@/lib/api";
import { useMembers, useThread } from "@/lib/queries";
import type { EntityType, Thread } from "@/lib/types";
import { timeAgo } from "@/lib/utils";

interface Props {
  projectId: string;
  entityType: EntityType;
  entityId: string;
  /** QA engineers and up may choose the reviewer; every member can comment. */
  canAssign: boolean;
}

/** Discussion, @mentions and the reviewer of one artifact. */
export function CommentsPanel({ projectId, entityType, entityId, canAssign }: Props) {
  const queryClient = useQueryClient();
  const { user } = useAuth();
  const thread = useThread(projectId, entityType, entityId);
  const members = useMembers(projectId);
  const [body, setBody] = useState("");
  const [mentions, setMentions] = useState<string[]>([]);
  const key = ["project", projectId, "thread", entityType, entityId];
  const others = (members.data ?? []).filter((m) => m.user_id !== user?.id);

  const post = useMutation({
    mutationFn: () => api.post<Thread>(`/projects/${projectId}/comments`, {
      entity_type: entityType, entity_id: entityId, body: body.trim(),
      mentions: mentions.filter((id) => body.includes(`@${others.find((m) => m.user_id === id)?.name}`)),
    }),
    onSuccess: (t) => {
      queryClient.setQueryData(key, t);
      setBody("");
      setMentions([]);
    },
    onError: (err) => toast.error(errorMessage(err)),
  });
  const remove = useMutation({
    mutationFn: (id: string) => api.delete(`/projects/${projectId}/comments/${id}`),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: key }),
    onError: (err) => toast.error(errorMessage(err)),
  });
  const assign = useMutation({
    mutationFn: (assigneeId: string) => api.put(`/projects/${projectId}/assignments`, {
      entity_type: entityType, entity_id: entityId, assignee_id: assigneeId || null,
    }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: key });
      toast.success("Reviewer updated");
    },
    onError: (err) => toast.error(errorMessage(err)),
  });

  const t = thread.data;
  return (
    <section className="grid gap-3 border-t pt-3 text-sm" aria-label="Discussion">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="flex items-center gap-1.5 font-medium">
          <MessageSquare className="size-4" />
          Discussion {t && t.comments.length > 0 && <span className="text-muted-foreground">({t.comments.length})</span>}
        </h3>
        <label className="flex items-center gap-2 text-xs text-muted-foreground">
          <UserCheck className="size-4" />
          Reviewer
          {canAssign ? (
            <Select aria-label="Reviewer" className="h-8 w-44 text-xs" value={t?.assignee?.id ?? ""} disabled={assign.isPending}
              onChange={(e) => assign.mutate(e.target.value)}>
              <option value="">Nobody</option>
              {(members.data ?? []).map((m) => <option key={m.user_id} value={m.user_id}>{m.name}</option>)}
            </Select>
          ) : (
            <span>{t?.assignee?.name ?? "Nobody"}</span>
          )}
        </label>
      </div>
      {t?.comments.length ? (
        <ul className="grid gap-2">
          {t.comments.map((c) => (
            <li key={c.id} className="rounded-md bg-muted/40 px-3 py-2">
              <p className="flex items-center justify-between gap-2 text-xs text-muted-foreground">
                <span>
                  <span className="font-medium text-foreground">{c.author_name}</span> · {timeAgo(c.created_at)}
                  {c.edited_at && " · edited"}
                </span>
                {c.author_id === user?.id && (
                  <Button variant="ghost" size="icon" className="size-6" aria-label="Delete comment" onClick={() => remove.mutate(c.id)}>
                    <Trash2 />
                  </Button>
                )}
              </p>
              <p className="whitespace-pre-wrap">{c.body}</p>
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-xs text-muted-foreground">No comments yet.</p>
      )}
      <form className="grid gap-2" onSubmit={(e) => {
        e.preventDefault();
        if (body.trim()) post.mutate();
      }}>
        <Textarea aria-label="Add a comment" placeholder="Add a comment" rows={2} maxLength={5000} value={body}
          onChange={(e) => setBody(e.target.value)} />
        <div className="flex flex-wrap items-center justify-between gap-2">
          {others.length > 0 ? (
            <label className="flex items-center gap-1.5 text-xs text-muted-foreground">
              <AtSign className="size-4" />
              <Select aria-label="Mention someone" className="h-8 w-44 text-xs" value="" onChange={(e) => {
                const m = others.find((x) => x.user_id === e.target.value);
                if (!m) return;
                setMentions((cur) => [...new Set([...cur, m.user_id])]);
                setBody((b) => `${b}${b && !b.endsWith(" ") ? " " : ""}@${m.name} `);
              }}>
                <option value="">Mention…</option>
                {others.map((m) => <option key={m.user_id} value={m.user_id}>{m.name}</option>)}
              </Select>
            </label>
          ) : <span />}
          <Button type="submit" size="sm" disabled={!body.trim()} loading={post.isPending}>Comment</Button>
        </div>
      </form>
    </section>
  );
}
