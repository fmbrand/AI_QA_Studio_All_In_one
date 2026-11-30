"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Bell } from "lucide-react";
import { useRouter } from "next/navigation";

import { Button } from "@/components/ui/button";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel, DropdownMenuSeparator, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { api } from "@/lib/api";
import { useNotifications } from "@/lib/queries";
import type { EntityType } from "@/lib/types";
import { timeAgo } from "@/lib/utils";

export const ENTITY_TAB: Record<EntityType, string> = {
  requirement: "requirements",
  gap: "gaps",
  test_case: "test-cases",
  bug_report: "bugs",
  automation_script: "automation",
  design_screen: "designs",
};

/** Mentions, review requests and comments on what you review. */
export function Inbox() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const inbox = useNotifications();
  const read = useMutation({
    mutationFn: (id?: string) => api.post("/notifications/read" + (id ? `?notification_id=${id}` : "")),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["notifications"] }),
  });
  const unread = inbox.data?.unread ?? 0;
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button variant="ghost" size="icon" aria-label={unread ? `Notifications, ${unread} unread` : "Notifications"} className="relative">
          <Bell />
          {unread > 0 && (
            <span className="absolute -right-0.5 -top-0.5 min-w-4 rounded-full bg-destructive px-1 text-[10px] font-semibold leading-4 text-destructive-foreground">
              {unread > 9 ? "9+" : unread}
            </span>
          )}
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-80">
        <DropdownMenuLabel className="flex items-center justify-between">
          Notifications
          {unread > 0 && (
            <button className="text-xs font-normal text-primary hover:underline" onClick={() => read.mutate(undefined)}>Mark all read</button>
          )}
        </DropdownMenuLabel>
        <DropdownMenuSeparator />
        {!inbox.data?.items.length && <p className="px-2 py-3 text-sm text-muted-foreground">Nothing yet.</p>}
        {inbox.data?.items.slice(0, 15).map((n) => (
          <DropdownMenuItem key={n.id} className="grid gap-0.5" onSelect={() => {
            if (!n.read_at) read.mutate(n.id);
            router.push(`/projects/${n.project_id}/${ENTITY_TAB[n.entity_type]}`);
          }}>
            <span className={n.read_at ? "text-sm text-muted-foreground" : "text-sm font-medium"}>{n.summary}</span>
            <span className="text-xs text-muted-foreground">{timeAgo(n.created_at)}</span>
          </DropdownMenuItem>
        ))}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
