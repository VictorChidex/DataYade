//! Native commands the DataYade screens can call through `lib/native.ts`. Kept small on purpose: each command is
//! something the web cannot do as well, and each is allowed only for the local web app (capabilities/local-web.json).
use serde::Serialize;
use tauri::AppHandle;
use tauri_plugin_notification::NotificationExt;

pub const TITLE_MAX: usize = 80;
pub const BODY_MAX: usize = 240;

/// Cut `s` to at most `max` characters (not bytes), trimmed, with an ellipsis when cut.
pub fn clip(s: &str, max: usize) -> String {
    let t = s.trim();
    if t.chars().count() <= max {
        return t.to_string();
    }
    let mut out: String = t.chars().take(max.saturating_sub(1)).collect();
    out = out.trim_end().to_string();
    out.push('…');
    out
}

#[derive(Serialize)]
pub struct Info {
    pub app: &'static str,
    pub version: &'static str,
    pub platform: &'static str,
}

/// What the screens use to tell they run inside the desktop app.
#[tauri::command]
pub fn desktop_info() -> Info {
    Info { app: "DataYade", version: env!("CARGO_PKG_VERSION"), platform: std::env::consts::OS }
}

/// Show a system notification (Windows: the notification centre).
#[tauri::command]
pub fn notify(app: AppHandle, title: String, body: String) -> Result<(), String> {
    let title = clip(&title, TITLE_MAX);
    if title.is_empty() {
        return Err("A notification needs a title".into());
    }
    app.notification()
        .builder()
        .title(title)
        .body(clip(&body, BODY_MAX))
        .show()
        .map_err(|e| format!("Could not show the notification: {e}"))
}

/// Development self-test (DATAYADE_SELFTEST=1): run in the loaded page, exactly as the editor would call notify.
/// It reports by opening /dashboard?selftest=<outcome>, which `selftest_outcome` reads from the page-load event, so the
/// report does not depend on the command channel it is testing.
pub const SELFTEST_JS: &str = r#"(() => {
  const done = r => { location.href = '/dashboard?selftest=' + encodeURIComponent(r); };
  const t = window.__TAURI_INTERNALS__;
  if (!t || typeof t.invoke !== 'function') return done('no command channel in the page');
  t.invoke('desktop_info')
    .then(i => t.invoke('notify', { title: 'DataYade self-test', body: 'Notifications work in the ' + i.platform + ' desktop app.' }))
    .then(() => done('notify ok'), e => done('notify failed: ' + e));
})()"#;

/// The self-test outcome carried in a page address, if any.
pub fn selftest_outcome(url: &tauri::Url) -> Option<String> {
    url.query_pairs().find(|(k, _)| k == "selftest").map(|(_, v)| clip(&v, 400))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn clipping_keeps_whole_characters() {
        assert_eq!(clip("  Export finished  ", 80), "Export finished");
        assert_eq!(clip("abcdef", 4), "abc…");
        assert_eq!(clip("ééééé", 3), "éé…", "counts characters, never splits one");
        assert_eq!(clip("", 5), "");
    }

    #[test]
    fn selftest_outcome_is_read_from_the_address() {
        let u: tauri::Url = "http://localhost:3000/dashboard?selftest=notify%20ok".parse().unwrap();
        assert_eq!(selftest_outcome(&u).as_deref(), Some("notify ok"));
        let plain: tauri::Url = "http://localhost:3000/dashboard".parse().unwrap();
        assert_eq!(selftest_outcome(&plain), None);
    }

    #[test]
    fn info_names_the_app() {
        let i = desktop_info();
        assert_eq!(i.app, "DataYade");
        assert!(!i.version.is_empty() && !i.platform.is_empty());
    }
}
