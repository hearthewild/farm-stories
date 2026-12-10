mod farm;

/// Opens the system print sheet for the window (its "Save as PDF" makes the report PDF).
/// The Mac web view ignores the page's own window.print().
#[tauri::command]
fn print_page(window: tauri::WebviewWindow) -> Result<(), String> {
  window.print().map_err(|e| e.to_string())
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
    .invoke_handler(tauri::generate_handler![print_page, farm::farm_start, farm::farm_status, farm::farm_stop, farm::farm_pick, farm::farm_forget, farm::farm_demo, farm::farm_new, farm::farm_alone, farm::pick_folder, farm::server_use, farm::farm_sent])
    .build(tauri::generate_context!())
    .expect("error while building tauri application")
    .run(|app, ev| {
      if let tauri::RunEvent::Exit = ev { farm::shutdown(app) }   // closing the app stops the farm cleanly
    });
}
