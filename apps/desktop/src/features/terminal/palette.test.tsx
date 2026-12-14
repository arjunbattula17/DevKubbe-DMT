// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Komut paleti: süzme, klavye ile gezme ve çalıştırma. */
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { tr } from "@/i18n/tr";
import { Palette, type PaletteItem } from "./Palette";

afterEach(cleanup);

function items(run: Record<string, () => void>): PaletteItem[] {
  return [
    { id: "s:1", group: "OTURUMLAR", label: "Claude Code", hint: "BOŞTA", run: run.claude ?? (() => undefined) },
    { id: "s:2", group: "OTURUMLAR", label: "PowerShell", run: run.ps ?? (() => undefined) },
    { id: "a:split", group: "EYLEMLER", label: "Bölünmüş görünümü aç", run: run.split ?? (() => undefined) },
  ];
}

describe("Komut paleti", () => {
  it("kapalıyken hiçbir şey çizmez; açılınca grupları gösterir", () => {
    const { rerender } = render(<Palette open={false} onClose={() => undefined} getItems={() => items({})} />);
    expect(screen.queryByRole("dialog")).toBeNull();
    rerender(<Palette open onClose={() => undefined} getItems={() => items({})} />);
    expect(screen.getByRole("dialog")).toBeTruthy();
    expect(screen.getByText("OTURUMLAR")).toBeTruthy();
    expect(screen.getByText("EYLEMLER")).toBeTruthy();
  });

  it("yazdıkça Türkçe büyük/küçük harf duyarsız süzer, Enter seçileni çalıştırır ve kapatır", () => {
    const split = vi.fn();
    const onClose = vi.fn();
    render(<Palette open onClose={onClose} getItems={() => items({ split })} />);
    const input = screen.getByPlaceholderText(tr.terminal.palette.placeholder);
    fireEvent.change(input, { target: { value: "BÖLÜNMÜŞ" } });
    expect(screen.queryByText("Claude Code")).toBeNull();
    fireEvent.keyDown(input, { key: "Enter" });
    expect(split).toHaveBeenCalledOnce();
    expect(onClose).toHaveBeenCalledOnce();
  });

  it("ok tuşlarıyla gezer, Esc kapatır; eşleşme yoksa bildirir", () => {
    const ps = vi.fn();
    const onClose = vi.fn();
    render(<Palette open onClose={onClose} getItems={() => items({ ps })} />);
    const input = screen.getByPlaceholderText(tr.terminal.palette.placeholder);
    fireEvent.keyDown(input, { key: "ArrowDown" });
    fireEvent.keyDown(input, { key: "Enter" });
    expect(ps).toHaveBeenCalledOnce();
    fireEvent.change(input, { target: { value: "olmayan-bir-sey" } });
    expect(screen.getByText(tr.terminal.palette.none)).toBeTruthy();
    fireEvent.keyDown(input, { key: "Escape" });
    expect(onClose).toHaveBeenCalledTimes(2);
  });
});
