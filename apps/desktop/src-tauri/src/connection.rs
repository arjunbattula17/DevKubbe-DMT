// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
//! Bağlantı profili: arayüz yerel çekirdeğe mi, merkezi PCC sunucusuna mı bağlanır.
//! - Profil uygulama yapılandırma klasöründe (baglanti.json) durur; gizli değer içermez.
//! - Uzak sunucu oturum belirteci Windows Kimlik Bilgisi Yöneticisi'nde saklanır (diske düz yazılmaz).
//! - Yerel çekirdek her durumda çalışır (yerel ajan ve yerel işler için); profil yalnızca arayüzün hedefini seçer.

use std::path::PathBuf;

use serde::{Deserialize, Serialize};
use tauri::{AppHandle, Manager};

// Ad değişikliğinden (DevKubbe, 0.7.2) önce kaydedilmiş oturumlar okunabilsin diye eski adla kalır.
const KEYRING_SERVICE: &str = "Project Control Center";

#[derive(Debug, Clone, Copy, Serialize, Deserialize, PartialEq, Eq, Default)]
#[serde(rename_all = "snake_case")]
pub enum Mode {
    #[default]
    Local,
    Remote,
}

#[derive(Debug, Clone, Serialize, Deserialize, Default, PartialEq, Eq)]
pub struct Connection {
    pub mode: Mode,
    pub server_url: Option<String>,
}

/// Yalnızca kök adres: https://alan.adi[:port]; yerel deneme için http://localhost|127.0.0.1[:port].
pub fn validate_url(raw: &str) -> Result<String, String> {
    const HINT: &str = "Sunucu adresi https:// ile başlamalı (yerel deneme için http://localhost olabilir)";
    let url = raw.trim().trim_end_matches('/');
    let (scheme, rest) = url.split_once("://").ok_or(HINT)?;
    let scheme = scheme.to_ascii_lowercase();
    if rest.is_empty() || rest.contains(['/', '?', '#', '@', '\\']) || rest.chars().any(char::is_whitespace) {
        return Err("Sunucu adresi yalnızca alan adı olmalı (ör. https://pcc.ornek.com)".into());
    }
    let (host, port) = match rest.rsplit_once(':') {
        Some((h, p)) => (h, Some(p)),
        None => (rest, None),
    };
    if let Some(p) = port {
        if p.is_empty() || !p.chars().all(|c| c.is_ascii_digit()) || p.parse::<u16>().map_or(true, |n| n == 0) {
            return Err("Sunucu adresindeki port geçersiz".into());
        }
    }
    if host.is_empty() || !host.chars().all(|c| c.is_ascii_alphanumeric() || c == '-' || c == '.') {
        return Err("Sunucu adresindeki alan adı geçersiz".into());
    }
    let host = host.to_ascii_lowercase();
    let local = host == "localhost" || host == "127.0.0.1";
    match scheme.as_str() {
        "https" => {}
        "http" if local => {}
        _ => return Err(HINT.into()),
    }
    Ok(match port {
        Some(p) => format!("{scheme}://{host}:{p}"),
        None => format!("{scheme}://{host}"),
    })
}

fn config_file(app: &AppHandle) -> Result<PathBuf, String> {
    let dir = app.path().app_config_dir().map_err(|e| format!("Yapılandırma klasörü bulunamadı: {e}"))?;
    Ok(dir.join("baglanti.json"))
}

/// Kayıtlı profil; okunamazsa ya da geçersizse yerel çekirdek.
pub fn load(app: &AppHandle) -> Connection {
    let parsed = config_file(app)
        .ok()
        .and_then(|p| std::fs::read_to_string(p).ok())
        .and_then(|s| serde_json::from_str::<Connection>(&s).ok())
        .unwrap_or_default();
    let url = parsed.server_url.as_deref().and_then(|u| validate_url(u).ok());
    match (parsed.mode, url) {
        (Mode::Remote, Some(u)) => Connection { mode: Mode::Remote, server_url: Some(u) },
        (_, url) => Connection { mode: Mode::Local, server_url: url },
    }
}

fn entry(server_url: &str) -> Result<keyring::Entry, String> {
    keyring::Entry::new(KEYRING_SERVICE, &format!("oturum:{server_url}"))
        .map_err(|e| format!("Windows Kimlik Bilgisi Yöneticisi açılamadı: {e}"))
}

fn valid_token(token: &str) -> bool {
    token.len() <= 200
        && token
            .strip_prefix("pcs_")
            .is_some_and(|rest| !rest.is_empty() && rest.chars().all(|c| c.is_ascii_alphanumeric() || c == '-' || c == '_'))
}

#[tauri::command]
pub fn connection_get(app: AppHandle) -> Connection {
    load(&app)
}

#[tauri::command]
pub fn connection_set(app: AppHandle, mode: Mode, server_url: Option<String>) -> Result<Connection, String> {
    let url = match (mode, server_url.as_deref().map(str::trim).filter(|u| !u.is_empty())) {
        (Mode::Remote, Some(u)) => Some(validate_url(u)?),
        (Mode::Remote, None) => return Err("Sunucu adresi gerekli".into()),
        // Yerel kipe dönerken son sunucu adresi kolaylık için hatırlanır (geçersizse atılır).
        (Mode::Local, u) => u.and_then(|u| validate_url(u).ok()),
    };
    let conn = Connection { mode, server_url: url };
    let path = config_file(&app)?;
    if let Some(dir) = path.parent() {
        std::fs::create_dir_all(dir).map_err(|e| format!("Yapılandırma klasörü oluşturulamadı: {e}"))?;
    }
    let body = serde_json::to_vec_pretty(&conn).map_err(|e| e.to_string())?;
    std::fs::write(&path, body).map_err(|e| format!("Bağlantı ayarı kaydedilemedi: {e}"))?;
    Ok(conn)
}

#[tauri::command]
pub fn session_get(server_url: String) -> Result<Option<String>, String> {
    let url = validate_url(&server_url)?;
    match entry(&url)?.get_password() {
        Ok(token) if valid_token(&token) => Ok(Some(token)),
        Ok(_) => Ok(None),
        Err(keyring::Error::NoEntry) => Ok(None),
        Err(e) => Err(format!("Kayıtlı oturum okunamadı: {e}")),
    }
}

#[tauri::command]
pub fn session_set(server_url: String, token: String) -> Result<(), String> {
    let url = validate_url(&server_url)?;
    if !valid_token(&token) {
        return Err("Geçersiz oturum belirteci".into());
    }
    entry(&url)?.set_password(&token).map_err(|e| format!("Oturum kaydedilemedi: {e}"))
}

#[tauri::command]
pub fn session_clear(server_url: String) -> Result<(), String> {
    let url = validate_url(&server_url)?;
    match entry(&url)?.delete_credential() {
        Ok(()) | Err(keyring::Error::NoEntry) => Ok(()),
        Err(e) => Err(format!("Kayıtlı oturum silinemedi: {e}")),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn accepts_root_https_and_local_http() {
        assert_eq!(validate_url("https://PCC.Ornek.com/").unwrap(), "https://pcc.ornek.com");
        assert_eq!(validate_url(" https://pcc.ornek.com:8443 ").unwrap(), "https://pcc.ornek.com:8443");
        assert_eq!(validate_url("http://localhost:8080").unwrap(), "http://localhost:8080");
        assert_eq!(validate_url("http://127.0.0.1:8080").unwrap(), "http://127.0.0.1:8080");
    }

    #[test]
    fn rejects_unsafe_or_ambiguous_urls() {
        for bad in [
            "http://pcc.ornek.com",
            "pcc.ornek.com",
            "ftp://pcc.ornek.com",
            "https://pcc.ornek.com/yol",
            "https://kullanici@pcc.ornek.com",
            "https://pcc.ornek.com:0",
            "https://pcc.ornek.com:99999",
            "https://pcc ornek.com",
            "https://",
            "javascript:alert(1)",
        ] {
            assert!(validate_url(bad).is_err(), "{bad} kabul edilmemeli");
        }
    }

    /// Gerçek Windows Kimlik Bilgisi Yöneticisi gidiş-dönüşü (deneme kaydı test sonunda silinir).
    #[test]
    fn session_roundtrip_in_credential_manager() {
        let url = "https://pcc-birim-testi.invalid".to_string();
        let token = "pcs_birimTesti-0123456789_abc".to_string();
        session_clear(url.clone()).unwrap();
        assert_eq!(session_get(url.clone()).unwrap(), None);
        session_set(url.clone(), token.clone()).unwrap();
        assert_eq!(session_get(url.clone()).unwrap(), Some(token));
        assert!(session_set(url.clone(), "agt_yanlis".into()).is_err());
        session_clear(url.clone()).unwrap();
        assert_eq!(session_get(url).unwrap(), None);
    }

    #[test]
    fn token_shape() {
        assert!(valid_token("pcs_AbC-123_xyz"));
        assert!(!valid_token("agt_AbC"));
        assert!(!valid_token("pcs_"));
        assert!(!valid_token("pcs_a b"));
        assert!(!valid_token(&format!("pcs_{}", "a".repeat(300))));
    }
}
