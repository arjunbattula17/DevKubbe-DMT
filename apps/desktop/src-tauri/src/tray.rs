// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
//! Sistem tepsisi: pencere kapatılınca uygulama tepside çalışmaya devam eder (zamanlanmış işler sürer).

use crate::widget::{self, Placement, PlacementItems};
use tauri::menu::{CheckMenuItem, IsMenuItem, Menu, MenuItem, PredefinedMenuItem, Submenu};
use tauri::tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent};
use tauri::{AppHandle, Emitter, Manager, Wry};

pub fn show_main(app: &AppHandle) {
    if let Some(w) = app.get_webview_window("main") {
        let _ = w.unminimize();
        let _ = w.show();
        let _ = w.set_focus();
    }
}

pub fn toggle_main(app: &AppHandle) {
    if let Some(w) = app.get_webview_window("main") {
        if w.is_visible().unwrap_or(false) && w.is_focused().unwrap_or(false) {
            let _ = w.hide();
        } else {
            show_main(app);
        }
    }
}

pub fn build(app: &AppHandle) -> tauri::Result<()> {
    let open = MenuItem::with_id(app, "ac", "DevKubbe'yi aç", true, None::<&str>)?;
    let show_widget = MenuItem::with_id(app, "widget", "Widget'ı göster  (Ctrl+Alt+G)", true, None::<&str>)?;
    let current = widget::placement();
    let placements = Placement::ALL
        .into_iter()
        .map(|p| {
            CheckMenuItem::with_id(app, format!("konum:{}", p.key()), p.label(), true, p == current, None::<&str>)
                .map(|item| (p, item))
        })
        .collect::<tauri::Result<Vec<_>>>()?;
    let placement_refs: Vec<&dyn IsMenuItem<Wry>> = placements.iter().map(|(_, item)| item as &dyn IsMenuItem<Wry>).collect();
    let placement_menu = Submenu::with_items(app, "Widget konumu", true, &placement_refs)?;
    let health = MenuItem::with_id(app, "sistem", "Sistem durumu", true, None::<&str>)?;
    let quit = MenuItem::with_id(app, "cikis", "Çıkış", true, None::<&str>)?;
    let sep = PredefinedMenuItem::separator(app)?;
    let menu = Menu::with_items(app, &[&open, &show_widget, &placement_menu, &health, &sep, &quit])?;
    app.manage(PlacementItems(placements));

    TrayIconBuilder::with_id("pcc-tray")
        .icon(app.default_window_icon().cloned().expect("uygulama simgesi yok"))
        .tooltip("DevKubbe")
        .menu(&menu)
        .show_menu_on_left_click(false)
        .on_menu_event(|app, event| match event.id.as_ref() {
            "ac" => show_main(app),
            "widget" => widget::show(app, true),
            "sistem" => {
                show_main(app);
                let _ = app.emit_to("main", "navigate", "/sistem");
            }
            "cikis" => app.exit(0),
            id => {
                if let Some(p) = id.strip_prefix("konum:").and_then(Placement::from_key) {
                    widget::set_placement(app, p);
                }
            }
        })
        .on_tray_icon_event(|tray, event| {
            if let TrayIconEvent::Click { button: MouseButton::Left, button_state: MouseButtonState::Up, .. } = event {
                show_main(tray.app_handle());
            }
        })
        .build(app)?;
    Ok(())
}
