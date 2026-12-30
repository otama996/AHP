#![windows_subsystem = "windows"]

use serde_json::{json, Value};
use std::{
    io,
    os::windows::process::CommandExt,
    path::{Path, PathBuf},
    process::Stdio,
    time::Duration,
};
use tauri::{Manager, RunEvent, State};
use tokio::{
    io::{AsyncBufReadExt, AsyncWriteExt, BufReader},
    process::{Child, ChildStdout, Command},
    sync::Mutex,
    time::timeout,
};

mod updates;

struct Host {
    child: Child,
    output: BufReader<ChildStdout>,
}

struct Desktop {
    root: PathBuf,
    host: Mutex<Option<Host>>,
    selected: Mutex<Vec<String>>,
}

const PYTHON_ARGS: [&str; 6] = ["-E", "-s", "-B", "-u", "-X", "utf8"];

fn runtime(root: &Path) -> PathBuf {
    let local = root.join("desktop/dist/runtime/Scripts/python.exe");
    if local.is_file() && root.join("desktop/prepare.py").is_file() {
        local
    } else {
        root.join("backend/.venv/Scripts/python.exe")
    }
}

// Only the registered application can reliably launch the private runtime in
// WindowsApps. Keep the stdio protocol independent of the GUI single instance.
fn run_cli(root: &Path, mut args: std::env::ArgsOs) -> i32 {
    let script = match args.next().as_deref().and_then(|s| s.to_str()) {
        Some("sample-review") => "sample_review.py",
        Some("model-review") => "model_review.py",
        Some("report") => "codex_report.py",
        Some("github") => "github_agent.py",
        Some("context-mcp") => "context_mcp.py",
        _ => {
            eprintln!("Unknown AHP command");
            return 2;
        }
    };
    match std::process::Command::new(runtime(root))
        .args(PYTHON_ARGS)
        .arg(root.join("backend").join(script))
        .args(args)
        .current_dir(root)
        .env_remove("AHP_DATABASE_URL")
        .creation_flags(0x08000000)
        .status()
    {
        Ok(status) => status.code().unwrap_or(1),
        Err(err) => {
            eprintln!("AHP runtime error: {err}");
            1
        }
    }
}

impl Host {
    fn start(root: &Path) -> io::Result<Self> {
        let backend = root.join("backend");
        let mut child = Command::new(runtime(root))
            .args(PYTHON_ARGS)
            .arg(backend.join("desktop_host.py"))
            .current_dir(backend)
            .env_remove("AHP_DATABASE_URL")
            .creation_flags(0x08000000) // CREATE_NO_WINDOW
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::null())
            .kill_on_drop(true)
            .spawn()?;
        let output = BufReader::new(child.stdout.take().unwrap());
        Ok(Self { child, output })
    }

    async fn request(&mut self, line: &[u8]) -> io::Result<Value> {
        self.child.stdin.as_mut().unwrap().write_all(line).await?;
        let mut response = String::new();
        self.output.read_line(&mut response).await?;
        Ok(serde_json::from_str(&response)?)
    }
}

#[tauri::command]
fn project_folder(state: State<'_, Desktop>) -> String {
    state.root.to_string_lossy().into_owned()
}

// Only the last selection from the native picker may be passed to the review host.
#[tauri::command]
async fn choose_exports(state: State<'_, Desktop>) -> Result<Vec<String>, &'static str> {
    let files = rfd::AsyncFileDialog::new()
        .add_filter("ChatGPT JSON", &["json"])
        .pick_files()
        .await
        .unwrap_or_default();
    let paths = files
        .iter()
        .map(|file| {
            let path = file.path();
            if !path
                .extension()
                .is_some_and(|ext| ext.eq_ignore_ascii_case("json"))
            {
                return Err("extension");
            }
            path.to_str().map(String::from).ok_or("path")
        })
        .collect::<Result<Vec<_>, _>>()?;
    if !paths.is_empty() {
        *state.selected.lock().await = paths.clone();
    }
    Ok(paths)
}

#[tauri::command]
async fn dashboard(
    action: String,
    body: Option<String>,
    state: State<'_, Desktop>,
) -> Result<Value, &'static str> {
    if action.len() > 32 || body.as_ref().is_some_and(|s| s.len() > 4096) {
        return Err("invalid");
    }
    if action == "desktop-review" {
        let request: Value =
            serde_json::from_str(body.as_deref().ok_or("invalid")?).map_err(|_| "invalid")?;
        if let Some(paths) = request.get("files") {
            if paths != &json!([]) && paths != &json!(*state.selected.lock().await) {
                return Err("select files first");
            }
        }
    }
    let line = format!("{}\n", json!({"action":action, "body":body}));
    let mut session = state.host.lock().await;
    if session.is_none() {
        *session = Some(Host::start(&state.root).map_err(|_| "runtime")?);
    }
    let host = session.as_mut().unwrap();
    match timeout(Duration::from_secs(180), host.request(line.as_bytes())).await {
        Ok(Ok(reply)) => Ok(reply),
        _ => {
            // Never replay an operation with an unknown outcome.
            *session = None;
            Err("disconnected")
        }
    }
}

#[tauri::command]
async fn export_report(monthly: bool, start: String, text: String) -> Result<bool, &'static str> {
    if start.len() != 10 || !start.bytes().all(|b| b.is_ascii_digit() || b == b'-') {
        return Err("invalid");
    }
    let unit = if monthly { "monthly" } else { "weekly" };
    let file = rfd::AsyncFileDialog::new()
        .add_filter("Markdown", &["md"])
        .set_file_name(format!("AHP-{unit}-{start}.md"))
        .save_file()
        .await;
    let Some(file) = file else { return Ok(false) };
    if !file
        .path()
        .extension()
        .is_some_and(|s| s.eq_ignore_ascii_case("md"))
    {
        return Err("extension");
    }
    file.write(text.as_bytes()).await.map_err(|_| "write")?;
    Ok(true)
}

// Identity artifacts are separate exports, never install project instructions or
// replace existing files. The user chooses the destination for every save.
#[tauri::command]
async fn export_identity(name: String, text: String) -> Result<bool, &'static str> {
    use std::io::Write;
    let extension = match name.as_str() {
        "AHP-identity.json" => "json",
        "AHP-identity.md" | "AGENTS.md" | "CLAUDE.md" | "GEMINI.md" => "md",
        _ => return Err("invalid"),
    };
    if text.is_empty() || text.len() > 131072 {
        return Err("size");
    }
    let file = rfd::AsyncFileDialog::new()
        .add_filter("AHP", &[extension])
        .set_file_name(&name)
        .save_file()
        .await;
    let Some(file) = file else { return Ok(false) };
    if !file
        .path()
        .extension()
        .is_some_and(|s| s.eq_ignore_ascii_case(extension))
    {
        return Err("extension");
    }
    let mut fresh = std::fs::OpenOptions::new()
        .create_new(true)
        .write(true)
        .open(file.path())
        .map_err(|_| "choose a new file")?;
    fresh.write_all(text.as_bytes()).map_err(|_| "write")?;
    Ok(true)
}

fn main() {
    let root = std::env::current_exe()
        .unwrap()
        .parent()
        .unwrap()
        .to_path_buf();
    let mut args = std::env::args_os();
    if args.nth(1).as_deref() == Some(std::ffi::OsStr::new("--ahp-cli")) {
        std::process::exit(run_cli(&root, args));
    }
    let builder = tauri::Builder::default();
    #[cfg(feature = "standalone-updater")]
    let builder = builder
        .plugin(tauri_plugin_updater::Builder::new().build())
        .manage(updates::standalone::Pending::default());
    builder
        .plugin(tauri_plugin_single_instance::init(|app, _, _| {
            if let Some(window) = app.get_webview_window("main") {
                let _ = window.unminimize();
                let _ = window.set_focus();
            }
        }))
        .manage(Desktop {
            root,
            host: Mutex::new(None),
            selected: Mutex::new(Vec::new()),
        })
        .invoke_handler(tauri::generate_handler![
            updates::update_channel,
            updates::standalone::check_update,
            updates::standalone::install_update,
            dashboard,
            project_folder,
            choose_exports,
            export_report,
            export_identity
        ])
        .build(tauri::generate_context!())
        .expect("AHP desktop initialization failed")
        .run(|app, event| {
            if let RunEvent::Exit = event {
                let state = app.state::<Desktop>();
                tauri::async_runtime::block_on(async {
                    if let Ok(mut session) =
                        timeout(Duration::from_secs(2), state.host.lock()).await
                    {
                        if let Some(mut host) = session.take() {
                            drop(host.child.stdin.take());
                            let _ = timeout(Duration::from_secs(6), host.child.wait()).await;
                        }
                    }
                });
            }
        });
}
