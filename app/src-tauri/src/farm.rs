//! The farm server, run by the app: opening the app starts the farm you used last, closing it stops it cleanly.
//! The app keeps a pipe open to the farm's input and closes it to stop the farm; the engine takes that as the same
//! clean stop as Ctrl+C, folding its log back into the farm file. That works on Windows, which has no SIGTERM, and
//! the pipe also closes if the app crashes. "Switch farm" stops one farm file and starts another. Recent farms are
//! kept in the app's config folder (Mac: ~/Library/Application Support/org.hearthewild.farmstories; Windows:
//! %APPDATA%\org.hearthewild.farmstories).

use serde::{Deserialize, Serialize};
use std::io::{BufRead, BufReader, Write};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::Mutex;
use std::time::Duration;
use tauri::Manager;

const PORT: u16 = 8787;
/// The recent list's name for "the farm on my server" (docs/SELF-HOSTING.md): the engine then keeps this computer's
/// copy of it and talks to the server.
pub const SERVER: &str = "server";

/// The server that is the farm's home: its address and pairing code, typed in by the farmer, kept only in this
/// computer's farms.json (readable by this user only).
#[derive(Default, Serialize, Deserialize, Clone)]
pub struct ServerCfg {
  pub url: String,
  pub code: String,
}

#[derive(Default, Serialize, Deserialize, Clone)]
pub struct Config {
  #[serde(default)]
  pub recent: Vec<String>,
  #[serde(default)]
  pub engine: Option<String>,
  #[serde(default, skip_serializing_if = "Option::is_none")]
  pub server: Option<ServerCfg>,
  /// "Only this computer": the farm answers nothing else on the network (no phones), for a café or hotel Wi-Fi
  #[serde(default)]
  pub alone: bool,
}

#[derive(Serialize, Clone)]
pub struct Status {
  pub running: bool,
  pub path: Option<String>,
  pub address: String,
  pub code: Option<String>,
  pub phone: Vec<String>,
  pub recent: Vec<String>,
  pub error: Option<String>,
  pub log: Option<String>,
  /// the server's address when one is set (never its pairing code)
  pub server: Option<String>,
  /// the farm answers only this computer (Settings › Your farm)
  pub alone: bool,
}

#[derive(Default)]
pub struct Farm {
  child: Option<Child>,
  path: Option<String>,
  code: Option<String>,
  phone: Vec<String>,
  error: Option<String>,
}

pub struct FarmState(pub Mutex<Farm>);

fn config_file(app: &tauri::AppHandle) -> Option<PathBuf> {
  app.path().app_config_dir().ok().map(|d| d.join("farms.json"))
}

fn log_file(app: &tauri::AppHandle) -> Option<PathBuf> {
  app.path().app_log_dir().ok().map(|d| d.join("farm-server.log"))
}

pub fn load_config(app: &tauri::AppHandle) -> Config {
  config_file(app)
    .and_then(|f| std::fs::read_to_string(f).ok())
    .and_then(|s| serde_json::from_str(&s).ok())
    .unwrap_or_default()
}

fn save_config(app: &tauri::AppHandle, c: &Config) {
  if let Some(f) = config_file(app) {
    let _ = std::fs::create_dir_all(f.parent().unwrap());
    let _ = std::fs::write(&f, serde_json::to_string_pretty(c).unwrap_or_default());
    #[cfg(unix)]
    {   // the server's pairing code is in it
      use std::os::unix::fs::PermissionsExt;
      let _ = std::fs::set_permissions(&f, std::fs::Permissions::from_mode(0o600));
    }
  }
}

/// Where this computer keeps its copy of the farm on the server.
fn copy_dir(app: &tauri::AppHandle) -> Result<PathBuf, String> {
  app.path().app_data_dir().map(|d| d.join("server-copy")).map_err(|e| format!("No folder for the farm's copy: {e}"))
}

/// What the engine is started with: `serve FARM` (with the server's address, if one is set, for sending the farm
/// back and for an old server after a takeover), or `serve --copy DIR --server URL` for the farm on the server.
/// Farm files here that a hand-over renamed to <farm>.on-server are seeds: pieces, photos and papers already here.
fn engine_args(path: &str, cfg: &Config, copy: Option<&Path>) -> Result<(Vec<String>, Vec<(String, String)>), String> {
  let mut args: Vec<String> = vec!["-X".into(), "utf8".into(), "-u".into(), "-m".into(), "farmstories".into(), "serve".into()];
  let mut env: Vec<(String, String)> = vec![];
  if path == SERVER {
    let sv = cfg.server.as_ref().ok_or("No server is set. Choose \"Use the farm on my server\" first.")?;
    let dir = copy.ok_or("No folder for the farm's copy")?;
    args.extend(["--copy".into(), dir.to_string_lossy().into_owned(), "--server".into(), sv.url.clone()]);
    for p in cfg.recent.iter().filter(|p| p.as_str() != SERVER) {
      let seed = format!("{p}.on-server");
      if Path::new(&seed).is_file() { args.extend(["--seed".into(), seed]); }
    }
    env.push(("FARMSTORIES_SERVER_CODE".into(), sv.code.clone()));
  } else {
    args.push(path.into());
    if cfg.alone { args.extend(["--host".into(), "127.0.0.1".into()]); }
    if let Some(sv) = &cfg.server {
      env.push(("FARMSTORIES_SERVER_URL".into(), sv.url.clone()));
      env.push(("FARMSTORIES_SERVER_CODE".into(), sv.code.clone()));
    }
  }
  args.extend(["--port".into(), PORT.to_string()]);
  Ok((args, env))
}

/// How the farm is run: the Python to use, and the folder to run it in.
#[derive(Debug, PartialEq)]
struct Engine {
  python: PathBuf,
  dir: PathBuf,
}

/// The Python of an engine folder's own environment (`.venv`), where each system keeps it.
fn venv_python(engine: &Path, windows: bool) -> PathBuf {
  if windows { engine.join(".venv").join("Scripts").join("python.exe") } else { engine.join(".venv").join("bin").join("python") }
}

/// The Python bundled into the installed app, with the engine and its packages in its own site-packages
/// (`<install folder>\engine\python.exe` on Windows; `engine/bin/python3` in the Linux packages and in the Mac app's
/// `Contents/Resources`).
fn bundled_python(resources: &Path, windows: bool) -> PathBuf {
  if windows { resources.join("engine").join("python.exe") } else { resources.join("engine").join("bin").join("python3") }
}

/// An engine source folder (one with `farmstories` in it), run with its `.venv` or else the system's Python.
fn source_engine(dir: PathBuf, windows: bool) -> Result<Engine, String> {
  if !dir.join("farmstories").is_dir() {
    return Err(format!("The Farm Stories engine wasn't found at {}", dir.display()));
  }
  let venv = venv_python(&dir, windows);
  let python = if venv.is_file() { venv } else { PathBuf::from(if windows { "python" } else { "python3" }) };
  Ok(Engine { python, dir })
}

/// The engine that runs the farm, the first of: the folder named `engine` in farms.json; the engine bundled into
/// the app (the Windows, Linux and Mac packages); the engine folder next to this app's source (a developer build).
fn find_engine(configured: Option<&str>, resources: Option<&Path>, source: PathBuf, windows: bool) -> Result<Engine, String> {
  if let Some(e) = configured {
    return source_engine(PathBuf::from(e), windows);
  }
  if let Some(res) = resources {
    let python = bundled_python(res, windows);
    if python.is_file() {
      return Ok(Engine { python, dir: res.join("engine") });
    }
  }
  source_engine(source, windows)
}

fn status_of(app: &tauri::AppHandle, f: &mut Farm) -> Status {
  if let Some(ch) = f.child.as_mut() {
    if let Ok(Some(st)) = ch.try_wait() {
      f.child = None;
      if f.error.is_none() {
        f.error = Some(format!("The farm stopped by itself ({st}). See the log."));
      }
    }
  }
  Status {
    running: f.child.is_some(),
    path: f.path.clone(),
    address: format!("http://127.0.0.1:{PORT}"),
    code: f.code.clone(),
    phone: if f.child.is_some() { f.phone.clone() } else { vec![] },
    recent: load_config(app).recent,
    error: f.error.clone(),
    log: log_file(app).map(|p| p.to_string_lossy().into_owned()),
    server: load_config(app).server.map(|s| s.url),
    alone: load_config(app).alone,
  }
}

/// Waits up to `tenths` tenths of a second for the farm to end; true once it has.
fn ended(ch: &mut Child, tenths: u32) -> bool {
  for _ in 0..tenths {
    if let Ok(Some(_)) = ch.try_wait() { return true; }
    std::thread::sleep(Duration::from_millis(100));
  }
  false
}

fn stop_child(f: &mut Farm) {
  if let Some(mut ch) = f.child.take() {
    drop(ch.stdin.take());   // closing the farm's input is the clean stop, on every system
    if ended(&mut ch, 100) { return; }   // up to 10 s to fold the log back into the farm file
    #[cfg(unix)]
    {   // an engine from before the input pipe: SIGTERM, as before
      let _ = Command::new("kill").args(["-TERM", &ch.id().to_string()]).status();
      if ended(&mut ch, 50) { return; }
    }
    let _ = ch.kill();
    let _ = ch.wait();
  }
}

fn start_child(app: &tauri::AppHandle, f: &mut Farm, path: &str) -> Result<(), String> {
  // scripts/farm-server.sh hand (and "Send the farm to my server") rename the farm to <farm>.on-server
  if path != SERVER && Path::new(&format!("{path}.on-server")).is_file() {
    return Err("This farm is on your server just now. Choose \"Use the farm on my server\" in the farm switcher.".into());
  }
  if path != SERVER && !Path::new(path).is_file() {
    return Err(format!("There is no farm file at {path}"));
  }
  if std::net::TcpStream::connect_timeout(&format!("127.0.0.1:{PORT}").parse().unwrap(), Duration::from_millis(300)).is_ok() {
    let other = if cfg!(windows) { "a Command Prompt window" } else { "a Terminal window" };
    return Err(format!("Another program is already using port {PORT}. Close the other farm server ({other}, perhaps) and try again."));
  }
  let mut cfg = load_config(app);
  let source = Path::new(env!("CARGO_MANIFEST_DIR")).join("..").join("..").join("engine");
  let eng = find_engine(cfg.engine.as_deref(), app.path().resource_dir().ok().as_deref(), source, cfg!(windows))?;
  let mut cmd = Command::new(&eng.python);
  // -X utf8: text in UTF-8 whatever the system's language (Windows would use its own code page); the bundled Python
  // ignores PYTHON* settings, so it is said on the command line too.
  let copy = if path == SERVER { Some(copy_dir(app)?) } else { None };
  let (args, env) = engine_args(path, &cfg, copy.as_deref())?;
  cmd.args(&args)
    .envs(env)
    .current_dir(&eng.dir)
    .env_remove("ANTHROPIC_BASE_URL")
    .env("PYTHONUTF8", "1")
    .env("FARMSTORIES_STOP_ON_EOF", "1")
    .stdin(Stdio::piped())
    .stdout(Stdio::piped())
    .stderr(Stdio::piped());
  #[cfg(windows)]
  {
    use std::os::windows::process::CommandExt;
    cmd.creation_flags(0x0800_0000);   // CREATE_NO_WINDOW: no black console window behind the app
  }
  let mut ch = cmd.spawn().map_err(|e| format!("Could not start the farm: {e}"))?;
  let log = log_file(app);
  if let Some(l) = &log { let _ = std::fs::create_dir_all(l.parent().unwrap()); }
  let open_log = move || log.as_ref().and_then(|l| std::fs::OpenOptions::new().create(true).append(true).open(l).ok());
  // Everything the farm prints goes to the log; the pairing code is read from it as it goes past.
  let (tx, rx) = std::sync::mpsc::channel::<(bool, String)>();
  let out = ch.stdout.take().unwrap();
  let mut lo = open_log();
  std::thread::spawn(move || {
    for line in BufReader::new(out).lines().map_while(Result::ok) {
      let t = line.trim();
      let code = t.strip_prefix("Pairing code:");
      // the log is what people are told to read, and may paste into a bug report: never the pairing code
      if let Some(w) = lo.as_mut() {
        let _ = if code.is_some() { writeln!(w, "  Pairing code: (not written here; see Settings › Your farm)") } else { writeln!(w, "{line}") };
      }
      // "Laptop address:" is what engines before 0.9 printed
      if let Some(a) = t.strip_prefix("Computer address:").or_else(|| t.strip_prefix("Laptop address:")) { let _ = tx.send((false, a.trim().to_string())); }
      if let Some(c) = code { let _ = tx.send((true, c.trim().to_string())); }
    }
  });
  let err = ch.stderr.take().unwrap();
  let mut le = open_log();
  std::thread::spawn(move || {
    for line in BufReader::new(err).lines().map_while(Result::ok) {
      if let Some(w) = le.as_mut() { let _ = writeln!(w, "{line}"); }
    }
  });
  let mut phone = vec![];
  let got = loop {
    match rx.recv_timeout(Duration::from_secs(60)) {
      Ok((false, a)) => phone.push(a),
      Ok((true, c)) => break Some(c),
      Err(_) => break None,
    }
  };
  match got {
    Some(code) => {
      f.phone = phone;
      f.child = Some(ch);
      f.path = Some(path.to_string());
      f.code = Some(code);
      f.error = None;
      cfg.recent.retain(|p| p != path);
      cfg.recent.insert(0, path.to_string());
      cfg.recent.truncate(8);
      save_config(app, &cfg);
      Ok(())
    }
    None => {
      let _ = ch.kill();
      Err("The farm didn't start. The log says why.".into())
    }
  }
}

fn run_start(app: &tauri::AppHandle, path: Option<String>) -> Status {
  let st = app.state::<FarmState>();
  let mut f = st.0.lock().unwrap();
  let want = path.or_else(|| f.path.clone()).or_else(|| load_config(app).recent.into_iter().next());
  match want {
    None => { f.error = None; }
    Some(p) => {
      stop_child(&mut f);
      if let Err(e) = start_child(app, &mut f, &p) { f.error = Some(e); f.path = Some(p); f.code = None; }
    }
  }
  status_of(app, &mut f)
}

/// "Only this computer" on or off: kept, and the farm started again with it.
#[tauri::command]
pub async fn farm_alone(app: tauri::AppHandle, alone: bool) -> Status {
  tauri::async_runtime::spawn_blocking(move || {
    let mut cfg = load_config(&app);
    cfg.alone = alone;
    save_config(&app, &cfg);
    run_start(&app, None)
  }).await.unwrap()
}

/// Starts a farm (or the last one, or restarts the current one). Runs off the main thread: starting can take seconds.
#[tauri::command]
pub async fn farm_start(app: tauri::AppHandle, path: Option<String>) -> Status {
  tauri::async_runtime::spawn_blocking(move || run_start(&app, path)).await.unwrap()
}

#[tauri::command]
pub fn farm_status(app: tauri::AppHandle) -> Status {
  let st = app.state::<FarmState>();
  let mut f = st.0.lock().unwrap();
  status_of(&app, &mut f)
}

#[tauri::command]
pub async fn farm_stop(app: tauri::AppHandle) -> Status {
  tauri::async_runtime::spawn_blocking(move || {
    let st = app.state::<FarmState>();
    let mut f = st.0.lock().unwrap();
    stop_child(&mut f);
    f.error = None;
    status_of(&app, &mut f)
  }).await.unwrap()
}

/// The made-up demo farm (`farmstories demo`): the engine writes it into the app's data folder the first
/// time and again once it is a month old (so its records still reach yesterday), then it opens like any farm. Nothing
/// in it is real. A file there that is not a demo farm is never replaced.
#[tauri::command]
pub async fn farm_demo(app: tauri::AppHandle) -> Status {
  tauri::async_runtime::spawn_blocking(move || match make_demo(&app) {
    Ok(path) => run_start(&app, Some(path)),
    Err(e) => {
      let st = app.state::<FarmState>();
      let mut f = st.0.lock().unwrap();
      f.error = Some(e);
      status_of(&app, &mut f)
    }
  }).await.unwrap()
}

fn make_demo(app: &tauri::AppHandle) -> Result<String, String> {
  let dir = app.path().app_data_dir().map_err(|e| format!("No folder for the demo farm: {e}"))?;
  std::fs::create_dir_all(&dir).map_err(|e| format!("No folder for the demo farm: {e}"))?;
  let path = dir.join("Sunbird Hollow (demo).gpkg").to_string_lossy().to_string();
  let cfg = load_config(app);
  let source = Path::new(env!("CARGO_MANIFEST_DIR")).join("..").join("..").join("engine");
  let eng = find_engine(cfg.engine.as_deref(), app.path().resource_dir().ok().as_deref(), source, cfg!(windows))?;
  let mut cmd = Command::new(&eng.python);
  cmd.args(["-X", "utf8", "-m", "farmstories", "demo", &path, "--refresh", "30"])
    .current_dir(&eng.dir)
    .env_remove("ANTHROPIC_BASE_URL")
    .env("PYTHONUTF8", "1");
  #[cfg(windows)]
  {
    use std::os::windows::process::CommandExt;
    cmd.creation_flags(0x0800_0000);   // CREATE_NO_WINDOW
  }
  let out = cmd.output().map_err(|e| format!("Could not make the demo farm: {e}"))?;
  if !out.status.success() {
    if let Some(l) = log_file(app) {
      let _ = std::fs::create_dir_all(l.parent().unwrap());
      if let Ok(mut w) = std::fs::OpenOptions::new().create(true).append(true).open(l) {
        let _ = w.write_all(&out.stderr);
      }
    }
    return Err("The demo farm could not be made. The log says why.".into());
  }
  Ok(path)
}

/// "Start a new farm…": an empty farm file named after the farm, in the folder the farmer chose, then opened.
#[tauri::command]
pub async fn farm_new(app: tauri::AppHandle, name: String, folder: String) -> Result<Status, String> {
  tauri::async_runtime::spawn_blocking(move || {
    let path = make_new(&app, &name, &folder)?;
    Ok(run_start(&app, Some(path)))
  }).await.unwrap()
}

fn make_new(app: &tauri::AppHandle, name: &str, folder: &str) -> Result<String, String> {
  let name = name.split_whitespace().collect::<Vec<_>>().join(" ");
  if name.is_empty() { return Err("Give the farm a name.".into()); }
  // the file is named after the farm, with only the letters a file name may hold everywhere
  let file: String = name.chars().map(|c| if c.is_alphanumeric() || " -_().,'".contains(c) { c } else { '-' }).collect();
  let dir = Path::new(folder);
  if !dir.is_dir() { return Err("That folder can't be found.".into()); }
  let path = dir.join(format!("{}.gpkg", file.trim())).to_string_lossy().to_string();
  if Path::new(&path).exists() || Path::new(&format!("{path}.on-server")).exists() {
    return Err(format!("A farm file named \"{}.gpkg\" is already in that folder. Open it, or choose another name.", file.trim()));
  }
  let cfg = load_config(app);
  let source = Path::new(env!("CARGO_MANIFEST_DIR")).join("..").join("..").join("engine");
  let eng = find_engine(cfg.engine.as_deref(), app.path().resource_dir().ok().as_deref(), source, cfg!(windows))?;
  let mut cmd = Command::new(&eng.python);
  cmd.args(["-X", "utf8", "-m", "farmstories", "new", &path, "--name", &name])
    .current_dir(&eng.dir)
    .env_remove("ANTHROPIC_BASE_URL")
    .env("PYTHONUTF8", "1");
  #[cfg(windows)]
  {
    use std::os::windows::process::CommandExt;
    cmd.creation_flags(0x0800_0000);   // CREATE_NO_WINDOW
  }
  let out = cmd.output().map_err(|e| format!("Could not start the new farm: {e}"))?;
  if !out.status.success() {
    let why = String::from_utf8_lossy(&out.stderr);
    let last = why.lines().rev().find(|l| !l.trim().is_empty()).unwrap_or("").to_string();
    return Err(format!("The new farm could not be made. {last}"));
  }
  Ok(path)
}

/// "Use the farm on my server": keep its address and pairing code here and open it (this computer's copy is made
/// in the background).
#[tauri::command]
pub async fn server_use(app: tauri::AppHandle, url: String, code: String) -> Status {
  tauri::async_runtime::spawn_blocking(move || {
    let mut cfg = load_config(&app);
    cfg.server = Some(ServerCfg { url: url.trim().trim_end_matches('/').to_string(), code: code.trim().to_string() });
    save_config(&app, &cfg);
    run_start(&app, Some(SERVER.to_string()))
  }).await.unwrap()
}

/// After "Send the farm to my server": the file here is the copy from before, renamed <farm>.on-server so it can't be
/// opened by mistake, and the app uses the farm on the server.
#[tauri::command]
pub async fn farm_sent(app: tauri::AppHandle, path: String) -> Status {
  tauri::async_runtime::spawn_blocking(move || {
    {
      let st = app.state::<FarmState>();
      let mut f = st.0.lock().unwrap();
      stop_child(&mut f);
      let lock = format!("{path}.on-server");
      if Path::new(&path).is_file() && !Path::new(&lock).exists() {
        if let Err(e) = std::fs::rename(&path, &lock) { f.error = Some(format!("The farm file here could not be put aside: {e}")); }
      }
    }
    run_start(&app, Some(SERVER.to_string()))
  }).await.unwrap()
}

/// Forget a farm in the recent list (the file itself is not touched).
#[tauri::command]
pub fn farm_forget(app: tauri::AppHandle, path: String) -> Vec<String> {
  let mut c = load_config(&app);
  c.recent.retain(|p| p != &path);
  save_config(&app, &c);
  c.recent
}

/// The system's own "choose a file" window, for a farm file (.gpkg), opening in Documents.
#[tauri::command]
pub async fn farm_pick(window: tauri::WebviewWindow) -> Option<String> {
  tauri::async_runtime::spawn_blocking(move || pick_farm_file(&window)).await.ok().flatten()
}

/// A folder anywhere on this computer (a drive, a cloud folder, any folder), chosen in the system's folder picker.
#[tauri::command]
pub async fn pick_folder(window: tauri::WebviewWindow, prompt: Option<String>) -> Option<String> {
  let prompt = prompt.unwrap_or_else(|| "Choose a folder".into());
  tauri::async_runtime::spawn_blocking(move || pick_any_folder(&window, &prompt)).await.ok().flatten()
}

#[cfg(target_os = "macos")]
fn pick_farm_file(_window: &tauri::WebviewWindow) -> Option<String> {
  let script = r#"POSIX path of (choose file with prompt "Choose a farm file (.gpkg)" of type {"gpkg", "org.opengeospatial.geopackage", "public.data"} default location (path to documents folder))"#;
  let out = Command::new("osascript").args(["-e", script]).output().ok()?;
  if !out.status.success() { return None; }
  let p = String::from_utf8_lossy(&out.stdout).trim().to_string();
  if p.is_empty() { None } else { Some(p) }
}

#[cfg(target_os = "macos")]
fn pick_any_folder(_window: &tauri::WebviewWindow, prompt: &str) -> Option<String> {
  let script = format!(r#"POSIX path of (choose folder with prompt "{}")"#, prompt.replace('"', "'"));
  let out = Command::new("osascript").args(["-e", &script]).output().ok()?;
  if !out.status.success() { return None; }
  let p = String::from_utf8_lossy(&out.stdout).trim().trim_end_matches('/').to_string();
  if p.is_empty() { None } else { Some(p) }
}

/// Windows (and Linux): the system's own file window, in front of the app's window.
#[cfg(not(target_os = "macos"))]
fn pick_farm_file(window: &tauri::WebviewWindow) -> Option<String> {
  let mut d = rfd::FileDialog::new()
    .set_title("Choose a farm file (.gpkg)")
    .add_filter("Farm file (GeoPackage)", &["gpkg"])
    .set_parent(window);
  if let Ok(docs) = window.path().document_dir() { d = d.set_directory(docs); }
  d.pick_file().map(|p| p.to_string_lossy().into_owned())
}

#[cfg(not(target_os = "macos"))]
fn pick_any_folder(window: &tauri::WebviewWindow, prompt: &str) -> Option<String> {
  rfd::FileDialog::new().set_title(prompt).set_parent(window).pick_folder().map(|p| p.to_string_lossy().into_owned())
}

pub fn shutdown(app: &tauri::AppHandle) {
  if let Some(st) = app.try_state::<FarmState>() {
    if let Ok(mut f) = st.0.lock() { stop_child(&mut f); }
  }
}

#[cfg(test)]
mod tests {
  use super::*;

  fn folder_with_engine() -> PathBuf {
    let d = std::env::temp_dir().join(format!("fs-engine-{}-{:?}", std::process::id(), std::thread::current().id()));
    let _ = std::fs::remove_dir_all(&d);
    std::fs::create_dir_all(d.join("farmstories")).unwrap();
    d
  }

  #[test]
  fn the_farm_on_the_server_starts_a_copy_engine() {
    let d = folder_with_engine();
    let old = d.join("farm.gpkg");
    std::fs::write(d.join("farm.gpkg.on-server"), b"").unwrap();
    let mut cfg = Config { recent: vec![SERVER.into(), old.to_string_lossy().into_owned()], ..Default::default() };
    assert!(engine_args(SERVER, &cfg, Some(Path::new("copy"))).is_err());   // no server set yet
    cfg.server = Some(ServerCfg { url: "https://farm.example:8787".into(), code: "1111-2222-3333".into() });
    let (args, env) = engine_args(SERVER, &cfg, Some(Path::new("copy"))).unwrap();
    let a = args.join(" ");
    assert!(a.contains("serve --copy copy --server https://farm.example:8787"));
    assert!(a.contains(&format!("--seed {}.on-server", old.to_string_lossy())));
    assert!(!a.contains("1111"));   // the pairing code never goes on the command line
    assert_eq!(env, vec![("FARMSTORIES_SERVER_CODE".to_string(), "1111-2222-3333".to_string())]);
    // a farm file here: the server's address goes with it, for sending the farm back
    let (args, env) = engine_args("/f/farm.gpkg", &cfg, None).unwrap();
    assert!(args.join(" ").ends_with("serve /f/farm.gpkg --port 8787"));
    assert_eq!(env.len(), 2);
  }

  #[test]
  fn each_system_keeps_the_venv_python_in_its_own_place() {
    let e = Path::new("eng");
    assert_eq!(venv_python(e, false), Path::new("eng").join(".venv").join("bin").join("python"));
    assert_eq!(venv_python(e, true), Path::new("eng").join(".venv").join("Scripts").join("python.exe"));
    assert_eq!(bundled_python(Path::new("res"), true), Path::new("res").join("engine").join("python.exe"));
  }

  #[test]
  fn the_bundled_engine_is_used_when_the_installer_put_one_there() {
    let res = folder_with_engine();
    let src = folder_with_engine().join("src");
    std::fs::create_dir_all(src.join("farmstories")).unwrap();
    // no bundled Python: the source engine, with the system's Python (no .venv there)
    let e = find_engine(None, Some(&res), src.clone(), true).unwrap();
    assert_eq!(e, Engine { python: PathBuf::from("python"), dir: src.clone() });
    assert_eq!(find_engine(None, Some(&res), src.clone(), false).unwrap().python, PathBuf::from("python3"));
    // the installer's engine\python.exe wins over the source folder
    std::fs::create_dir_all(res.join("engine")).unwrap();
    std::fs::write(res.join("engine").join("python.exe"), b"").unwrap();
    let e = find_engine(None, Some(&res), src.clone(), true).unwrap();
    assert_eq!(e, Engine { python: res.join("engine").join("python.exe"), dir: res.join("engine") });
    // a folder named in farms.json wins over both, with its own .venv
    let mine = folder_with_engine().join("mine");
    std::fs::create_dir_all(mine.join("farmstories")).unwrap();
    std::fs::create_dir_all(mine.join(".venv").join("Scripts")).unwrap();
    std::fs::write(mine.join(".venv").join("Scripts").join("python.exe"), b"").unwrap();
    let e = find_engine(mine.to_str(), Some(&res), src, true).unwrap();
    assert_eq!(e.python, mine.join(".venv").join("Scripts").join("python.exe"));
    assert!(find_engine(Some("/no/such/engine"), Some(&res), mine, true).unwrap_err().contains("wasn't found"));
  }
}
