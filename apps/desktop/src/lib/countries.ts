// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
import { LANG } from "@/i18n/lang";

/** Search Console ülke kodları ISO 3166-1 alpha-3'tür (küçük harf, ör. "tur"); ülke adı için `Intl.DisplayNames`
 * alpha-2 ister. En çok görülen ülkeler için eşleme burada; eşleşmeyen kodlar büyük harfle gösterilir. */
const ALPHA3_TO_2: Record<string, string> = {
  tur: "TR", sau: "SA", are: "AE", egy: "EG", pak: "PK", ind: "IN", idn: "ID", mys: "MY", mar: "MA", dza: "DZ",
  tun: "TN", lby: "LY", irq: "IQ", irn: "IR", jor: "JO", lbn: "LB", syr: "SY", yem: "YE", kwt: "KW", qat: "QA",
  bhr: "BH", omn: "OM", afg: "AF", bgd: "BD", kaz: "KZ", uzb: "UZ", tkm: "TM", tjk: "TJ", kgz: "KG", aze: "AZ",
  alb: "AL", bgr: "BG", bih: "BA", mkd: "MK", srb: "RS", kos: "XK", grc: "GR", cyp: "CY", rou: "RO", mda: "MD",
  ukr: "UA", rus: "RU", blr: "BY", geo: "GE", arm: "AM", deu: "DE", fra: "FR", gbr: "GB", esp: "ES", ita: "IT",
  nld: "NL", bel: "BE", che: "CH", aut: "AT", swe: "SE", nor: "NO", dnk: "DK", fin: "FI", pol: "PL", cze: "CZ",
  svk: "SK", hun: "HU", hrv: "HR", svn: "SI", prt: "PT", irl: "IE", isl: "IS", lux: "LU", mlt: "MT", usa: "US",
  can: "CA", mex: "MX", bra: "BR", arg: "AR", chl: "CL", col: "CO", per: "PE", ven: "VE", aus: "AU", nzl: "NZ",
  chn: "CN", jpn: "JP", kor: "KR", tha: "TH", vnm: "VN", phl: "PH", sgp: "SG", nga: "NG", zaf: "ZA", ken: "KE",
  eth: "ET", gha: "GH", sdn: "SD", som: "SO", sen: "SN", mli: "ML", ner: "NE", tcd: "TD", civ: "CI", cmr: "CM",
  hkg: "HK", mac: "MO", twn: "TW", mdv: "MV", mus: "MU", lie: "LI", and: "AD", mco: "MC", smr: "SM",
  est: "EE", lva: "LV", ltu: "LT", mne: "ME", isr: "IL", pse: "PS", mng: "MN", npl: "NP", lka: "LK", mmr: "MM",
  khm: "KH", lao: "LA", cub: "CU", dom: "DO", ecu: "EC", bol: "BO", pry: "PY", ury: "UY", gtm: "GT", hnd: "HN",
  slv: "SV", nic: "NI", cri: "CR", pan: "PA", jam: "JM", tto: "TT", ago: "AO", moz: "MZ", tza: "TZ", uga: "UG",
  rwa: "RW", zmb: "ZM", zwe: "ZW", mdg: "MG", nam: "NA", bwa: "BW", cog: "CG", cod: "CD", gab: "GA", mrt: "MR",
  eri: "ER", dji: "DJ", xkk: "XK", brn: "BN", btn: "BT", prk: "KP", png: "PG", fji: "FJ", bhs: "BS", grl: "GL",
};

export function countryCodeTr(code3: string): string {
  const code2 = ALPHA3_TO_2[code3.toLowerCase()];
  if (!code2) return code3.toUpperCase();
  try {
    return new Intl.DisplayNames([LANG], { type: "region" }).of(code2) ?? code3.toUpperCase();
  } catch {
    return code3.toUpperCase();
  }
}
