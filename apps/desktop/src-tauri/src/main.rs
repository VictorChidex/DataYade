// DataYade desktop (Windows first). Opens a native window, starts the local API and web app (or reuses them if they
// are already running), then shows DataYade. On quit it stops only the processes it started.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod services;

use std::process::Child;
use std::sync::Mutex;
use std::time::Duration;

use tauri::{Manager, RunEvent, Url};

struct Started(Mutex<Vec<Child>>);

fn show_status(win: &tauri::WebviewWindow, text: &str, error: bool) {
    let js = format!(
        "(()=>{{const s=document.getElementById('s'); if(s){{s.textContent={}; s.className={};}}}})()",
        serde_json_string(text),
        if error { "'err'" } else { "''" }
    );
    let _ = win.eval(&js);
}

/// A JavaScript string literal for `s` (quotes, backslashes and line breaks escaped).
fn serde_json_string(s: &str) -> String {
    let mut out = String::from("\"");
    for ch in s.chars() {
        match ch {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\r' => {}
            c if (c as u32) < 0x20 => out.push_str(&format!("\\u{:04x}", c as u32)),
            c => out.push(c),
        }
    }
    out.push('"');
    out
}

fn main() {
    tauri::Builder::default()
        .manage(Started(Mutex::new(Vec::new())))
        .setup(|app| {
            let handle = app.handle().clone();
            std::thread::spawn(move || {
                let win = match handle.get_webview_window("main") {
                    Some(w) => w,
                    None => return,
                };
                std::thread::sleep(Duration::from_millis(300)); // let the start-up page load
                let root = services::repo_root();
                for plan in services::plans(&root) {
                    show_status(&win, &format!("Starting the {}…", plan.name), false);
                    let mut child = match services::start(&plan) {
                        Ok(c) => c,
                        Err(why) => return show_status(&win, &why, true),
                    };
                    let ready = services::wait_ready(plan.port, &mut child, Duration::from_secs(90));
                    if let Some(c) = child {
                        handle.state::<Started>().0.lock().unwrap().push(c);
                    }
                    if let Err(why) = ready {
                        return show_status(&win, &format!("The {} {why}.", plan.name), true);
                    }
                }
                let url: Url = format!("http://localhost:{}/dashboard", services::WEB_PORT).parse().unwrap();
                if let Err(e) = win.navigate(url) {
                    show_status(&win, &format!("Could not open DataYade: {e}"), true);
                }
            });
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("error while building the DataYade desktop app")
        .run(|app, event| {
            if let RunEvent::Exit = event {
                for mut c in app.state::<Started>().0.lock().unwrap().drain(..) {
                    let _ = c.kill();
                    let _ = c.wait();
                }
            }
        });
}

#[cfg(test)]
mod tests {
    #[test]
    fn status_text_is_escaped_for_javascript() {
        assert_eq!(super::serde_json_string("a \"b\"\\\nc"), "\"a \\\"b\\\"\\\\\\nc\"");
    }
}
