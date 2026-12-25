fn main() {
    // tauri.conf.json paketli çekirdeği (binaries/pcc-core, scripts/build-core.ps1) kaynak olarak ister. Yeni klonda
    // yoktur; geliştirme derlemesi onu kullanmadığı için boş bir yer tutucu yeter. Sürüm derlemesinde eksikse hata kalır.
    let core = std::path::Path::new("binaries/pcc-core");
    if std::env::var("PROFILE").as_deref() == Ok("debug") && !core.exists() {
        let _ = std::fs::create_dir_all(core);
        let _ = std::fs::write(core.join(".placeholder"), "");
    }
    tauri_build::build()
}
