// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
//! Faz 52/82: uygulama içi güncelleme. İki kaynak vardır:
//! 1. Herkese açık DevKubbe güncelleme sunucusu (`src/update-source.json`; giriş istemez, hiçbir oturum belirteci
//!    gönderilmez, sunucusuz/yerel kipte de çalışır). İndirenlerin hepsi güncellemeyi buradan alır.
//! 2. Bağlı olunan merkezi DevKubbe sunucusu (yalnız uzak kipte, oturum belirteciyle; eski sürümler yalnız bunu bilir).
//! İkisinde de paket imzası uygulamaya gömülü genel anahtarla (tauri.conf.json) doğrulanır; doğrulanamayan kurulmaz.
//! Oturum belirteci yalnız merkezi sunucuya gider, herkese açık sunucuya asla.

use tauri::{AppHandle, Url};
use tauri_plugin_updater::{Error, Update, UpdaterExt};

use crate::connection::{self, Mode};
use crate::sidecar;

/// Arayüzle ortak tek kaynak: `src/update-source.json`. Boş ya da geçersizse herkese açık kaynak kapalıdır.
const SOURCE: &str = include_str!("../../src/update-source.json");

fn public_url() -> Option<String> {
    let value: serde_json::Value = serde_json::from_str(SOURCE).ok()?;
    let raw = value.get("url")?.as_str()?.trim();
    if raw.is_empty() {
        return None;
    }
    connection::validate_url(raw).ok()
}

/// Faz 94 (açık kaynak): resmî sürümler GitHub Releases'te. `github` = "sahip/depo"; son sürümün `latest.json`'u
/// (Tauri biçimi: version, notes, pub_date, platforms.windows-x86_64.{url, signature}) okunur.
fn public_github() -> Option<String> {
    let value: serde_json::Value = serde_json::from_str(SOURCE).ok()?;
    parse_github(value.get("github")?.as_str()?)
}

fn parse_github(raw: &str) -> Option<String> {
    let (owner, repo) = raw.trim().split_once('/')?;
    let ok = |s: &str, extra: &str| {
        !s.is_empty() && s.len() <= 100 && s.chars().all(|c| c.is_ascii_alphanumeric() || c == '-' || extra.contains(c))
    };
    (ok(owner, "") && ok(repo, "._") && !repo.starts_with('.')).then(|| format!("{owner}/{repo}"))
}

/// Herkese açık kaynağın Tauri uç noktası: önce GitHub Releases, yoksa güncelleme sunucusu.
fn public_endpoint() -> Option<Url> {
    if let Some(repo) = public_github() {
        return Url::parse(&format!("https://github.com/{repo}/releases/latest/download/latest.json")).ok();
    }
    public_url().and_then(|base| server_endpoint(&base).ok())
}

fn server_endpoint(base: &str) -> Result<Url, String> {
    let current = env!("CARGO_PKG_VERSION");
    Url::parse(&format!("{base}/api/updates/tauri/windows/x86_64/{current}"))
        .map_err(|e| format!("Güncelleme adresi geçersiz: {e}"))
}

fn message(e: &Error) -> String {
    match e {
        Error::Minisign(_)
        | Error::SignatureUtf8(_)
        | Error::Base64(_)
        | Error::SignedVersionMismatch { .. }
        | Error::MissingSignedVersion => {
            "Paketin imzası doğrulanamadı; güncelleme kurulmadı".into()
        }
        Error::Network(_) | Error::Reqwest(_) => "Güncelleme sunucusuna ulaşılamadı".into(),
        _ => format!("Güncelleme yapılamadı ({e})"),
    }
}

async fn check(app: &AppHandle, endpoint: Url, token: Option<&str>) -> Result<Option<Update>, String> {
    let stop_app = app.clone();
    let mut builder = app.updater_builder().endpoints(vec![endpoint]).map_err(|e| message(&e))?;
    if let Some(token) = token {
        builder = builder.header("Authorization", format!("Bearer {token}")).map_err(|e| message(&e))?;
    }
    builder
        .on_before_exit(move || sidecar::stop(&stop_app))
        .build()
        .map_err(|e| message(&e))?
        .check()
        .await
        .map_err(|e| message(&e))
}

async fn find(app: &AppHandle) -> Result<Option<Update>, String> {
    let mut first_error: Option<String> = None;
    let mut asked = false;

    if let Some(endpoint) = public_endpoint() {
        asked = true;
        match check(app, endpoint, None).await {
            Ok(Some(update)) => return Ok(Some(update)),
            Ok(None) => {}
            Err(e) => first_error = Some(e),
        }
    }

    let conn = connection::load(app);
    if let (Mode::Remote, Some(url)) = (conn.mode, conn.server_url) {
        if let Ok(Some(token)) = connection::session_get(url.clone()) {
            asked = true;
            match check(app, server_endpoint(&url)?, Some(&token)).await {
                Ok(Some(update)) => return Ok(Some(update)),
                Ok(None) => first_error = None,
                Err(e) => {
                    first_error.get_or_insert(e);
                }
            }
        }
    }

    if !asked {
        return Err("Güncelleme kaynağı ayarlı değil: DevKubbe güncelleme sunucusu tanımlanmamış ve merkezi sunucuya bağlı değilsiniz".into());
    }
    // Biri "güncelleme yok" dediyse hata sayılmaz; yalnız hepsi hata verdiyse hata döner.
    match first_error {
        Some(e) => Err(e),
        None => Ok(None),
    }
}

/// Arayüz "yeni sürüm var" bilgisini kendisi sorar (herkese açık sunucudan ve bağlıysa merkezi sunucudan); kurarken
/// kabuk yeniden sorar. İndirir, doğrular ve kurar. Başarılı olursa Windows'ta bu süreç kurucuyu başlatıp kapanır.
#[tauri::command]
pub async fn update_install(app: AppHandle) -> Result<(), String> {
    let update = find(&app).await?.ok_or("Kurulacak yeni sürüm yok")?;
    update.download_and_install(|_, _| {}, || {}).await.map_err(|e| message(&e))
}

/// Herkese açık kaynaktaki son sürüm (arayüzün "yeni sürüm var" şeridi için). GitHub'ın yönlendirmesi CORS başlığı
/// taşımadığından arayüz `latest.json`'u kendisi okuyamaz; kabuk okur. Belirteç gönderilmez.
#[derive(serde::Serialize)]
pub struct PublicUpdate {
    version: String,
    notes: Option<String>,
    pub_date: Option<String>,
    signature: String,
}

#[tauri::command]
pub async fn update_public_check(app: AppHandle) -> Result<Option<PublicUpdate>, String> {
    let Some(endpoint) = public_endpoint() else { return Ok(None) };
    Ok(check(&app, endpoint, None).await?.map(|u| PublicUpdate {
        version: u.version.clone(),
        notes: u.body.clone(),
        pub_date: u.date.map(|d| d.to_string()),
        signature: u.signature.clone(),
    }))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn source_file_is_valid_json_with_url_field() {
        let v: serde_json::Value = serde_json::from_str(SOURCE).expect("update-source.json geçerli JSON olmalı");
        assert!(v.get("url").is_some_and(|u| u.is_string()));
    }

    #[test]
    fn github_source_accepts_only_owner_slash_repo() {
        assert_eq!(parse_github(" sahip/devkubbe ").as_deref(), Some("sahip/devkubbe"));
        assert_eq!(parse_github("org-1/repo.name_2").as_deref(), Some("org-1/repo.name_2"));
        for bad in ["", "sahip", "sahip/", "/repo", "a/b/c", "sahip/../x", "sahip/.git", "a b/c", "x/y?z", "https://github.com/a/b"] {
            assert!(parse_github(bad).is_none(), "{bad}");
        }
    }

    #[test]
    fn public_url_requires_https_root() {
        // Dosyadaki değer boş ya da geçerli bir kök adres olmalı; asla yol/oturum bilgisi taşımamalı.
        if let Some(u) = public_url() {
            assert!(u.starts_with("https://") || u.starts_with("http://localhost") || u.starts_with("http://127.0.0.1"));
        }
    }
}
