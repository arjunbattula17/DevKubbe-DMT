// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Sözlük türü (Faz 91): Türkçe sözlüğün biçimi; metin değerleri `string`e genişletilir, işlevlerin imzası ve dizi
 * uzunlukları korunur. Her dil bu türü tam karşılamak zorundadır (eksik/fazla anahtar derleme hatasıdır).
 * Metin olmayan sabitler (rozet tonu: `tone`, `statusTone`) genişletilmez; her dilde aynı değeri taşır. */
import type { TrDict } from "./locales/tr";

type Constant = "tone" | "statusTone";

export type Widen<T> = T extends string
  ? string
  : T extends (...args: infer A) => infer R
    ? (...args: A) => Widen<R>
    : T extends object
      ? { readonly [K in keyof T]: K extends Constant ? T[K] : Widen<T[K]> }
      : T;

export type Messages = Widen<TrDict>;
