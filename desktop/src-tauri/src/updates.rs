use super::*;

fn channel(root: &Path) -> &'static str {
    if root.join("config/store-family.txt").is_file() {
        return "store";
    }
    if cfg!(feature = "standalone-updater")
        && root.join("uninstall.exe").is_file()
        && root.join("backend/.venv/Scripts/python.exe").is_file()
        && !root.join("desktop/prepare.py").exists()
    {
        return "github";
    }
    "local"
}

#[tauri::command]
pub fn update_channel(state: State<'_, Desktop>) -> Value {
    json!({"channel": channel(&state.root), "version": env!("CARGO_PKG_VERSION")})
}

// Store builds have no updater plugin, endpoint or signing key.
#[cfg(not(feature = "standalone-updater"))]
pub mod standalone {
    #[tauri::command]
    pub fn check_update() -> Result<(), &'static str> {
        Err("disabled")
    }

    #[tauri::command]
    pub fn install_update() -> Result<(), &'static str> {
        Err("disabled")
    }
}

#[cfg(feature = "standalone-updater")]
pub mod standalone {
    use super::*;
    use tauri_plugin_updater::{Update, UpdaterExt};

    #[derive(Default)]
    pub struct Pending(Mutex<Option<Update>>);

    fn allowed(version: &str, url: &str) -> bool {
        version.split('.').count() == 3
            && version.split('.').all(|v| v.parse::<u16>().is_ok())
            && url == format!("https://github.com/otama996/AHP/releases/download/v{version}/AHP_{version}_x64-setup.exe")
    }

    #[tauri::command]
    pub async fn check_update(
        app: tauri::AppHandle,
        state: State<'_, Desktop>,
        pending: State<'_, Pending>,
    ) -> Result<Value, &'static str> {
        if channel(&state.root) != "github" {
            return Err("disabled");
        }
        let mut slot = pending.0.try_lock().map_err(|_| "busy")?;
        *slot = None;
        let updater = app
            .updater_builder()
            .timeout(Duration::from_secs(15))
            .restart_after_install(true)
            .build()
            .map_err(|_| "configuration")?;
        let Some(mut next) = updater.check().await.map_err(|_| "check")? else {
            return Ok(Value::Null);
        };
        if !allowed(&next.version, next.download_url.as_str()) || next.signature.is_empty() {
            return Err("manifest");
        }
        next.timeout = Some(Duration::from_secs(300));
        let notes: String = next
            .body
            .as_deref()
            .unwrap_or_default()
            .chars()
            .take(3200)
            .collect();
        let result = json!({"version": next.version, "notes": notes});
        *slot = Some(next);
        Ok(result)
    }

    // Never accept a URL, signature, file or installer arguments from the WebView.
    #[tauri::command]
    pub async fn install_update(
        version: String,
        state: State<'_, Desktop>,
        pending: State<'_, Pending>,
    ) -> Result<(), &'static str> {
        if channel(&state.root) != "github" {
            return Err("disabled");
        }
        let slot = pending.0.try_lock().map_err(|_| "busy")?;
        let next = slot
            .as_ref()
            .filter(|u| u.version == version)
            .ok_or("stale")?;
        // The plugin verifies both bytes and signed version before host shutdown.
        let bytes = next
            .download(|_, _| {}, || {})
            .await
            .map_err(|_| "download")?;
        let mut session = timeout(Duration::from_secs(15), state.host.lock())
            .await
            .map_err(|_| "busy")?;
        if let Some(mut host) = session.take() {
            drop(host.child.stdin.take());
            timeout(Duration::from_secs(20), host.child.wait())
                .await
                .map_err(|_| "busy")?
                .map_err(|_| "host")?;
        }
        // Keep the host lock until NSIS takes over. The plugin re-verifies on install.
        next.install(bytes).map_err(|_| "install")
    }

    #[cfg(test)]
    mod tests {
        use super::*;
        use tauri::test::{mock_builder, mock_context, noop_assets};

        #[test]
        fn fixed_stable_source() {
            let url =
                "https://github.com/otama996/AHP/releases/download/v1.2.3/AHP_1.2.3_x64-setup.exe";
            assert!(allowed("1.2.3", url));
            assert!(!allowed("1.2.4", url));
            assert!(!allowed("1.2.3", &url.replace("otama996", "someone")));
            assert!(!allowed("1.2.3", &format!("{url}?q")));
            assert!(!allowed("1.2.3-rc", &url.replace("1.2.3", "1.2.3-rc")));
        }

        #[test]
        fn verify_release_without_installing() {
            let mut ctx = mock_context(noop_assets());
            let cfg: Value = serde_json::from_str(include_str!("../updater.json")).unwrap();
            ctx.config_mut().plugins = serde_json::from_value(cfg["plugins"].clone()).unwrap();
            let app = mock_builder()
                .plugin(tauri_plugin_updater::Builder::new().build())
                .build(ctx)
                .unwrap();
            let updater = app
                .updater_builder()
                .version_comparator(|_, _| true)
                .build()
                .unwrap();
            let Some(folder) = std::env::var_os("AHP_TEST_SIGNED_RELEASE") else {
                let invalid = json!({"version":"1.0.0","platforms":{"windows-x86_64":{
                    "signature":"broken","url":"https://example.org/test.exe"}}});
                let next = updater.restore_update(invalid).unwrap().unwrap();
                assert!(next.verify(b"invalid").is_err());
                return;
            };
            let folder = PathBuf::from(folder);
            let mut manifest: Value =
                serde_json::from_slice(&std::fs::read(folder.join("latest.json")).unwrap())
                    .unwrap();
            let next = updater.restore_update(manifest.clone()).unwrap().unwrap();
            assert!(allowed(&next.version, next.download_url.as_str()));
            let mut bytes =
                std::fs::read(folder.join(format!("AHP_{}_x64-setup.exe", next.version))).unwrap();
            next.verify(&bytes).unwrap();
            bytes[0] ^= 1;
            assert!(next.verify(&bytes).is_err());
            bytes[0] ^= 1;
            manifest["version"] = json!("9999.0.0");
            assert!(updater
                .restore_update(manifest)
                .unwrap()
                .unwrap()
                .verify(&bytes)
                .is_err());
        }
    }
}
