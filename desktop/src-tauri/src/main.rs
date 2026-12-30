#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]
//! Finestra di Nux: avvia il nucleo Python e fa passare i messaggi JSON.

use serde_json::{json, Value};
use std::io::{BufRead, BufReader, Read, Write};
use std::path::{Path, PathBuf};
use std::process::{ChildStdin, Command, Stdio};
use std::sync::Mutex;
use std::{fs, thread::sleep, time::Duration};
use tauri::{ipc::Channel, AppHandle, State, WebviewWindow, WebviewWindowBuilder};
use tauri_plugin_dialog::DialogExt;

/// Lo stdin del nucleo: quando si chiude, il nucleo termina da solo.
#[derive(Default)]
struct Core(Mutex<Option<ChildStdin>>);

/// L'esito di una cancellazione delle tracce, da mostrare dopo il riavvio.
struct Wiped(Mutex<Option<Value>>);

/// Il file che chiede al prossimo avvio di cancellare i dati della finestra.
const WIPE: &str = "wipe.json";

#[cfg(windows)]
const PYTHON: &str = ".venv/Scripts/python.exe";
#[cfg(windows)]
const PACKAGED_PYTHON: &str = "python.exe";
#[cfg(not(windows))]
const PYTHON: &str = ".venv/bin/python";
#[cfg(not(windows))]
const PACKAGED_PYTHON: &str = "bin/python3";

/// Il Python della versione distribuita, accanto all'app, oppure quello del repository.
fn core_command() -> Result<Command, String> {
    let exe = std::env::current_exe().map_err(|e| e.to_string())?;
    let packaged = exe.with_file_name("python").join(PACKAGED_PYTHON);
    let (python, root) = if packaged.exists() {
        (packaged, exe.with_file_name(""))
    } else {
        let root = repository(&exe).ok_or("Nucleo Python non trovato: tieni l'app nella sua cartella, con tutti i file.")?;
        (root.join(PYTHON), root)
    };
    if !python.exists() {
        return Err(format!("Ambiente Python mancante: esegui \"uv sync\" in {}", root.display()));
    }
    let mut command = Command::new(python);
    // senza PYTHONHOME e PYTHONPATH di altri programmi
    command.args(["-m", "nux.bridge"]).current_dir(root).env_remove("PYTHONHOME").env_remove("PYTHONPATH");
    Ok(command)
}

fn repository(exe: &Path) -> Option<PathBuf> {
    exe.ancestors().find(|dir| dir.join("nux/bridge.py").exists()).map(Path::to_path_buf)
}

/// Avvia un nucleo nuovo e manda i suoi eventi all'interfaccia.
#[tauri::command]
fn connect(core: State<'_, Core>, on_event: Channel<Value>) -> Result<(), String> {
    let mut command = core_command()?;
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        command.creation_flags(0x0800_0000); // CREATE_NO_WINDOW
    }
    let mut child = command
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .map_err(|e| format!("Il nucleo Python non parte: {e}"))?;
    *core.0.lock().unwrap() = child.stdin.take();
    let stdout = child.stdout.take().unwrap();
    let mut stderr = child.stderr.take().unwrap();
    let errors = std::thread::spawn(move || {
        let mut bytes = Vec::new();
        let _ = stderr.read_to_end(&mut bytes);
        String::from_utf8_lossy(&bytes).into_owned()
    });
    std::thread::spawn(move || {
        for line in BufReader::new(stdout).lines().map_while(Result::ok) {
            if let Ok(event) = serde_json::from_str::<Value>(&line) {
                let _ = on_event.send(event);
            }
        }
        let _ = child.wait();
        let errors = errors.join().unwrap_or_default();
        let reason = errors.trim().lines().last().unwrap_or("nessun dettaglio");
        let _ = on_event.send(json!({ "event": "closed", "text": reason }));
    });
    Ok(())
}

#[tauri::command]
fn request(core: State<'_, Core>, message: Value) -> Result<(), String> {
    let mut stdin = core.0.lock().unwrap();
    let stdin = stdin.as_mut().ok_or("Il nucleo Python non è avviato")?;
    writeln!(stdin, "{message}").map_err(|e| format!("Il nucleo Python non risponde: {e}"))
}

/// Fa scegliere i file da allegare. L'elenco è vuoto se si annulla.
#[tauri::command]
async fn pick_files(window: WebviewWindow) -> Vec<PathBuf> {
    let picked = window.dialog().file().set_parent(&window).set_title("Allega file").blocking_pick_files();
    picked.unwrap_or_default().into_iter().filter_map(|file| file.into_path().ok()).collect()
}

/// Chiede dove salvare un file. Non dà niente se si annulla.
#[tauri::command]
async fn pick_save(window: WebviewWindow, name: String) -> Option<PathBuf> {
    let extension = Path::new(&name).extension().and_then(|e| e.to_str()).unwrap_or("txt").to_owned();
    let dialog = window.dialog().file().set_parent(&window).set_title("Salva con nome").set_file_name(&name);
    dialog.add_filter(extension.to_uppercase(), &[&extension]).blocking_save_file()?.into_path().ok()
}

/// La cartella in cui WebView2 salva i dati della finestra.
fn window_data(identifier: &str) -> Option<PathBuf> {
    #[cfg(windows)]
    let base = std::env::var_os("LOCALAPPDATA");
    #[cfg(not(windows))]
    let base = std::env::var_os("XDG_DATA_HOME");
    base.filter(|base| !base.is_empty()).map(|base| Path::new(&base).join(identifier))
}

/// Riavvia l'app, che prima di riaprire la finestra ne cancella i dati.
#[tauri::command]
fn wipe_and_restart(app: AppHandle, core: State<'_, Core>, report: Value) -> Result<(), String> {
    let folder = window_data(&app.config().identifier).ok_or("Cartella dei dati non trovata")?;
    fs::create_dir_all(&folder)
        .and_then(|_| fs::write(folder.join(WIPE), report.to_string()))
        .map_err(|e| format!("Non riesco a preparare la cancellazione: {e}"))?;
    core.0.lock().unwrap().take();
    app.restart()
}

/// Cancella i dati della finestra, se richiesto prima del riavvio.
fn finish_wipe(folder: &Path) -> Option<Value> {
    let report = fs::read_to_string(folder.join(WIPE)).ok()?;
    let mut report: Value = serde_json::from_str(&report).unwrap_or_else(|_| json!({}));
    // i processi della finestra precedente impiegano un po' a chiudersi
    for _ in 0..40 {
        if fs::remove_dir_all(folder).is_ok() || !folder.exists() {
            return Some(report);
        }
        sleep(Duration::from_millis(250));
    }
    let _ = fs::remove_file(folder.join(WIPE));
    match report["failed"].as_array_mut() {
        Some(failed) => failed.push(json!("i dati della finestra")),
        None => report["failed"] = json!(["i dati della finestra"]),
    }
    Some(report)
}

/// L'esito della cancellazione, una volta sola.
#[tauri::command]
fn wiped(report: State<'_, Wiped>) -> Option<Value> {
    report.0.lock().unwrap().take()
}

fn main() {
    let context = tauri::generate_context!();
    let report = window_data(&context.config().identifier).and_then(|folder| finish_wipe(&folder));
    tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .manage(Core::default())
        .manage(Wiped(Mutex::new(report)))
        .invoke_handler(tauri::generate_handler![connect, request, pick_files, pick_save, wipe_and_restart, wiped])
        .setup(|app| {
            // WebView2 salverebbe su disco i testi scritti nei campi, messaggi compresi
            WebviewWindowBuilder::from_config(app, &app.config().app.windows[0])?
                .general_autofill_enabled(false)
                .build()?;
            Ok(())
        })
        .run(context)
        .expect("avvio non riuscito");
}
