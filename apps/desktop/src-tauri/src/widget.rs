// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
//! Masaüstü widget'ı (Faz 31): ana pencereden ayrı, çerçevesiz, görev çubuğunda görünmeyen küçük pencere. Birincil
//! ekranın çalışma alanının sağ üstünde durur ve PCC çalıştığı sürece açıktır (gsc-panel widget'ının karşılığı).
//! Faz 17/24'te ana pencere "widget moduna" dönüşüyordu; program açılınca widget kayboluyordu.
//!
//! Konum üç türlüdür (gsc-panel'deki gibi, varsayılan "masaüstünde"):
//! - masaüstünde: başka bir uygulama öne gelince arkaya gider, masaüstüne dönülünce (Win+D) öne gelir;
//! - normal pencere;
//! - her zaman üstte.
//!
//! Seçim uygulamanın yerel veri klasöründe (`widget-konum`) saklanır.
//!
//! Boy ayarlanabilir (Faz 32): kullanıcı pencereyi kenarından sürükleyip boyutlandırabilir. Henüz özel bir boy
//! seçilmediyse ilk açılışta genişlik sabit, yükseklik çalışma alanının altına kadar iner ("aşağı kadar açılır").
//! Kullanıcı yeniden boyutlandırınca o boy `widget-boyut` dosyasına (mantıksal piksel, "GENxYÜK") yazılır ve sonraki
//! açılışlarda hep o boy kullanılır; `place()`'in kendi `set_size` çağrıları (konum/çözünürlük değişince yeniden
//! hizalama) kullanıcı boyutlandırması sayılmaz (bkz. `LAST_SIZE`).

use std::sync::atomic::{AtomicU8, Ordering};
use std::sync::Mutex;
use tauri::menu::CheckMenuItem;
use tauri::{
    AppHandle, Emitter, Manager, PhysicalPosition, PhysicalSize, WebviewUrl, WebviewWindow, WebviewWindowBuilder, Wry,
};

pub const LABEL: &str = "widget";
/// Mantıksal piksel; özel boy yoksa ilk açılışta kullanılır (yükseklik aşağı kadar iner, bkz. `geometry`).
const WIDTH: f64 = 360.0;
/// Yalnız hiçbir ekran bulunamayan uç durumda (kurulumda) ilk `inner_size` için.
const HEIGHT_FALLBACK: f64 = 640.0;
const MIN_WIDTH: f64 = 280.0;
const MIN_HEIGHT: f64 = 220.0;
const MARGIN: f64 = 12.0;
const PLACEMENT_FILE: &str = "widget-konum";
const SIZE_FILE: &str = "widget-boyut";

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Placement {
    Desktop,
    Normal,
    OnTop,
}

impl Placement {
    pub const ALL: [Placement; 3] = [Placement::Desktop, Placement::Normal, Placement::OnTop];

    pub fn key(self) -> &'static str {
        match self {
            Placement::Desktop => "masaustu",
            Placement::Normal => "normal",
            Placement::OnTop => "ustte",
        }
    }

    pub fn label(self) -> &'static str {
        match self {
            Placement::Desktop => "Masaüstünde (pencerelerin arkasında)",
            Placement::Normal => "Normal pencere",
            Placement::OnTop => "Her zaman üstte",
        }
    }

    pub fn from_key(key: &str) -> Option<Self> {
        Self::ALL.into_iter().find(|p| p.key() == key.trim())
    }
}

static PLACEMENT: AtomicU8 = AtomicU8::new(0);
/// Kullanıcının seçtiği boy (mantıksal piksel); `None` = henüz seçilmedi, varsayılan (aşağı kadar) kullanılır.
static CUSTOM_SIZE: Mutex<Option<(f64, f64)>> = Mutex::new(None);
/// `place()`'in son uyguladığı fiziksel boy: bir `Resized` olayının kullanıcı sürüklemesi mi yoksa kendi
/// `set_size` çağrımızın yankısı mı olduğunu ayırt etmek için.
static LAST_SIZE: Mutex<(u32, u32)> = Mutex::new((0, 0));

pub fn placement() -> Placement {
    Placement::ALL[usize::from(PLACEMENT.load(Ordering::Relaxed)).min(Placement::ALL.len() - 1)]
}

fn custom_size() -> Option<(f64, f64)> {
    *CUSTOM_SIZE.lock().unwrap()
}

/// Tepsi menüsündeki konum seçenekleri: seçim widget'taki düğmeyle değişince işaretler de güncellenir.
pub struct PlacementItems(pub Vec<(Placement, CheckMenuItem<Wry>)>);

/// Tam pencerede açılacak rota: yalnız uygulama içi yol ("/trafik?site=3"); başka her şey ana sayfaya gider.
pub fn target(path: Option<&str>) -> &str {
    match path {
        Some(p) if p.starts_with('/') && !p.starts_with("//") && !p.contains('\\') && p.len() <= 512 => p,
        _ => "/",
    }
}

/// Widget'ın iç alanı (fiziksel piksel), çalışma alanının sağ üst köşesinde: x, y, genişlik, yükseklik.
/// `custom` yoksa (henüz boyutlandırılmadıysa) genişlik sabit, yükseklik çalışma alanının altına kadar iner.
fn geometry(x: i32, y: i32, width: u32, height: u32, scale: f64, custom: Option<(f64, f64)>) -> (i32, i32, u32, u32) {
    let m = (MARGIN * scale).round() as i32;
    let avail_w = (width as i32 - 2 * m).max(1);
    let avail_h = (height as i32 - 2 * m).max(1);
    let w = custom.map_or(WIDTH * scale, |(w, _)| w * scale).round() as i32;
    let h = custom.map_or(f64::from(avail_h), |(_, h)| h * scale).round() as i32;
    let w = w.clamp(1, avail_w) as u32;
    let h = h.clamp(1, avail_h) as u32;
    (x + width as i32 - w as i32 - m, y + m, w, h)
}

/// İç alan `(x, y)`'ye otursun diye dış çerçevenin konumu. Windows'ta çerçevesiz pencerenin görünmez kenarlıkları
/// (solda, sağda, altta ~8 px) dış çerçeveye dahildir; iç alanın dış köşeye uzaklığı düşülür.
fn outer_origin(x: i32, y: i32, inner: (i32, i32), outer: (i32, i32)) -> (i32, i32) {
    (x - (inner.0 - outer.0), y - (inner.1 - outer.1))
}

fn place(window: &WebviewWindow) {
    let Ok(Some(monitor)) = window.primary_monitor() else {
        return;
    };
    let area = monitor.work_area();
    let (x, y, w, h) = geometry(
        area.position.x,
        area.position.y,
        area.size.width,
        area.size.height,
        monitor.scale_factor(),
        custom_size(),
    );
    let _ = window.set_size(PhysicalSize::new(w, h));
    *LAST_SIZE.lock().unwrap() = (w, h);
    let (x, y) = match (window.inner_position(), window.outer_position()) {
        (Ok(inner), Ok(outer)) => outer_origin(x, y, (inner.x, inner.y), (outer.x, outer.y)),
        _ => (x, y),
    };
    let _ = window.set_position(PhysicalPosition::new(x, y));
}

/// Kullanıcı widget'ı sürükleyip boyutlandırdığında (`WindowEvent::Resized`) çağrılır; `place()`'in kendi
/// `set_size` çağrısının yankısıysa (son uygulanan boyla aynıysa) yok sayılır.
fn on_resized(app: &AppHandle, size: PhysicalSize<u32>) {
    {
        let mut last = LAST_SIZE.lock().unwrap();
        let close = |a: u32, b: u32| (a as i64 - b as i64).abs() <= 2;
        if close(size.width, last.0) && close(size.height, last.1) {
            return;
        }
        *last = (size.width, size.height);
    }
    let Some(window) = app.get_webview_window(LABEL) else {
        return;
    };
    let Ok(scale) = window.scale_factor() else {
        return;
    };
    let (w, h) = (f64::from(size.width) / scale, f64::from(size.height) / scale);
    if w < MIN_WIDTH || h < MIN_HEIGHT {
        return;
    }
    *CUSTOM_SIZE.lock().unwrap() = Some((w, h));
    save_size(app, (w, h));
    place(&window);
}

fn load(app: &AppHandle) -> Placement {
    app.path()
        .app_local_data_dir()
        .ok()
        .and_then(|dir| std::fs::read_to_string(dir.join(PLACEMENT_FILE)).ok())
        .and_then(|s| Placement::from_key(&s))
        .unwrap_or(Placement::Desktop)
}

fn save(app: &AppHandle, placement: Placement) {
    if let Ok(dir) = app.path().app_local_data_dir() {
        let _ = std::fs::create_dir_all(&dir);
        let _ = std::fs::write(dir.join(PLACEMENT_FILE), placement.key());
    }
}

/// Kaydedilmiş özel boy ("GENxYÜK", mantıksal piksel); bozuk ya da çok küçükse yok sayılır (varsayılana döner).
fn load_size(app: &AppHandle) -> Option<(f64, f64)> {
    let dir = app.path().app_local_data_dir().ok()?;
    let s = std::fs::read_to_string(dir.join(SIZE_FILE)).ok()?;
    let (w, h) = s.trim().split_once('x')?;
    let w: f64 = w.parse().ok()?;
    let h: f64 = h.parse().ok()?;
    (w >= MIN_WIDTH && h >= MIN_HEIGHT).then_some((w, h))
}

fn save_size(app: &AppHandle, size: (f64, f64)) {
    if let Ok(dir) = app.path().app_local_data_dir() {
        let _ = std::fs::create_dir_all(&dir);
        let _ = std::fs::write(dir.join(SIZE_FILE), format!("{}x{}", size.0, size.1));
    }
}

/// Widget penceresini kurup odak çalmadan gösterir; konum seçimi okunur, z-sırası izlenmeye başlar.
/// Görünür kurulur: tao odaksız gösterimi (`SW_SHOWNOACTIVATE`) yalnız pencere kurulurken yapar. Gizli kurulup sonra
/// gösterilen pencere öne geçip odağı alıyordu.
pub fn init(app: &AppHandle) -> tauri::Result<()> {
    PLACEMENT.store(load(app) as u8, Ordering::Relaxed);
    *CUSTOM_SIZE.lock().unwrap() = load_size(app);
    let mut builder = WebviewWindowBuilder::new(app, LABEL, WebviewUrl::App("index.html#/widget".into()))
        .title("DevKubbe Widget")
        .inner_size(WIDTH, HEIGHT_FALLBACK)
        .min_inner_size(MIN_WIDTH, MIN_HEIGHT)
        .decorations(false)
        .resizable(true)
        .maximizable(false)
        .skip_taskbar(true)
        .shadow(true)
        .focused(false)
        .visible(true);
    // Başka yerde görünüp kaymasın diye yaklaşık sağ üst köşede, doğru boyda kurulur; tam yeri `place` verir.
    if let Ok(Some(monitor)) = app.primary_monitor() {
        let area = monitor.work_area();
        let scale = monitor.scale_factor();
        let (x, y, w, h) =
            geometry(area.position.x, area.position.y, area.size.width, area.size.height, scale, custom_size());
        builder = builder
            .position(f64::from(x) / scale, f64::from(y) / scale)
            .inner_size(f64::from(w) / scale, f64::from(h) / scale);
    }
    let window = builder.build()?;
    let app_handle = app.clone();
    window.on_window_event(move |event| {
        if let tauri::WindowEvent::Resized(size) = event {
            on_resized(&app_handle, *size);
        }
    });
    place(&window);
    #[cfg(windows)]
    zorder::start(app.clone(), &window);
    Ok(())
}

/// Konumu pencereye uygular. Masaüstünde kipinde widget odakta değilse en arkaya gider.
fn apply(window: &WebviewWindow, placement: Placement) {
    let _ = window.set_always_on_top(placement == Placement::OnTop);
    #[cfg(windows)]
    if placement == Placement::Desktop {
        zorder::send_back();
    }
}

/// Widget'ı gösterir; `focus` verilirse öne getirip odaklar (tepsi, kısayol). Açılışta odak çalınmaz.
pub fn show(app: &AppHandle, focus: bool) {
    let Some(window) = app.get_webview_window(LABEL) else {
        return;
    };
    place(&window);
    let _ = window.unminimize();
    let _ = window.show();
    if focus {
        let _ = window.set_focus();
    }
    apply(&window, placement());
}

pub fn hide(app: &AppHandle) {
    if let Some(window) = app.get_webview_window(LABEL) {
        let _ = window.hide();
    }
}

pub fn set_placement(app: &AppHandle, placement: Placement) {
    PLACEMENT.store(placement as u8, Ordering::Relaxed);
    save(app, placement);
    if let Some(window) = app.get_webview_window(LABEL) {
        apply(&window, placement);
    }
    if let Some(items) = app.try_state::<PlacementItems>() {
        for (p, item) in &items.0 {
            let _ = item.set_checked(*p == placement);
        }
    }
    let _ = app.emit_to(LABEL, "widget-placement", placement.key());
}

/// Ana pencereyi öne getirir; `path` verilirse o sayfayı açar (widget'taki kartlar ve bildirimler). Widget yerinde kalır.
pub fn open_main(app: &AppHandle, path: Option<&str>) {
    crate::tray::show_main(app);
    if path.is_some() {
        let _ = app.emit_to("main", "navigate", target(path));
    }
}

/// Ctrl+Alt+G (gsc-panel'deki gibi): widget öndeyse önceki uygulamaya dönülür, değilse widget öne gelir.
pub fn hotkey(app: &AppHandle) {
    #[cfg(windows)]
    if zorder::step_back_if_active() {
        return;
    }
    show(app, true);
}

#[tauri::command]
pub fn open_main_window(app: AppHandle, path: Option<String>) {
    open_main(&app, path.as_deref());
}

#[tauri::command]
pub fn widget_hide(app: AppHandle) {
    hide(&app);
}

#[tauri::command]
pub fn widget_placement() -> String {
    placement().key().to_string()
}

#[tauri::command]
pub fn widget_set_placement(app: AppHandle, placement: String) -> Result<(), String> {
    let p = Placement::from_key(&placement).ok_or_else(|| format!("bilinmeyen widget konumu: {placement}"))?;
    set_placement(&app, p);
    Ok(())
}

/// Öne gelen pencerenin türü (pencere sınıfına göre).
#[derive(Debug, PartialEq, Eq)]
enum Foreground {
    /// Masaüstü: masaüstüne tıklama ya da Win+D.
    Desktop,
    /// Görev çubuğu, Başlat, bildirim alanı, menüler…: widget'ın yerini değiştirmez.
    Shell,
    App,
}

fn classify(class: &str) -> Foreground {
    const DESKTOP: [&str; 2] = ["Progman", "WorkerW"];
    const SHELL: [&str; 10] = [
        "Shell_TrayWnd",
        "Shell_SecondaryTrayWnd",
        "NotifyIconOverflowWindow",
        "TopLevelWindowForOverflowXamlIsland",
        "Windows.UI.Core.CoreWindow",
        "XamlExplorerHostIslandWindow",
        "ForegroundStaging",
        "MultitaskingViewFrame",
        "TaskListThumbnailWnd",
        "#32768",
    ];
    if DESKTOP.contains(&class) {
        Foreground::Desktop
    } else if SHELL.contains(&class) {
        Foreground::Shell
    } else {
        Foreground::App
    }
}

/// Öne gelen pencerenin türü; `None`: widget'ın kendisi ya da PCC'nin tepsi menüsü (sıra değişmez).
/// PCC'nin ana penceresi başka bir uygulama gibi sayılır: widget'tan bir sayfa açılınca masaüstündeki widget
/// ana pencerenin önünde kalmaz, arkasına geçer.
fn foreground(own_process: bool, main_window: bool, class: &str) -> Option<Foreground> {
    if main_window {
        Some(Foreground::App)
    } else if own_process {
        None
    } else {
        Some(classify(class))
    }
}

#[derive(Debug, PartialEq, Eq)]
enum ZOrder {
    Front,
    Back,
    Keep,
}

/// Masaüstünde kipinde öne gelen pencereye göre widget'ın z-sırası; diğer kiplerde sıraya karışılmaz.
fn z_order(placement: Placement, foreground: &Foreground) -> ZOrder {
    match (placement, foreground) {
        (Placement::Desktop, Foreground::Desktop) => ZOrder::Front,
        (Placement::Desktop, Foreground::App) => ZOrder::Back,
        _ => ZOrder::Keep,
    }
}

/// Masaüstünde kipi için Win32 z-sırası (gsc-panel `z_dongusu`): öne gelen pencere 250 ms'de bir izlenir.
#[cfg(windows)]
mod zorder {
    use super::{foreground, place, placement, z_order, Foreground, ZOrder, LABEL};
    use std::sync::atomic::{AtomicIsize, Ordering};
    use std::time::Duration;
    use tauri::{AppHandle, Manager, WebviewWindow};
    use windows::Win32::Foundation::{HWND, RECT};
    use windows::Win32::UI::WindowsAndMessaging::{
        GetClassNameW, GetForegroundWindow, GetWindowThreadProcessId, IsIconic, IsWindowVisible, SetForegroundWindow,
        SetWindowPos, ShowWindow, SystemParametersInfoW, HWND_BOTTOM, HWND_NOTOPMOST, HWND_TOPMOST, SPI_GETWORKAREA,
        SWP_ASYNCWINDOWPOS, SWP_NOACTIVATE, SWP_NOMOVE, SWP_NOSIZE, SW_SHOWNOACTIVATE, SYSTEM_PARAMETERS_INFO_UPDATE_FLAGS,
    };

    /// Widget'ın pencere tutamacı; pencere ömrü boyunca değişmez.
    static WIDGET: AtomicIsize = AtomicIsize::new(0);
    /// Ana pencerenin tutamacı: öne gelince masaüstündeki widget arkasına geçer.
    static MAIN: AtomicIsize = AtomicIsize::new(0);
    /// En son öne gelen başka uygulama penceresi (kısayolla oraya dönülür).
    static LAST_APP: AtomicIsize = AtomicIsize::new(0);

    fn handle(raw: isize) -> HWND {
        HWND(raw as *mut _)
    }

    fn widget() -> Option<HWND> {
        let raw = WIDGET.load(Ordering::Relaxed);
        (raw != 0).then(|| handle(raw))
    }

    fn set_z(hwnd: HWND, after: HWND) {
        // Arka plan iş parçacığından: pencerenin iş parçacığını bekletmeden (ASYNCWINDOWPOS).
        unsafe {
            let _ = SetWindowPos(
                hwnd,
                Some(after),
                0,
                0,
                0,
                0,
                SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_ASYNCWINDOWPOS,
            );
        }
    }

    pub fn send_back() {
        if let Some(hwnd) = widget() {
            if unsafe { GetForegroundWindow() } != hwnd {
                set_z(hwnd, HWND_NOTOPMOST);
                set_z(hwnd, HWND_BOTTOM);
            }
        }
    }

    /// Widget görünür ve öndeyse önceki uygulamaya döner (true); değilse hiçbir şey yapmaz (false).
    pub fn step_back_if_active() -> bool {
        let Some(hwnd) = widget() else {
            return false;
        };
        unsafe {
            if GetForegroundWindow() != hwnd || !IsWindowVisible(hwnd).as_bool() {
                return false;
            }
            // Gizlenmiş bir pencereye (ör. kapatılan ana pencere) dönülmez; görünmeyen pencere etkin olmasın.
            let last = handle(LAST_APP.load(Ordering::Relaxed));
            if !last.0.is_null() && IsWindowVisible(last).as_bool() {
                let _ = SetForegroundWindow(last);
            }
        }
        true
    }

    fn class_name(hwnd: HWND) -> String {
        let mut buf = [0u16; 256];
        let n = unsafe { GetClassNameW(hwnd, &mut buf) };
        String::from_utf16_lossy(&buf[..usize::try_from(n).unwrap_or(0)])
    }

    fn work_area() -> (i32, i32, i32, i32) {
        let mut r = RECT::default();
        unsafe {
            let _ = SystemParametersInfoW(
                SPI_GETWORKAREA,
                0,
                Some(std::ptr::from_mut(&mut r).cast()),
                SYSTEM_PARAMETERS_INFO_UPDATE_FLAGS(0),
            );
        }
        (r.left, r.top, r.right, r.bottom)
    }

    pub fn start(app: AppHandle, window: &WebviewWindow) {
        let Ok(hwnd) = window.hwnd() else {
            return;
        };
        let raw = hwnd.0 as isize;
        WIDGET.store(raw, Ordering::Relaxed);
        if let Some(main) = app.get_webview_window("main") {
            if let Ok(main) = main.hwnd() {
                MAIN.store(main.0 as isize, Ordering::Relaxed);
            }
        }
        let _ = std::thread::Builder::new().name("widget-z".into()).spawn(move || watch(&app, raw));
    }

    fn watch(app: &AppHandle, raw: isize) {
        let me = std::process::id();
        let widget = handle(raw);
        let (mut last_fg, mut raised, mut area) = (0isize, false, work_area());
        loop {
            std::thread::sleep(Duration::from_millis(250));
            // Çözünürlük ya da görev çubuğu değişince yeniden hizalanır.
            let now = work_area();
            if now != area {
                area = now;
                if let Some(window) = app.get_webview_window(LABEL) {
                    place(&window);
                }
            }
            let fg = unsafe { GetForegroundWindow() };
            if fg.0.is_null() || fg.0 as isize == last_fg {
                continue;
            }
            last_fg = fg.0 as isize;
            let mut pid = 0u32;
            unsafe { GetWindowThreadProcessId(fg, Some(&mut pid)) };
            let main = last_fg == MAIN.load(Ordering::Relaxed);
            let Some(kind) = foreground(pid == me, main, &class_name(fg)) else {
                continue; // widget'ın kendisi, tepsi menüsü
            };
            if kind == Foreground::App {
                LAST_APP.store(last_fg, Ordering::Relaxed);
            }
            if !unsafe { IsWindowVisible(widget) }.as_bool() {
                raised = false;
                continue;
            }
            match z_order(placement(), &kind) {
                ZOrder::Front => {
                    unsafe {
                        if IsIconic(widget).as_bool() {
                            let _ = ShowWindow(widget, SW_SHOWNOACTIVATE);
                        }
                    }
                    set_z(widget, HWND_TOPMOST);
                    raised = true;
                }
                ZOrder::Back => {
                    if raised {
                        set_z(widget, HWND_NOTOPMOST);
                        raised = false;
                    }
                    set_z(widget, HWND_BOTTOM);
                }
                ZOrder::Keep => raised = false,
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_in_app_paths_are_opened() {
        assert_eq!(target(None), "/");
        assert_eq!(target(Some("/trafik?sekme=dizin&site=3")), "/trafik?sekme=dizin&site=3");
        assert_eq!(target(Some("https://ornek.com")), "/");
        assert_eq!(target(Some("//ornek.com")), "/");
        assert_eq!(target(Some("/a\\b")), "/");
        assert_eq!(target(Some(&format!("/{}", "x".repeat(600)))), "/");
    }

    #[test]
    fn placement_is_stored_by_key_and_unknown_keys_are_rejected() {
        for p in Placement::ALL {
            assert_eq!(Placement::from_key(p.key()), Some(p));
        }
        assert_eq!(Placement::from_key("ustte\n"), Some(Placement::OnTop));
        assert_eq!(Placement::from_key("tepede"), None);
        // Bellekteki sıra numarası `placement()` ile aynı sırada okunur.
        assert_eq!(Placement::ALL.map(|p| p as u8), [0, 1, 2]);
    }

    #[test]
    fn widget_sits_in_the_top_right_corner_of_the_work_area() {
        // 1920×1080, görev çubuğu altta (40 px), %100 ölçek. Özel boy yoksa (ilk açılış) aşağı kadar iner.
        assert_eq!(geometry(0, 0, 1920, 1040, 1.0, None), (1548, 12, 360, 1016));
        // %150 ölçek: genişlik, kenar boşluğu ve yükseklik ölçeklenir.
        assert_eq!(geometry(0, 0, 2560, 1392, 1.5, None), (2002, 18, 540, 1356));
        // Görev çubuğu üstte: çalışma alanı aşağıdan başlar.
        assert_eq!(geometry(0, 48, 1920, 1032, 1.0, None), (1548, 60, 360, 1008));
        // Kısa ekran: boy çalışma alanına sığar.
        assert_eq!(geometry(0, 0, 1366, 600, 1.0, None), (994, 12, 360, 576));
        // Kullanıcının seçtiği özel boy: aşağı kadar inmez, seçilen ölçü kullanılır (ekrana sığdığı sürece).
        assert_eq!(geometry(0, 0, 1920, 1040, 1.0, Some((400.0, 300.0))), (1508, 12, 400, 300));
        // Özel boy ekrandan büyükse çalışma alanına kısalır.
        assert_eq!(geometry(0, 0, 1366, 600, 1.0, Some((2000.0, 900.0))), (12, 12, 1342, 576));
        // Görünmez kenarlıklar düşülür (canlı ölçüm: dış çerçeve 1548,12 iken iç alan 1556,13 idi).
        assert_eq!(outer_origin(1548, 12, (1556, 13), (1548, 12)), (1540, 11));
        assert_eq!(outer_origin(1548, 12, (1548, 12), (1548, 12)), (1548, 12));
    }

    #[test]
    fn desktop_placement_follows_the_foreground_window() {
        assert_eq!(classify("Progman"), Foreground::Desktop);
        assert_eq!(classify("WorkerW"), Foreground::Desktop);
        assert_eq!(classify("Shell_TrayWnd"), Foreground::Shell);
        assert_eq!(classify("#32768"), Foreground::Shell);
        assert_eq!(classify("Chrome_WidgetWin_1"), Foreground::App);

        // Masaüstüne dönülünce öne, başka uygulama öne gelince arkaya; görev çubuğu sırayı değiştirmez.
        assert_eq!(z_order(Placement::Desktop, &Foreground::Desktop), ZOrder::Front);
        assert_eq!(z_order(Placement::Desktop, &Foreground::App), ZOrder::Back);
        assert_eq!(z_order(Placement::Desktop, &Foreground::Shell), ZOrder::Keep);
        // Diğer kiplerde sıraya karışılmaz.
        assert_eq!(z_order(Placement::OnTop, &Foreground::App), ZOrder::Keep);
        assert_eq!(z_order(Placement::Normal, &Foreground::Desktop), ZOrder::Keep);
    }

    #[test]
    fn the_main_window_sends_the_desktop_widget_back_but_the_widget_itself_does_not() {
        // Widget'ın kendisi ve tepsi menüsü sırayı değiştirmez.
        assert_eq!(foreground(true, false, "Tauri Window"), None);
        assert_eq!(foreground(true, false, "#32768"), None);
        // Widget'tan açılan ana pencere başka bir uygulama gibi: masaüstündeki widget arkasına geçer.
        assert_eq!(foreground(true, true, "Tauri Window"), Some(Foreground::App));
        assert_eq!(z_order(Placement::Desktop, &Foreground::App), ZOrder::Back);
        // Başka süreçlerin pencereleri sınıfına göre.
        assert_eq!(foreground(false, false, "Progman"), Some(Foreground::Desktop));
        assert_eq!(foreground(false, false, "Shell_TrayWnd"), Some(Foreground::Shell));
        assert_eq!(foreground(false, false, "Chrome_WidgetWin_1"), Some(Foreground::App));
    }
}
