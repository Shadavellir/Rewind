//! Rewind - Tauri v2 host.
//!
//! * single-instance lock (registered first)
//! * system tray with live status + "Pause Tracking for 1 Hour"
//! * `rewind-worker` Python sidecar with auto-restart watchdog and clean shutdown
//! * `rpc` command: the React UI talks to the sidecar through JSON lines on stdin/stdout
//! * closing the window destroys the webview (near-zero RAM); the tray keeps running

use std::collections::{HashMap, VecDeque};
use std::path::PathBuf;
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
use std::sync::Mutex as StdMutex;
use std::time::{Duration, Instant};

use base64::{engine::general_purpose::STANDARD, Engine};
use serde_json::{json, Value};
use tauri::menu::{CheckMenuItem, Menu, MenuItem, PredefinedMenuItem};
use tauri::tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent};
use tauri::{AppHandle, Emitter, Manager, RunEvent, WebviewUrl, WebviewWindowBuilder, Wry};
use tauri_plugin_shell::process::{CommandChild, CommandEvent};
use tauri_plugin_shell::ShellExt;
use tokio::sync::{oneshot, Mutex};

type Reply = Result<Value, String>;

/// Shared state for the Python sidecar.
struct Worker {
    child: Mutex<Option<CommandChild>>,
    pending: StdMutex<HashMap<u64, oneshot::Sender<Reply>>>,
    next_id: AtomicU64,
    ready: AtomicBool,
    quitting: AtomicBool,
    gave_up: AtomicBool,
}

impl Default for Worker {
    fn default() -> Self {
        Self {
            child: Mutex::new(None),
            pending: StdMutex::new(HashMap::new()),
            next_id: AtomicU64::new(1),
            ready: AtomicBool::new(false),
            quitting: AtomicBool::new(false),
            gave_up: AtomicBool::new(false),
        }
    }
}

/// Tray menu items we need to update live.
struct TrayItems {
    status: MenuItem<Wry>,
    pause: CheckMenuItem<Wry>,
}

// ---------------------------------------------------------------------------
// Window management
// ---------------------------------------------------------------------------

/// Show (or re-create) the main window. Always hop onto the async runtime:
/// building a window from the main thread's event handlers can deadlock on Windows.
fn open_main(app: &AppHandle) {
    let app = app.clone();
    tauri::async_runtime::spawn(async move {
        show_main(&app);
    });
}

fn show_main(app: &AppHandle) {
    if let Some(w) = app.get_webview_window("main") {
        let _ = w.unminimize();
        let _ = w.show();
        let _ = w.set_focus();
        return;
    }
    let built = WebviewWindowBuilder::new(app, "main", WebviewUrl::App("index.html".into()))
        .title("Rewind")
        .inner_size(1240.0, 800.0)
        .min_inner_size(980.0, 640.0)
        .center()
        .build();
    if let Err(e) = built {
        eprintln!("[rewind] could not create the main window: {e}");
    }
}

// ---------------------------------------------------------------------------
// Worker IPC
// ---------------------------------------------------------------------------

async fn call_worker(app: &AppHandle, method: &str, params: Value, timeout: Duration) -> Reply {
    let w = app.state::<Worker>();

    // The worker needs a moment to boot (PyInstaller unpack + DB init).
    let started = Instant::now();
    while !w.ready.load(Ordering::SeqCst) {
        if w.gave_up.load(Ordering::SeqCst) {
            return Err("The background worker keeps crashing, so Rewind stopped restarting it. \
                        Check the installation and restart the app."
                .into());
        }
        if started.elapsed() > Duration::from_secs(20) {
            return Err("The background worker did not start.".into());
        }
        tokio::time::sleep(Duration::from_millis(100)).await;
    }

    let id = w.next_id.fetch_add(1, Ordering::SeqCst);
    let (tx, rx) = oneshot::channel();
    w.pending.lock().unwrap().insert(id, tx);

    let line = format!("{}\n", json!({ "id": id, "method": method, "params": params }));
    {
        let mut guard = w.child.lock().await;
        match guard.as_mut() {
            Some(child) => {
                if let Err(e) = child.write(line.as_bytes()) {
                    w.pending.lock().unwrap().remove(&id);
                    return Err(format!("Could not reach the worker: {e}"));
                }
            }
            None => {
                w.pending.lock().unwrap().remove(&id);
                return Err("The background worker is restarting - try again in a moment.".into());
            }
        }
    }

    match tokio::time::timeout(timeout, rx).await {
        Ok(Ok(reply)) => reply,
        Ok(Err(_)) => Err("The background worker restarted before it could answer.".into()),
        Err(_) => {
            w.pending.lock().unwrap().remove(&id);
            Err(format!("The worker took too long to answer ({method})."))
        }
    }
}

#[tauri::command]
async fn rpc(app: AppHandle, method: String, params: Option<Value>) -> Reply {
    call_worker(
        &app,
        &method,
        params.unwrap_or_else(|| json!({})),
        Duration::from_secs(180),
    )
    .await
}

/// Cached images (watchlist posters and game covers) live under %AppData%\Rewind; hand them to the UI as data URIs.
#[tauri::command]
fn read_poster(path: String) -> Result<String, String> {
    let root = appdata_root();
    let canon = PathBuf::from(&path).canonicalize().map_err(|e| e.to_string())?;
    let allowed = ["posters", "games-covers"].iter().any(|dir| {
        root.join(dir)
            .canonicalize()
            .map(|base| canon.starts_with(base))
            .unwrap_or(false)
    });
    if !allowed {
        return Err("path outside the image cache".into());
    }
    let bytes = std::fs::read(&canon).map_err(|e| e.to_string())?;
    let mime = match canon.extension().and_then(|e| e.to_str()).map(|e| e.to_ascii_lowercase()).as_deref() {
        Some("png") => "image/png",
        Some("webp") => "image/webp",
        Some("gif") => "image/gif",
        _ => "image/jpeg",
    };
    Ok(format!("data:{};base64,{}", mime, STANDARD.encode(bytes)))
}

fn appdata_root() -> PathBuf {
    if let Ok(over) = std::env::var("REWIND_DATA_DIR") {
        return PathBuf::from(over);
    }
    if cfg!(windows) {
        let base = std::env::var("APPDATA").unwrap_or_default();
        PathBuf::from(base).join("Rewind")
    } else {
        PathBuf::from(std::env::var("HOME").unwrap_or_default())
            .join(".local")
            .join("share")
            .join("Rewind")
    }
}

// ---------------------------------------------------------------------------
// Tray status
// ---------------------------------------------------------------------------

fn fmt_mins(m: i64) -> String {
    if m >= 60 {
        let (h, r) = (m / 60, m % 60);
        if r == 0 { format!("{h}h") } else { format!("{h}h {r}m") }
    } else {
        format!("{m}m")
    }
}

fn status_text(st: &Value) -> String {
    if st["paused_until"].is_string() {
        let mins = st["paused_mins"].as_i64().unwrap_or(0);
        return format!("Rewind — Paused ({} remaining)", fmt_mins(mins));
    }
    let services = st["services"].as_array().cloned().unwrap_or_default();
    match services.len() {
        0 => {
            if st["afk"].as_bool().unwrap_or(false) {
                "Rewind — Away from keyboard".to_string()
            } else {
                "Rewind — Waiting for activity".to_string()
            }
        }
        1 => format!("Rewind — {}", services[0]["summary"].as_str().unwrap_or("Tracking")),
        n => format!("Rewind — Tracking Active · {} background services", n),
    }
}

fn apply_status(app: &AppHandle, st: &Value) {
    let text = status_text(st);
    if let Some(tray) = app.tray_by_id("main") {
        let _ = tray.set_tooltip(Some(text.as_str()));
    }
    if let Some(items) = app.try_state::<TrayItems>() {
        let _ = items.status.set_text(&text);
        let _ = items.pause.set_checked(st["paused_until"].is_string());
    }
    let _ = app.emit("worker-status", st.clone());
}

// ---------------------------------------------------------------------------
// Worker supervision (watchdog)
// ---------------------------------------------------------------------------

fn handle_line(app: &AppHandle, raw: &str) {
    let line = raw.trim();
    if line.is_empty() {
        return;
    }
    let Ok(msg) = serde_json::from_str::<Value>(line) else {
        eprintln!("[worker] {line}");
        return;
    };
    let w = app.state::<Worker>();
    match msg["type"].as_str() {
        Some("response") => {
            if let Some(id) = msg["id"].as_u64() {
                if let Some(tx) = w.pending.lock().unwrap().remove(&id) {
                    let reply = if msg["ok"].as_bool().unwrap_or(false) {
                        Ok(msg["result"].clone())
                    } else {
                        Err(msg["error"].as_str().unwrap_or("Unknown worker error").to_string())
                    };
                    let _ = tx.send(reply);
                }
            }
        }
        Some("status") => apply_status(app, &msg),
        Some("ready") => w.ready.store(true, Ordering::SeqCst),
        _ => {}
    }
}

fn fail_all_pending(app: &AppHandle) {
    let w = app.state::<Worker>();
    // Dropping the senders makes every waiting rpc() return an error.
    w.pending.lock().unwrap().clear();
}

fn spawn_worker_watchdog(app: AppHandle) {
    tauri::async_runtime::spawn(async move {
        let mut starts: VecDeque<Instant> = VecDeque::new();
        loop {
            let w = app.state::<Worker>();
            if w.quitting.load(Ordering::SeqCst) {
                break;
            }

            // Safety limiter: at most 5 (re)starts per 60 seconds.
            let now = Instant::now();
            starts.push_back(now);
            while starts.front().map_or(false, |t| now.duration_since(*t) > Duration::from_secs(60)) {
                starts.pop_front();
            }
            if starts.len() > 5 {
                eprintln!("[rewind] worker crashed 5 times within 60s - giving up");
                w.gave_up.store(true, Ordering::SeqCst);
                let _ = app.emit("worker-failed", json!({}));
                break;
            }

            let spawned = app
                .shell()
                .sidecar("rewind-worker")
                .map(|c| c.args(["daemon"]))
                .and_then(|c| c.spawn());
            let (mut rx, child) = match spawned {
                Ok(pair) => pair,
                Err(e) => {
                    eprintln!("[rewind] could not start rewind-worker: {e}");
                    tokio::time::sleep(Duration::from_secs(3)).await;
                    continue;
                }
            };
            *w.child.lock().await = Some(child);

            while let Some(event) = rx.recv().await {
                match event {
                    CommandEvent::Stdout(bytes) => {
                        handle_line(&app, &String::from_utf8_lossy(&bytes));
                    }
                    CommandEvent::Stderr(bytes) => {
                        eprintln!("[worker] {}", String::from_utf8_lossy(&bytes).trim_end());
                    }
                    CommandEvent::Error(e) => eprintln!("[worker] error: {e}"),
                    CommandEvent::Terminated(p) => {
                        eprintln!("[rewind] worker exited (code {:?}, signal {:?})", p.code, p.signal);
                        break;
                    }
                    _ => {}
                }
            }

            *w.child.lock().await = None;
            w.ready.store(false, Ordering::SeqCst);
            fail_all_pending(&app);
            if w.quitting.load(Ordering::SeqCst) {
                break;
            }
            tokio::time::sleep(Duration::from_secs(3)).await;
        }
    });
}

/// Flush sessions, close the worker's stdin, wait for it to exit, then quit.
async fn graceful_quit(app: AppHandle) {
    let w = app.state::<Worker>();
    w.quitting.store(true, Ordering::SeqCst);
    if w.ready.load(Ordering::SeqCst) {
        let _ = call_worker(&app, "shutdown", json!({}), Duration::from_secs(4)).await;
        for _ in 0..40 {
            if w.child.lock().await.is_none() {
                break;
            }
            tokio::time::sleep(Duration::from_millis(100)).await;
        }
    }
    if let Some(child) = w.child.lock().await.take() {
        let _ = child.kill(); // dropping/killing closes stdin as a last resort
    }
    app.exit(0);
}

// ---------------------------------------------------------------------------
// App entry
// ---------------------------------------------------------------------------

fn build_tray(app: &AppHandle) -> tauri::Result<()> {
    let status = MenuItem::with_id(app, "status", "Rewind — starting…", false, None::<&str>)?;
    let open = MenuItem::with_id(app, "open", "Open Rewind", true, None::<&str>)?;
    let pause = CheckMenuItem::with_id(app, "pause", "Pause Tracking for 1 Hour", true, false, None::<&str>)?;
    let quit = MenuItem::with_id(app, "quit", "Quit Rewind", true, None::<&str>)?;
    let sep1 = PredefinedMenuItem::separator(app)?;
    let sep2 = PredefinedMenuItem::separator(app)?;
    let menu = Menu::with_items(app, &[&status, &sep1, &open, &pause, &sep2, &quit])?;

    let mut builder = TrayIconBuilder::with_id("main")
        .tooltip("Rewind")
        .menu(&menu)
        .show_menu_on_left_click(false)
        .on_menu_event(|app, event| match event.id().as_ref() {
            "open" => open_main(app),
            "pause" => {
                let app = app.clone();
                tauri::async_runtime::spawn(async move {
                    let checked = app
                        .try_state::<TrayItems>()
                        .and_then(|t| t.pause.is_checked().ok())
                        .unwrap_or(false);
                    let params = if checked { json!({ "minutes": 60 }) } else { json!({ "minutes": null }) };
                    if let Err(e) = call_worker(&app, "set_pause", params, Duration::from_secs(10)).await {
                        eprintln!("[rewind] pause toggle failed: {e}");
                    }
                    // refresh tray text right away
                    if let Ok(st) = call_worker(&app, "get_status", json!({}), Duration::from_secs(10)).await {
                        apply_status(&app, &st);
                    }
                });
            }
            "quit" => {
                let app = app.clone();
                tauri::async_runtime::spawn(graceful_quit(app));
            }
            _ => {}
        })
        .on_tray_icon_event(|tray, event| {
            if let TrayIconEvent::Click {
                button: MouseButton::Left,
                button_state: MouseButtonState::Up,
                ..
            } = event
            {
                open_main(tray.app_handle());
            }
        });
    if let Some(icon) = app.default_window_icon() {
        builder = builder.icon(icon.clone());
    }
    builder.build(app)?;
    app.manage(TrayItems { status, pause });
    Ok(())
}

pub fn run() {
    let launched_by_autostart = std::env::args().any(|a| a == "--autostart");

    let mut builder = tauri::Builder::default();

    // Must be registered first: a second launch just focuses the existing window.
    #[cfg(desktop)]
    {
        builder = builder.plugin(tauri_plugin_single_instance::init(|app, _args, _cwd| {
            open_main(app);
        }));
    }

    builder = builder
        .plugin(tauri_plugin_shell::init())
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_fs::init());

    #[cfg(desktop)]
    {
        builder = builder.plugin(tauri_plugin_autostart::init(
            tauri_plugin_autostart::MacosLauncher::LaunchAgent,
            Some(vec!["--autostart"]),
        ));
    }

    builder
        .manage(Worker::default())
        .invoke_handler(tauri::generate_handler![rpc, read_poster])
        .setup(move |app| {
            let handle = app.handle().clone();
            build_tray(&handle)?;
            spawn_worker_watchdog(handle.clone());

            if launched_by_autostart {
                // Boot straight to the tray when "Start Minimized to System Tray" is on.
                let h = handle.clone();
                tauri::async_runtime::spawn(async move {
                    let settings = call_worker(&h, "get_settings", json!({}), Duration::from_secs(25)).await;
                    let minimized = settings
                        .as_ref()
                        .ok()
                        .map(|s| s["start_minimized_tray"] == "1")
                        .unwrap_or(false);
                    if !minimized {
                        show_main(&h);
                    }
                });
            } else {
                show_main(&handle);
            }
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("error while building Rewind")
        .run(|_app, event| {
            // Closing the last window must not quit: the tray keeps tracking.
            if let RunEvent::ExitRequested { api, code, .. } = event {
                if code.is_none() {
                    api.prevent_exit();
                }
            }
        });
}
