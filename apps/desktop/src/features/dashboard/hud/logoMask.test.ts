// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Logo maskesi: saydam logoda saydamlık, beyaz zeminli logoda zemin renginden uzaklık; boş ya da düz dolu görsel
 * maske üretmez (parçacıklar uydurma biçime toplanmaz). */
import { describe, expect, it } from "vitest";
import { maskFromImageData } from "./logoMask";

function image(w: number, h: number, paint: (x: number, y: number) => [number, number, number, number]) {
  const data = new Uint8ClampedArray(w * h * 4);
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) data.set(paint(x, y), (y * w + x) * 4);
  return { width: w, height: h, data };
}
const inSquare = (x: number, y: number) => x >= 10 && x < 30 && y >= 10 && y < 30;

describe("maskFromImageData", () => {
  it("saydam zeminde yalnız opak pikseller", () => {
    const m = maskFromImageData(image(40, 40, (x, y) => (inSquare(x, y) ? [255, 0, 0, 255] : [0, 0, 0, 0])));
    expect(m?.ink.length).toBe(400);
    expect(m?.ink[0]).toBe(10 * 40 + 10);
  });

  it("beyaz zeminli logoda zemin elenir", () => {
    const m = maskFromImageData(image(40, 40, (x, y) => (inSquare(x, y) ? [20, 40, 120, 255] : [255, 255, 255, 255])));
    expect(m?.ink.length).toBe(400);
  });

  it("renkli zemin üstündeki simgede baskın zemin rengi ayıklanır", () => {
    const m = maskFromImageData(image(40, 40, (x, y) => (inSquare(x, y) ? [201, 164, 98, 255] : x < 2 && y < 2 ? [0, 0, 0, 0] : [22, 53, 44, 255])));
    expect(m?.ink.length).toBe(400);
  });

  it("saydam zeminde tek renkli büyük işaret silinmez", () => {
    const big = (x: number, y: number) => x >= 2 && x < 38 && y >= 2 && y < 38;
    expect(maskFromImageData(image(40, 40, (x, y) => (big(x, y) ? [255, 0, 0, 255] : [0, 0, 0, 0])))?.ink.length).toBe(36 * 36);
  });

  it("boş görsel ve belirgin zemini olmayan fotoğraf maske üretmez", () => {
    expect(maskFromImageData(image(40, 40, () => [0, 0, 0, 0]))).toBeNull();
    const noise = (x: number, y: number) => ((x * 73856093) ^ (y * 19349663)) >>> 0;
    expect(maskFromImageData(image(40, 40, (x, y) => [noise(x, y) & 255, (noise(x, y) >> 8) & 255, (noise(x, y) >> 16) & 255, 255]))).toBeNull();
  });
});
