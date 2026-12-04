#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use serde_json::{json, Value};
use std::{
    fs,
    io::{BufRead, BufReader, Read, Write},
    path::{Path, PathBuf},
    process::{Command, Stdio},
    sync::Mutex,
};
use tauri::{Emitter, Manager, State};

struct Bridge {
    root: PathBuf,
    data: PathBuf,
    active: Mutex<Option<PathBuf>>,
}

const CALLS: &[&str] = &[
    "settings",
    "save_settings",
    "diagnostics",
    "capabilities",
    "new",
    "open",
    "recent",
    "forget",
    "relink",
    "probe",
    "analysis_status",
    "analyze",
    "search",
    "thumbnail",
    "proxy",
    "save_edits",
    "timeline_preview",
    "frame_step",
    "feedback",
    "export",
    "export_status",
    "export_resume",
    "storage",
    "clean",
    "open_folder",
];

fn parse_output(output: &[u8]) -> Result<Value, String> {
    let value: Value = serde_json::from_slice(output)
        .map_err(|_| "The worker returned malformed JSON.".to_string())?;
    if value["schema_version"] != 1 {
        return Err("The worker contract version is incompatible.".into());
    }
    Ok(value)
}

fn python(data: &Path, root: &Path) -> Result<PathBuf, String> {
    let settings = fs::read(data.join("settings.json"))
        .ok()
        .and_then(|raw| serde_json::from_slice::<Value>(&raw).ok());
    let configured = settings
        .as_ref()
        .and_then(|value| value["python"].as_str())
        .map(PathBuf::from);
    let native = std::env::var_os("LOCALAPPDATA")
        .map(PathBuf::from)
        .map(|path| path.join("Programs/Python/Python312/python.exe"));
    let candidates = [
        configured,
        std::env::var_os("VECTOCLIP_PYTHON").map(PathBuf::from),
        Some(root.join(".venv-hip/Scripts/python.exe")),
        native,
        Some(root.join(".venv/Scripts/python.exe")),
    ];
    candidates
        .into_iter()
        .flatten()
        .find(|path| {
            path.is_absolute()
                && path.is_file()
                && path
                    .file_name()
                    .is_some_and(|name| name.to_string_lossy().eq_ignore_ascii_case("python.exe"))
        })
        .ok_or_else(|| "Select an existing 64-bit Python 3.12 environment.".into())
}

#[cfg(windows)]
mod job {
    use std::os::windows::io::AsRawHandle;
    use std::process::Child;
    use windows_sys::Win32::{
        Foundation::{CloseHandle, HANDLE},
        System::JobObjects::*,
    };

    pub struct Lease(HANDLE);
    impl Lease {
        pub fn attach(child: &Child) -> std::io::Result<Self> {
            unsafe {
                let handle = CreateJobObjectW(std::ptr::null(), std::ptr::null());
                if handle.is_null() {
                    return Err(std::io::Error::last_os_error());
                }
                let lease = Self(handle);
                let mut info: JOBOBJECT_EXTENDED_LIMIT_INFORMATION = std::mem::zeroed();
                info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
                if SetInformationJobObject(
                    handle,
                    JobObjectExtendedLimitInformation,
                    (&info as *const JOBOBJECT_EXTENDED_LIMIT_INFORMATION).cast(),
                    std::mem::size_of_val(&info) as u32,
                ) == 0
                    || AssignProcessToJobObject(handle, child.as_raw_handle() as HANDLE) == 0
                {
                    return Err(std::io::Error::last_os_error());
                }
                Ok(lease)
            }
        }
    }
    impl Drop for Lease {
        fn drop(&mut self) {
            unsafe {
                CloseHandle(self.0);
            }
        }
    }
}

fn run_worker(
    app: &tauri::AppHandle,
    bridge: &Bridge,
    request: Value,
    cancel: &Path,
) -> Result<Value, String> {
    let op = request["operation"].as_str().unwrap_or("");
    let runtime = if op == "save_settings" {
        request["settings"]["python"]
            .as_str()
            .filter(|s| !s.is_empty())
            .map(PathBuf::from)
            .map(|path| {
                if path.is_absolute()
                    && path.is_file()
                    && path
                        .file_name()
                        .is_some_and(|s| s.to_string_lossy().eq_ignore_ascii_case("python.exe"))
                {
                    Ok(path)
                } else {
                    Err("Select the environment's python.exe.".to_string())
                }
            })
            .transpose()?
            .map_or_else(|| python(&bridge.data, &bridge.root), Ok)?
    } else {
        python(&bridge.data, &bridge.root)?
    };
    let mut command = Command::new(runtime);
    command
        .args(["-E", "-u", "-m", "vectoclip.desktop_worker"])
        .arg(&bridge.data)
        .arg(cancel)
        .current_dir(&bridge.root)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        command.creation_flags(0x08000200);
    }
    let mut child = command.spawn().map_err(|e| e.to_string())?;
    #[cfg(windows)]
    let _job = match job::Lease::attach(&child) {
        Ok(lease) => lease,
        Err(error) => {
            let _ = child.kill();
            let _ = child.wait();
            return Err(error.to_string());
        }
    };
    let stdout = child.stdout.take().unwrap();
    let stdout_read = std::thread::spawn(move || {
        let mut bytes = Vec::new();
        stdout
            .take(8_000_001)
            .read_to_end(&mut bytes)
            .map(|_| bytes)
    });
    let stderr = child.stderr.take().unwrap();
    let window = app.clone();
    let stderr_read = std::thread::spawn(move || {
        let mut last = String::new();
        for line in BufReader::new(stderr).lines().map_while(Result::ok) {
            if let Ok(progress) = serde_json::from_str::<Value>(&line) {
                if progress.get("stage").is_some() {
                    let _ = window.emit("worker-progress", progress);
                    continue;
                }
            }
            if !line.trim().is_empty() {
                last = line.chars().take(4000).collect();
            }
        }
        last
    });
    serde_json::to_writer(child.stdin.take().unwrap(), &request).map_err(|e| e.to_string())?;
    let exit = child.wait().map_err(|e| e.to_string())?;
    let output = stdout_read
        .join()
        .map_err(|_| "Worker output reader stopped.")?
        .map_err(|e| e.to_string())?;
    let diagnostic = stderr_read.join().unwrap_or_default();
    if !exit.success() {
        return Err(if exit.code() == Some(130) {
            "Canceled. Saved work can be resumed.".into()
        } else if diagnostic.is_empty() {
            format!("Worker stopped ({exit}).")
        } else {
            diagnostic
        });
    }
    let result = parse_output(&output)?;
    if let Some(paths) = result["_assets"].as_array() {
        for path in paths.iter().filter_map(Value::as_str) {
            let path = Path::new(path);
            let kind = path
                .extension()
                .and_then(|e| e.to_str())
                .unwrap_or("")
                .to_ascii_lowercase();
            if path.is_absolute()
                && path.is_file()
                && [
                    "mp4", "mov", "mkv", "webm", "avi", "ts", "ogv", "m4v", "jpg", "png",
                ]
                .contains(&kind.as_str())
            {
                app.asset_protocol_scope()
                    .allow_file(path)
                    .map_err(|e| e.to_string())?;
            }
        }
    }
    Ok(result)
}

#[tauri::command]
async fn worker(app: tauri::AppHandle, request: Value) -> Result<Value, String> {
    if !request["operation"]
        .as_str()
        .is_some_and(|op| CALLS.contains(&op))
    {
        return Err("Unknown desktop operation.".into());
    }
    let handle = app.clone();
    tauri::async_runtime::spawn_blocking(move || {
        let bridge = handle.state::<Bridge>();
        let cancel = bridge.data.join(format!("cancel-{}", std::process::id()));
        {
            let mut active = bridge.active.lock().map_err(|e| e.to_string())?;
            if active.is_some() {
                return Err("A worker is already running.".into());
            }
            let _ = fs::remove_file(&cancel);
            *active = Some(cancel.clone());
        }
        let result = run_worker(&handle, &bridge, request, &cancel);
        if let Ok(mut active) = bridge.active.lock() {
            *active = None;
        }
        let _ = fs::remove_file(&cancel);
        result
    })
    .await
    .map_err(|e| e.to_string())?
}

#[tauri::command]
fn cancel_worker(bridge: State<'_, Bridge>) -> Result<(), String> {
    if let Some(path) = bridge.active.lock().map_err(|e| e.to_string())?.as_ref() {
        fs::File::create(path)
            .and_then(|mut f| f.write_all(b"cancel"))
            .map_err(|e| e.to_string())?;
    }
    Ok(())
}

#[tauri::command]
fn first_use(bridge: State<'_, Bridge>) -> Value {
    json!({"python":python(&bridge.data,&bridge.root).ok(), "root": bridge.root})
}

fn main() {
    tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .setup(|app| {
            let root = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
                .join("../..")
                .canonicalize()?;
            let data = std::env::var_os("VECTOCLIP_DESKTOP_DATA")
                .map(PathBuf::from)
                .unwrap_or(app.path().app_local_data_dir()?);
            fs::create_dir_all(&data)?;
            app.manage(Bridge {
                root,
                data,
                active: Mutex::new(None),
            });
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![worker, cancel_worker, first_use])
        .run(tauri::generate_context!())
        .expect("VectoClip window could not start");
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn validates_worker_contract() {
        assert!(parse_output(br#"{"schema_version":1}"#).is_ok());
        assert!(parse_output(br#"{"schema_version":2}"#).is_err());
        assert!(parse_output(b"{malformed").is_err());
    }
}
