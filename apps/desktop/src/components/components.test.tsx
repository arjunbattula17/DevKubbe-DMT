// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { HealthBadge, JobStatusBadge, UnavailableBadge } from "./status";
import { Dialog, Switch, Table, overflowTabs } from "./ui";

afterEach(cleanup);

describe("bileşenler Türkçe metin gösterir", () => {
  it("çalışmayan özellik rozeti nedenini ipucunda söyler", () => {
    render(<UnavailableBadge title="Proje klonu gerekir" />);
    expect(screen.getByText("Bu sürümde kapalı").getAttribute("title")).toBe("Proje klonu gerekir");
  });
  it("durum rozetleri", () => {
    render(
      <div>
        <JobStatusBadge status="retrying" />
        <HealthBadge status="pending_phase" />
      </div>,
    );
    expect(screen.getByText("Yeniden denenecek")).toBeTruthy();
    expect(screen.getByText("Henüz yok")).toBeTruthy();
  });
});

describe("anahtar ve tablo", () => {
  it("anahtar durumunu erişilebilir biçimde söyler, tıklanınca tersini bildirir", () => {
    const onChange = vi.fn();
    const { rerender } = render(<Switch checked={false} label="Yedek planı" onChange={onChange} />);
    const sw = screen.getByRole("switch", { name: "Yedek planı" });
    expect(sw.getAttribute("aria-checked")).toBe("false");
    fireEvent.click(sw);
    expect(onChange).toHaveBeenLastCalledWith(true);
    rerender(<Switch checked label="Yedek planı" onChange={onChange} />);
    expect(sw.getAttribute("aria-checked")).toBe("true");
    fireEvent.click(sw);
    expect(onChange).toHaveBeenLastCalledWith(false);
  });
  it("kapalı anahtar tıklamayı iletmez", () => {
    const onChange = vi.fn();
    const { getByRole } = render(<Switch checked={false} disabled label="Yedek planı" onChange={onChange} />);
    fireEvent.click(getByRole("switch"));
    expect(onChange).not.toHaveBeenCalled();
  });
  it("sayı sütunlarının başlığı sağa hizalanır", () => {
    const { getByText } = render(
      <Table head={["Proje", "Sayfa"]} numeric={[1]}>
        <tr><td>{"a"}</td><td>{"1"}</td></tr>
      </Table>,
    );
    expect(getByText("Sayfa").className).toContain("text-right");
    expect(getByText("Proje").className).not.toContain("text-right");
  });
});

describe("sekme şeridi taşması", () => {
  const size = { avail: 300, widths: [100, 100, 100, 100, 100], more: 60 };
  it("ölçüm yoksa ya da hepsi sığıyorsa menü yok", () => {
    expect(overflowTabs(5, 0, null).size).toBe(0);
    expect(overflowTabs(5, 0, { avail: 0, widths: [], more: 0 }).size).toBe(0);
    expect(overflowTabs(5, 0, { ...size, avail: 500 }).size).toBe(0);
  });
  it("sığmayanlar sırayla Diğer menüsüne gider", () => {
    expect([...overflowTabs(5, 0, size)]).toEqual([2, 3, 4]);
  });
  it("seçili sekme menüye düşmez, şeritte kalır", () => {
    expect([...overflowTabs(5, 4, size)]).toEqual([1, 2, 3]);
  });
});

describe("pencere: kapanışa yalnız open karar verir", () => {
  const proto = HTMLDialogElement.prototype;
  const orig = { showModal: proto.showModal, close: proto.close };
  beforeAll(() => {
    proto.showModal = function showModal(this: HTMLDialogElement) {
      this.open = true;
    };
    proto.close = function close(this: HTMLDialogElement) {
      this.open = false;
    };
  });
  afterAll(() => {
    proto.showModal = orig.showModal;
    proto.close = orig.close;
  });

  it("Esc (cancel) pencereyi kendiliğinden kapatmaz: kapatmayı reddeden üst bileşende açık kalır", () => {
    const onClose = vi.fn();
    render(<Dialog open title="Push" onClose={onClose}>{"push sürüyor"}</Dialog>);
    const dlg = document.querySelector("dialog") as HTMLDialogElement;
    expect(dlg.open).toBe(true);
    const ev = new Event("cancel", { cancelable: true });
    act(() => {
      dlg.dispatchEvent(ev);
    });
    expect(ev.defaultPrevented).toBe(true);
    expect(onClose).toHaveBeenCalledTimes(1);
    expect(dlg.open).toBe(true);
  });

  it("pencerenin erişilebilir adı başlığıdır", () => {
    render(<Dialog open title="Push" onClose={vi.fn()}>{"push sürüyor"}</Dialog>);
    expect(screen.getByRole("dialog", { name: "Push" })).toBeTruthy();
  });

  it("tarayıcı yine de kapattıysa ve open hâlâ true ise pencere yeniden açılır", () => {
    const onClose = vi.fn();
    render(<Dialog open title="Push" onClose={onClose}>{"push sürüyor"}</Dialog>);
    const dlg = document.querySelector("dialog") as HTMLDialogElement;
    act(() => {
      dlg.open = false;
      dlg.dispatchEvent(new Event("close"));
    });
    expect(onClose).toHaveBeenCalledTimes(1);
    expect(dlg.open).toBe(true);
  });
});
