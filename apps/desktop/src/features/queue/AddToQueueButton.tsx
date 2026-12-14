// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** "Kontrol kuyruğuna ekle" düğmesi (Sayfa ayrıntısı ve başka sayfalarda yeniden kullanılır). Sayfanın açık kaydı
 *  varsa düğme yerine kuyruktaki kayda giden bağlantı görünür. İzleyici düğmeyi görmez. */
import { ListChecks, ListPlus } from "lucide-react";
import { Link } from "react-router";
import { Button, ErrorNote } from "@/components/ui";
import { useCan } from "@/features/auth/context";
import { tr } from "@/i18n/tr";
import { useReviewAdd, useReviewItems } from "./api";

const q = tr.queue;

export function AddToQueueButton({ projectId, pageId, url, size = "sm" }: {
  projectId: number;
  pageId?: number | null;
  url?: string;
  size?: "sm" | "md";
}) {
  const { edit } = useCan();
  const existing = useReviewItems({ project_id: projectId, page_id: pageId ?? undefined, status: "acik", q: pageId ? undefined : url }, Boolean(pageId || url));
  const add = useReviewAdd();
  const open = existing.data?.items.find((i) => (pageId ? i.page_id === pageId : i.url === url));
  if (open) {
    return (
      <Link to={`/kontrol-kuyrugu?kayit=${open.id}`}
        className="inline-flex h-8 items-center gap-1.5 whitespace-nowrap rounded-lg border border-line bg-panel px-2.5 text-ui font-medium text-accent hover:bg-panel-2">
        <ListChecks className="size-3.5" />
        {q.inQueue(q.status[open.status] ?? open.status)}
      </Link>
    );
  }
  if (!edit) return null;
  return (
    <>
      <Button size={size} icon={<ListPlus className="size-3.5" />} busy={add.isPending}
        onClick={() => add.mutate(pageId ? { page_id: pageId } : { project_id: projectId, url })}>
        {q.addButton}
      </Button>
      {add.error ? <ErrorNote error={add.error} /> : null}
    </>
  );
}
