#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]
//! Finestra di Nux: avvia il nucleo Python e fa passare i messaggi JSON.

use serde_json::{json, Value};
use std::io::{BufRead, BufReader, Read, Write};
use std::path::{Path, PathBuf};
use std::process::{ChildStdin, Command, Stdio};
use std::sync::Mutex;
use tauri::{ipc::Channel, State};

/// Lo stdin del nucleo: quando si chiude, il nucleo termina da solo.
#[derive(Default)]
struct Core(Mutex<Option<ChildStdin>>);

#[cfg(windows)]
const PYTHON: &str = ".venv/Scripts/python.exe";
#[cfg(not(windows))]
const PYTHON: &str = ".venv/bin/python";

/// Il nucleo impacchettato accanto all'app, oppure quello del repository.
fn core_command() -> Result<Command, String> {
    let exe = std::env::current_exe().map_err(|e| e.to_string())?;
    let packaged = exe.with_file_name(format!("nux-core{}", std::env::consts::EXE_SUFFIX));
    if packaged.exists() {
        return Ok(Command::new(packaged));
    }
    let root = repository(&exe).ok_or("Nucleo Python non trovato: tieni l'app nella cartella di Nux.")?;
    let python = root.join(PYTHON);
    if !python.exists() {
        return Err(format!("Ambiente Python mancante: esegui \"uv sync\" in {}", root.display()));
    }
    let mut command = Command::new(python);
    command.args(["-m", "nux.bridge"]).current_dir(root);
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

fn main() {
    tauri::Builder::default()
        .manage(Core::default())
        .invoke_handler(tauri::generate_handler![connect, request])
        .run(tauri::generate_context!())
        .expect("avvio non riuscito");
}
