// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** English dictionary (Faz 91). Split into parts so each can be maintained separately; the `Messages` type forces
 * exactly the same keys, function signatures and list lengths as the Turkish dictionary. */
import type { Messages } from "../messages";
import { g1 } from "./en/g1";
import { g2 } from "./en/g2";
import { g3 } from "./en/g3";
import { g4 } from "./en/g4";
import { g5 } from "./en/g5";
import { g6 } from "./en/g6";
import { g7 } from "./en/g7";
import { g8 } from "./en/g8";
import { g9 } from "./en/g9";

export const en: Messages = { ...g1, ...g2, ...g3, ...g4, ...g5, ...g6, ...g7, ...g8, ...g9 };
