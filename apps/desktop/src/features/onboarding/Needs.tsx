// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Sayfanın gerekenleri ve ölçülmüş durumları. */
import { tr } from "@/i18n/tr";
import type { PageStatus } from "./requirements";
import { REQ_ICON } from "./reqIcon";
import "./intro.css";

const g = tr.guide;

export function Needs({ status, title = g.needsTitle }: { status: PageStatus; title?: string }) {
  return (
    <div className="pgi-needs">
      <h2>{title}</h2>
      <ul>
        {status.needs.map(({ key, state }) => {
          const Icon = REQ_ICON[state];
          return (
            <li key={key} data-state={state}>
              <Icon aria-hidden className="size-4" />
              <span>{g.req[key].name}</span>
              <em>{g.reqState[state]}</em>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
