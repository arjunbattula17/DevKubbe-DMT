// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
//! DevKubbe (eski adı Project Control Center, PCC) — Tauri kabuğu.
//! İş mantığı burada YOKTUR; kabuk yalnızca pencere, tepsi, kısayol ve çekirdek sürecinin
//! yaşam döngüsünü yönetir. Tüm iş Python çekirdeğindedir (core/).

mod connection;
mod sidecar;
mod tray;
mod update;
mod widget;

use tauri::{RunEvent, WindowEvent};
use tauri_plugin_autostart::MacosLauncher;
use tauri_plugin_global_shortcut::{Code, Modifiers, Shortcut, ShortcutState};

const TRAY_ARG: &str = "--tepside";

/// Faz 30: gsc-panel devreden çıktı; widget artık PCC'den açılır — "Windows açılışında başlat" bir kez kendiliğinden
/// açılır. İşaret dosyası olduğu için kullanıcı sonra Ayarlar'dan kapatırsa yeniden açılmaz. Geliştirme derlemesi
/// kaydedilmez (Windows'a geçici exe yolu yazılırdı).
#[cfg(not(debug_assertions))]
fn enable_autostart_once(app: &tauri::AppHandle) {
    use tauri::Manager;
    use tauri_plugin_autostart::ManagerExt;
    let Ok(dir) = app.path().app_local_data_dir() else {
        return;
    };
    let marker = dir.join("acilista-baslat-v1");
    if marker.exists() {
        return;
    }
    if app.autolaunch().enable().is_ok() {
        let _ = std::fs::create_dir_all(&dir);
        let _ = std::fs::write(&marker, b"1");
    }
}

/// Genel kısayollar (Ctrl+Alt+P pencere, Ctrl+Alt+G widget) çalışma anında kaydedilir: eklenti oluşturucusuna
/// verilen kısayol kaydedilemezse eklenti kurulumu hata verir ve uygulama hiç açılmaz. Tuşu başka bir program
/// (ör. geri açılan gsc-panel) tutuyorsa DevKubbe yine açılır, yalnız o kısayol çalışmaz (hata yok sayılır).
fn register_key_soft(app: &tauri::AppHandle, key: Shortcut) {
    use tauri_plugin_global_shortcut::GlobalShortcutExt;
    let _ = app.global_shortcut().register(key);
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    let toggle = Shortcut::new(Some(Modifiers::CONTROL | Modifiers::ALT), Code::KeyP);
    let widget_key = Shortcut::new(Some(Modifiers::CONTROL | Modifiers::ALT), Code::KeyG);

    let app = tauri::Builder::default()
        // Tek örnek: ikinci açılış mevcut pencereyi öne getirir (ilk kaydedilen eklenti olmalı).
        .plugin(tauri_plugin_single_instance::init(|app, _args, _cwd| tray::show_main(app)))
        .plugin(tauri_plugin_autostart::init(MacosLauncher::LaunchAgent, Some(vec![TRAY_ARG])))
        .plugin(tauri_plugin_notification::init())
        .plugin(tauri_plugin_opener::init())
        .plugin(
            tauri_plugin_window_state::Builder::default()
                // Görünürlüğü yalnız setup() kararlaştırır (Windows açılışında ana pencere tepside kalsın, Faz 24).
                .with_state_flags(
                    tauri_plugin_window_state::StateFlags::all()
                        & !tauri_plugin_window_state::StateFlags::VISIBLE,
                )
                // Widget her açılışta çalışma alanının sağ üstüne yerleşir (Faz 31).
                .with_denylist(&[widget::LABEL])
                .build(),
        )
        // Faz 52: genel anahtar tauri.conf.json'da; sunucu adresi ve oturum çalışma anında verilir (update.rs).
        .plugin(tauri_plugin_updater::Builder::new().build())
        .plugin(
            // Kısayollar burada verilmez (setup()'ta `register_key_soft`); genel işleyici çalışma anında
            // kaydedilenleri de yakalar.
            tauri_plugin_global_shortcut::Builder::new()
                .with_handler(move |app, shortcut, event| {
                    if event.state() != ShortcutState::Pressed {
                        return;
                    }
                    if shortcut == &toggle {
                        tray::toggle_main(app);
                    } else if shortcut == &widget_key {
                        widget::hotkey(app);
                    }
                })
                .build(),
        )
        .manage(sidecar::CoreState::new())
        .invoke_handler(tauri::generate_handler![
            sidecar::core_status,
            sidecar::restart_core,
            connection::connection_get,
            connection::connection_set,
            connection::session_get,
            connection::session_set,
            connection::session_clear,
            update::update_install,
            update::update_public_check,
            widget::open_main_window,
            widget::widget_hide,
            widget::widget_placement,
            widget::widget_set_placement
        ])
        .setup(move |app| {
            widget::init(app.handle())?;
            tray::build(app.handle())?;
            sidecar::start(app.handle().clone());
            #[cfg(not(debug_assertions))]
            enable_autostart_once(app.handle());
            register_key_soft(app.handle(), toggle);
            register_key_soft(app.handle(), widget_key);
            // Widget her açılışta görünür (Faz 31). Ana pencere yalnız elle açılışta; Windows açılışında tepside kalır.
            widget::show(app.handle(), false);
            if !std::env::args().any(|a| a == TRAY_ARG) {
                tray::show_main(app.handle());
            }
            Ok(())
        })
        .on_window_event(|window, event| {
            // Kapat düğmesi uygulamayı kapatmaz; pencereyi gizler (çıkış tepsi menüsünden). Widget Alt+F4 ile gizlenir.
            if let WindowEvent::CloseRequested { api, .. } = event {
                if window.label() == "main" || window.label() == widget::LABEL {
                    api.prevent_close();
                    let _ = window.hide();
                }
            }
        })
        .build(tauri::generate_context!())
        .expect("DevKubbe başlatılamadı");

    app.run(|app, event| {
        if let RunEvent::Exit = event {
            sidecar::stop(app);
        }
    });
}
