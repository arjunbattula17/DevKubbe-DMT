// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
import { useState } from "react";
import { actions, useAction } from "@/api/hooks";
import type { ProjectDetail } from "@/api/types";
import { Button, Dialog, ErrorNote, Field, Input, Textarea } from "@/components/ui";
import { tr } from "@/i18n/tr";

export function NewProjectDialog({ open, onClose, onCreated }: { open: boolean; onClose: () => void; onCreated: (p: ProjectDetail) => void }) {
  const [f, setF] = useState({ name: "", slug: "", domain: "", gsc: "", repo: "", server: "", tags: "", description: "" });
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });
  const create = useAction(
    () => {
      const connections = [];
      if (f.gsc.trim()) connections.push({ kind: "gsc", config: { property: f.gsc.trim() } });
      if (f.repo.trim()) connections.push({ kind: "repo", config: { path: f.repo.trim() } });
      return actions.post<ProjectDetail>("/api/projects", {
        name: f.name,
        slug: f.slug.trim() || undefined,
        primary_domain: f.domain.trim() || undefined,
        server_ref: f.server.trim() || undefined,
        description: f.description.trim() || undefined,
        tags: f.tags.split(",").map((t) => t.trim()).filter(Boolean),
        connections,
      });
    },
    [["projects"]],
  );

  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={tr.projects.form.titleNew}
      wide
      footer={
        <>
          <Button onClick={onClose}>{tr.common.cancel}</Button>
          <Button
            variant="primary"
            busy={create.isPending}
            disabled={!f.name.trim()}
            onClick={() =>
              create.mutate(undefined, {
                onSuccess: (p) => {
                  setF({ name: "", slug: "", domain: "", gsc: "", repo: "", server: "", tags: "", description: "" });
                  onCreated(p);
                },
              })
            }
          >
            {tr.projects.form.create}
          </Button>
        </>
      }
    >
      <div className="grid gap-4 md:grid-cols-2">
        <Field label={tr.projects.form.name}>
          <Input value={f.name} onChange={set("name")} autoFocus />
        </Field>
        <Field label={tr.projects.form.slug} hint={tr.projects.form.slugHint}>
          <Input value={f.slug} onChange={set("slug")} />
        </Field>
        <Field label={tr.projects.form.domain} hint={tr.projects.form.domainHint}>
          <Input value={f.domain} onChange={set("domain")} />
        </Field>
        <Field label={tr.projects.form.gsc} hint={tr.projects.form.gscHint}>
          <Input value={f.gsc} onChange={set("gsc")} />
        </Field>
        <Field label={tr.projects.form.repo} hint={tr.projects.form.repoHint}>
          <Input value={f.repo} onChange={set("repo")} />
        </Field>
        <Field label={tr.projects.form.server} hint={tr.projects.form.serverHint}>
          <Input value={f.server} onChange={set("server")} />
        </Field>
        <Field label={tr.projects.form.tags} hint={tr.projects.form.tagsHint}>
          <Input value={f.tags} onChange={set("tags")} />
        </Field>
        <Field label={tr.projects.form.description}>
          <Textarea value={f.description} onChange={set("description")} />
        </Field>
      </div>
      <div className="mt-3">
        <ErrorNote error={create.error} />
      </div>
    </Dialog>
  );
}
