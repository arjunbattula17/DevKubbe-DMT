// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
//! Python çekirdeğinin (pcc-core) yaşam döngüsü.
//! Önceki bir projedeki denemeden uyarlandı; burada geçerli güvenlik kuralları:
//! - Her açılışta 32 baytlık rastgele token; çekirdeğe ORTAM DEĞİŞKENİYLE verilir (komut satırında görünmez),
//!   arayüze yalnızca IPC ile verilir (URL'de / depolamada tutulmaz).
//! - Zaten çalışan sürece bağlanılmaz (portu ele geçiren başka bir süreç trafiği alamaz): port, kabuğun başlattığı
//!   çekirdeğin stdout el sıkışmasından okunur.
//! - Kapanış: stdin'e "shutdown" → 6 sn bekle → gerekirse öldür. Çıkış kodu 75 = yeniden başlatma isteği.

use std::fs::OpenOptions;
use std::io::{BufRead, BufReader, Write};
use std::path::PathBuf;
use std::process::{Child, ChildStdin, Command, Stdio};
use std::sync::Mutex;
use std::time::{Duration, Instant};

use serde::Serialize;
use tauri::{AppHandle, Emitter, Manager, State};

const EXIT_RESTART: i32 = 75;
const EXIT_LOCKED: i32 = 3;

#[derive(Debug, Clone, Serialize)]
pub struct CoreStatus {
    pub state: &'static str, // starting | ready | error | stopped
    pub port: Option<u16>,
    pub token: Option<String>,
    pub version: Option<String>,
    pub message: Option<String>,
}

impl CoreStatus {
    fn starting() -> Self {
        Self { state: "starting", port: None, token: None, version: None, message: None }
    }
    fn error(message: String) -> Self {
        Self { state: "error", port: None, token: None, version: None, message: Some(message) }
    }
}

pub struct CoreState {
    child: Mutex<Option<Child>>,
    stdin: Mutex<Option<ChildStdin>>,
    status: Mutex<CoreStatus>,
    generation: Mutex<u64>,
}

impl CoreState {
    pub fn new() -> Self {
        Self {
            child: Mutex::new(None),
            stdin: Mutex::new(None),
            status: Mutex::new(CoreStatus::starting()),
            generation: Mutex::new(0),
        }
    }
}

fn new_token() -> String {
    let mut buf = [0u8; 32];
    getrandom::fill(&mut buf).expect("rastgele token üretilemedi");
    buf.iter().map(|b| format!("{b:02x}")).collect()
}

fn data_root() -> PathBuf {
    let base = std::env::var("PCC_DATA_DIR").map(PathBuf::from).unwrap_or_else(|_| {
        let local = std::env::var("LOCALAPPDATA").unwrap_or_else(|_| ".".into());
        // Program adı DevKubbe oldu (0.7.2); veri klasörü bilerek eski adla kalır.
        PathBuf::from(local).join("ProjectControlCenter")
    });
    base
}

fn set_status(app: &AppHandle, status: CoreStatus) {
    *app.state::<CoreState>().status.lock().unwrap() = status.clone();
    let _ = app.emit("core-status", status);
}

/// Paketlenmiş çekirdek: <kurulum>/core/pcc-core.exe (PyInstaller onedir, bundle.resources).
fn packaged_core(app: &AppHandle) -> Option<PathBuf> {
    let exe = app.path().resource_dir().ok()?.join("core").join("pcc-core.exe");
    exe.is_file().then_some(exe)
}

/// Geliştirme: repo kökünü bul (core/pyproject.toml) ve venv Python'unu kullan.
/// Yalnız geliştirme derlemesinde (tauri dev / cargo run): kurulu sürüm repo klasöründen başlatılsa bile (ör.
/// smoke-installer.ps1 repo kökünden çalışınca) her zaman paketli çekirdeği kullanır.
fn dev_core() -> Option<(PathBuf, PathBuf)> {
    if !cfg!(debug_assertions) {
        return None;
    }
    let mut dir = std::env::current_dir().ok()?;
    loop {
        let py = dir.join("core").join(".venv").join("Scripts").join("python.exe");
        if dir.join("core").join("pyproject.toml").is_file() && py.is_file() {
            return Some((py, dir.join("core")));
        }
        if !dir.pop() {
            return None;
        }
    }
}

pub fn start(app: AppHandle) {
    let generation = {
        let state = app.state::<CoreState>();
        let mut g = state.generation.lock().unwrap();
        *g += 1;
        *g
    };
    set_status(&app, CoreStatus::starting());
    let token = new_token();

    // Geliştirme kontrolü önce denenir: repo içinde (core/.venv mevcutsa) tauri dev / cargo run her zaman
    // --dev ile çalışır. target/debug/core altında da bir pcc-core.exe bulunabilir (bundle.resources,
    // scripts/build-core.ps1 sonrası cargo tarafından kopyalanır) — paketli sanıp --dev'i atlamak,
    // Vite origin'inin (DEV_ORIGINS) sunucuda reddedilmesine yol açardı. Sürüm derlemesinde dev_core() hep None
    // döner ve paketli çekirdek (packaged_core) kullanılır.
    let (program, args, cwd): (PathBuf, Vec<String>, Option<PathBuf>) = if let Some((py, core_dir)) = dev_core() {
        (py, vec!["-m".into(), "pcc".into(), "--dev".into()], Some(core_dir))
    } else if let Some(exe) = packaged_core(&app) {
        (exe.clone(), vec![], exe.parent().map(|p| p.to_path_buf()))
    } else {
        set_status(&app, CoreStatus::error("Çekirdek bulunamadı (kurulum eksik ya da geliştirme ortamı hazır değil)".into()));
        return;
    };

    let logs = data_root().join("logs");
    let _ = std::fs::create_dir_all(&logs);
    let stderr = OpenOptions::new().create(true).append(true).open(logs.join("core-stderr.log"));

    let mut cmd = Command::new(&program);
    cmd.args(&args)
        .env("PCC_TOKEN", &token)
        .env("PCC_WATCHDOG", "1")
        .env("PCC_PARENT_PID", std::process::id().to_string())
        .env("PCC_STDIN_CONTROL", "1")
        .env("PYTHONUTF8", "1")
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(stderr.map(Stdio::from).unwrap_or_else(|_| Stdio::null()));
    if let Some(dir) = cwd {
        cmd.current_dir(dir);
    }
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        cmd.creation_flags(0x0800_0000); // CREATE_NO_WINDOW
    }

    let mut child = match cmd.spawn() {
        Ok(c) => c,
        Err(e) => {
            set_status(&app, CoreStatus::error(format!("Çekirdek başlatılamadı ({}): {e}", program.display())));
            return;
        }
    };
    let stdout = child.stdout.take();
    *app.state::<CoreState>().stdin.lock().unwrap() = child.stdin.take();
    *app.state::<CoreState>().child.lock().unwrap() = Some(child);

    // Zaman aşımı: çekirdek 60 sn içinde el sıkışmazsa hata ekranı gösterilir.
    let app_timer = app.clone();
    std::thread::spawn(move || {
        std::thread::sleep(Duration::from_secs(60));
        let same = *app_timer.state::<CoreState>().generation.lock().unwrap() == generation;
        let starting = app_timer.state::<CoreState>().status.lock().unwrap().state == "starting";
        if same && starting {
            set_status(&app_timer, CoreStatus::error("Çekirdek 60 sn içinde hazır olmadı".into()));
        }
    });

    let app2 = app.clone();
    std::thread::spawn(move || {
        if let Some(out) = stdout {
            let reader = BufReader::new(out);
            for line in reader.lines().map_while(Result::ok) {
                if let Ok(v) = serde_json::from_str::<serde_json::Value>(&line) {
                    if v.get("event").and_then(|e| e.as_str()) == Some("ready") {
                        let port = v.get("port").and_then(|p| p.as_u64()).map(|p| p as u16);
                        let version = v.get("version").and_then(|p| p.as_str()).map(String::from);
                        set_status(&app2, CoreStatus { state: "ready", port, token: Some(token.clone()), version, message: None });
                    }
                }
            }
        }
        // stdout kapandı → süreç bitti (ya da bitiyor)
        let code = {
            let state = app2.state::<CoreState>();
            let mut guard = state.child.lock().unwrap();
            guard.as_mut().and_then(|c| c.wait().ok()).and_then(|s| s.code())
        };
        let current = *app2.state::<CoreState>().generation.lock().unwrap();
        if current != generation {
            return; // bu sürecin yerine yenisi başlatıldı
        }
        if code == Some(EXIT_RESTART) {
            start(app2.clone());
        } else if code == Some(EXIT_LOCKED) {
            set_status(&app2, CoreStatus::error("Bu veri klasörünü başka bir DevKubbe çekirdeği kullanıyor (başka bir DevKubbe penceresi ya da geliştirme sürümü açık olabilir)".into()));
        } else if app2.state::<CoreState>().status.lock().unwrap().state != "stopped" {
            set_status(&app2, CoreStatus::error(format!("Çekirdek beklenmedik şekilde kapandı (kod {:?})", code)));
        }
    });
}

/// Düzgün kapanış: stdin'e "shutdown", 6 sn bekle, sonra öldür. Yetim süreç bırakmaz.
pub fn stop(app: &AppHandle) {
    let state = app.state::<CoreState>();
    {
        let mut st = state.status.lock().unwrap();
        st.state = "stopped";
    }
    if let Some(mut stdin) = state.stdin.lock().unwrap().take() {
        let _ = stdin.write_all(b"shutdown\n");
        let _ = stdin.flush();
    }
    let mut guard = state.child.lock().unwrap();
    if let Some(child) = guard.as_mut() {
        let deadline = Instant::now() + Duration::from_secs(6);
        loop {
            match child.try_wait() {
                Ok(Some(_)) => break,
                Ok(None) if Instant::now() < deadline => std::thread::sleep(Duration::from_millis(100)),
                _ => {
                    let _ = child.kill();
                    let _ = child.wait();
                    break;
                }
            }
        }
    }
    *guard = None;
}

#[tauri::command]
pub fn core_status(state: State<CoreState>) -> CoreStatus {
    state.status.lock().unwrap().clone()
}

#[tauri::command]
pub async fn restart_core(app: AppHandle) -> Result<(), String> {
    let app2 = app.clone();
    tauri::async_runtime::spawn_blocking(move || {
        stop(&app2);
        start(app2.clone());
    })
    .await
    .map_err(|e| e.to_string())
}
