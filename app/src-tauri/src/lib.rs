mod farm;

/// Opens the system print sheet for the window (its "Save as PDF" makes the report PDF).
/// The Mac web view ignores the page's own window.print().
#[tauri::command]
fn print_page(window: tauri::WebviewWindow) -> Result<(), String> {
  window.print().map_err(|e| e.to_string())
}

/// Saves a photo or paper in the Downloads folder and returns where it went. The window ignores the page's own
/// download links. The file comes as raw bytes, its name in the "x-name" header; a name already taken gets " 2".
#[tauri::command]
fn save_file(app: tauri::AppHandle, request: tauri::ipc::Request<'_>) -> Result<String, String> {
  use tauri::Manager;
  let bytes: std::borrow::Cow<[u8]> = match request.body() {
    tauri::ipc::InvokeBody::Raw(b) => b.as_slice().into(),
    // when the fast way in is shut the same bytes come as a list of numbers
    tauri::ipc::InvokeBody::Json(v) => serde_json::from_value::<Vec<u8>>(v.clone()).map_err(|e| e.to_string())?.into(),
  };
  let given = request.headers().get("x-name").and_then(|h| h.to_str().ok()).unwrap_or("");
  let dir = app.path().download_dir().map_err(|e| e.to_string())?;
  let path = write_new(&dir, &safe_name(&percent_decode(given)), &bytes).map_err(|e| e.to_string())?;
  Ok(path.to_string_lossy().into_owned())
}

fn percent_decode(s: &str) -> String {
  let b = s.as_bytes();
  let (mut out, mut i) = (Vec::with_capacity(b.len()), 0);
  while i < b.len() {
    let hex = if b[i] == b'%' { s.get(i + 1..i + 3).and_then(|h| u8::from_str_radix(h, 16).ok()) } else { None };
    out.push(hex.unwrap_or(b[i]));
    i += if hex.is_some() { 3 } else { 1 };
  }
  String::from_utf8_lossy(&out).into_owned()
}

/// Only a file name: no folders, no hidden files, nothing Windows refuses.
fn safe_name(name: &str) -> String {
  let s: String = name.chars().map(|c| if c.is_control() || "<>:\"/\\|?*".contains(c) { ' ' } else { c }).collect();
  let s = s.trim_start_matches(['.', ' ']).trim_end_matches(['.', ' ']);
  if s.is_empty() { "Farm picture".into() } else { s.into() }
}

/// Writes a new file and never over an old one.
fn write_new(dir: &std::path::Path, name: &str, bytes: &[u8]) -> std::io::Result<std::path::PathBuf> {
  use std::io::{ErrorKind, Write};
  let p = std::path::Path::new(name);
  let stem = p.file_stem().unwrap_or_default().to_string_lossy();
  let ext = p.extension().map(|e| format!(".{}", e.to_string_lossy())).unwrap_or_default();
  for n in 1..1000 {
    let path = dir.join(if n == 1 { name.to_string() } else { format!("{stem} {n}{ext}") });
    match std::fs::OpenOptions::new().write(true).create_new(true).open(&path) {
      Ok(mut f) => { f.write_all(bytes)?; return Ok(path) }
      Err(e) if e.kind() == ErrorKind::AlreadyExists => continue,
      Err(e) => return Err(e),
    }
  }
  Err(ErrorKind::AlreadyExists.into())
}

#[cfg(test)]
mod tests {
  use super::*;

  #[test]
  fn saved_names_stay_in_the_folder_and_never_replace_a_file() {
    assert_eq!(safe_name(&percent_decode("bill%3A%20May.jpg")), "bill  May.jpg");
    assert!(!safe_name("../../x.jpg").contains('/'));
    assert_eq!(safe_name("..."), "Farm picture");
    assert_eq!(percent_decode("%E0%B2%AC%E0%B2%BF%E0%B2%B2%E0%B3%8D.jpg"), "ಬಿಲ್.jpg");
    let dir = std::env::temp_dir().join(format!("farm-save-{}", std::process::id()));
    std::fs::create_dir_all(&dir).unwrap();
    let a = write_new(&dir, "bill.jpg", b"one").unwrap();
    let b = write_new(&dir, "bill.jpg", b"two").unwrap();
    assert_eq!((a.file_name().unwrap(), b.file_name().unwrap()), ("bill.jpg".as_ref(), "bill 2.jpg".as_ref()));
    assert_eq!(std::fs::read(a).unwrap(), b"one");
    std::fs::remove_dir_all(&dir).unwrap();
  }
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
  tauri::Builder::default()
    .plugin(tauri_plugin_opener::init())
    .setup(|app| {
      if cfg!(debug_assertions) {
        app.handle().plugin(
          tauri_plugin_log::Builder::default()
            .level(log::LevelFilter::Info)
            .build(),
        )?;
      }
      Ok(())
    })
    .manage(farm::FarmState(Default::default()))
    .invoke_handler(tauri::generate_handler![print_page, save_file, farm::farm_start, farm::farm_status, farm::farm_stop, farm::farm_pick, farm::farm_forget, farm::farm_demo, farm::farm_new, farm::farm_alone, farm::pick_folder, farm::server_use, farm::farm_sent])
    .build(tauri::generate_context!())
    .expect("error while building tauri application")
    .run(|app, ev| {
      if let tauri::RunEvent::Exit = ev { farm::shutdown(app) }   // closing the app stops the farm cleanly
    });
}
