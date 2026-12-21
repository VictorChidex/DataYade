//! The local services the desktop app needs: the DataYade API (Python) and the web UI (Next.js).
//!
//! Development shell: both run from this repository checkout on their usual ports (API 8000, web 3000), because the
//! web build has the API address built in. A service already answering on its port is reused, not started twice, and
//! only the processes this app started are stopped when it quits. Packaging Python and Node inside the installer is
//! the next desktop milestone.
use std::net::{SocketAddr, TcpStream};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::time::{Duration, Instant};

pub const API_PORT: u16 = 8000;
pub const WEB_PORT: u16 = 3000;

#[derive(Debug, Clone, PartialEq)]
pub struct Plan {
    pub name: &'static str,
    pub port: u16,
    pub program: PathBuf,
    pub args: Vec<String>,
    pub cwd: PathBuf,
}

/// Whether something accepts connections on 127.0.0.1:port.
pub fn listening(port: u16) -> bool {
    let addr = SocketAddr::from(([127, 0, 0, 1], port));
    TcpStream::connect_timeout(&addr, Duration::from_millis(300)).is_ok()
}

/// The repository root: DATAYADE_ROOT if set, else three folders above this crate (apps/desktop/src-tauri).
pub fn repo_root() -> PathBuf {
    if let Ok(r) = std::env::var("DATAYADE_ROOT") {
        if !r.trim().is_empty() {
            return PathBuf::from(r);
        }
    }
    Path::new(env!("CARGO_MANIFEST_DIR")).join("..").join("..").join("..")
}

fn python_in(venv: &Path) -> PathBuf {
    if cfg!(windows) {
        venv.join("Scripts").join("python.exe")
    } else {
        venv.join("bin").join("python")
    }
}

/// How to start each service from the checkout at `root`.
pub fn plans(root: &Path) -> Vec<Plan> {
    let api = root.join("apps").join("api");
    let web = root.join("apps").join("web");
    vec![
        Plan {
            name: "API",
            port: API_PORT,
            program: python_in(&api.join(".venv")),
            args: ["-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", &API_PORT.to_string()]
                .iter().map(|s| s.to_string()).collect(),
            cwd: api,
        },
        Plan {
            name: "web app",
            port: WEB_PORT,
            program: PathBuf::from(if cfg!(windows) { "node.exe" } else { "node" }),
            args: vec![
                web.join("node_modules").join("next").join("dist").join("bin").join("next").to_string_lossy().into_owned(),
                "start".into(), "-p".into(), WEB_PORT.to_string(),
            ],
            cwd: web,
        },
    ]
}

/// What is missing before `plan` can start, in words a person can act on. None when it looks ready.
pub fn missing(plan: &Plan) -> Option<String> {
    if plan.name == "API" && !plan.program.exists() {
        return Some(format!(
            "The API's Python environment was not found at {}.\nSet it up as described in docs/LOCAL_DEVELOPMENT.md.",
            plan.program.display()
        ));
    }
    if plan.name == "web app" {
        if !Path::new(&plan.args[0]).exists() {
            return Some(format!("The web app's packages are not installed.\nRun `npm install` in {}.", plan.cwd.display()));
        }
        if !plan.cwd.join(".next").join("BUILD_ID").exists() {
            return Some(format!("The web app has not been built.\nRun `npx next build` in {}.", plan.cwd.display()));
        }
    }
    None
}

/// Start the service unless something already answers on its port. Returns the child if this call started one.
pub fn start(plan: &Plan) -> Result<Option<Child>, String> {
    if listening(plan.port) {
        return Ok(None);
    }
    if let Some(why) = missing(plan) {
        return Err(why);
    }
    let mut cmd = Command::new(&plan.program);
    cmd.args(&plan.args).current_dir(&plan.cwd).stdin(Stdio::null()).stdout(Stdio::null()).stderr(Stdio::null());
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        cmd.creation_flags(0x0800_0000); // CREATE_NO_WINDOW: no console window behind the app
    }
    cmd.spawn().map(Some).map_err(|e| format!("Could not start the {}: {e}", plan.name))
}

/// Whether an HTTP GET of `path` on 127.0.0.1:port gets a real answer (status 2xx, 3xx or 4xx). A port that is
/// open but not yet serving pages (a web server still starting) does not count.
pub fn http_ready(port: u16, path: &str) -> bool {
    use std::io::{Read, Write};
    let addr = SocketAddr::from(([127, 0, 0, 1], port));
    let Ok(mut s) = TcpStream::connect_timeout(&addr, Duration::from_millis(500)) else { return false };
    let _ = s.set_read_timeout(Some(Duration::from_secs(5)));
    let req = format!("GET {path} HTTP/1.1\r\nHost: localhost:{port}\r\nConnection: close\r\n\r\n");
    if s.write_all(req.as_bytes()).is_err() {
        return false;
    }
    let mut head = [0u8; 16];
    let mut got = 0;
    while got < head.len() {
        match s.read(&mut head[got..]) {
            Ok(0) | Err(_) => break,
            Ok(n) => got += n,
        }
    }
    let line = String::from_utf8_lossy(&head[..got]);
    line.starts_with("HTTP/1.") && matches!(line.as_bytes().get(9), Some(b'2' | b'3' | b'4'))
}

/// The address checked to decide a service is ready.
pub fn ready_path(plan: &Plan) -> &'static str {
    if plan.name == "API" { "/api/v1/health" } else { "/" }
}

#[cfg(test)]
fn wait_ready(port: u16, child: &mut Option<Child>, limit: Duration) -> Result<(), String> {
    wait_ready_at(port, "/", child, limit)
}

/// Wait until the service answers HTTP requests at `path`, or the time runs out, or `child` exits early.
pub fn wait_ready_at(port: u16, path: &str, child: &mut Option<Child>, limit: Duration) -> Result<(), String> {
    let end = Instant::now() + limit;
    while Instant::now() < end {
        if http_ready(port, path) {
            return Ok(());
        }
        if let Some(c) = child.as_mut() {
            if let Ok(Some(status)) = c.try_wait() {
                return Err(format!("stopped during start-up ({status})"));
            }
        }
        std::thread::sleep(Duration::from_millis(250));
    }
    Err(format!("did not answer on port {port} within {} s", limit.as_secs()))
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::net::TcpListener;

    #[test]
    fn plans_point_into_the_checkout() {
        let root = Path::new("C:/repo");
        let p = plans(root);
        assert_eq!(p[0].port, 8000);
        assert!(p[0].cwd.ends_with("apps/api") || p[0].cwd.ends_with("apps\\api"));
        assert!(p[0].args.windows(2).any(|w| w[0] == "--host" && w[1] == "127.0.0.1"), "API listens on this computer only");
        assert_eq!(p[1].port, 3000);
        assert!(p[1].args[0].contains("next"));
        assert_eq!(&p[1].args[1..], ["start", "-p", "3000"]);
    }

    #[test]
    fn missing_pieces_are_explained() {
        let p = plans(Path::new("C:/no/such/repo"));
        assert!(missing(&p[0]).unwrap().contains("Python environment"));
        assert!(missing(&p[1]).unwrap().contains("npm install"));
    }

    #[test]
    fn a_service_already_running_is_reused() {
        let l = TcpListener::bind("127.0.0.1:0").unwrap();
        let port = l.local_addr().unwrap().port();
        assert!(listening(port));
        let mut p = plans(Path::new("C:/no/such/repo")).remove(0);
        p.port = port;
        assert!(matches!(start(&p), Ok(None)), "nothing is started when the port already answers");
        drop(l);
        assert!(!listening(port));
        assert!(start(&p).is_err(), "and with nothing running, a missing setup is reported, not started");
    }

    #[test]
    fn ready_means_a_real_http_answer() {
        use std::io::{Read, Write};
        let l = TcpListener::bind("127.0.0.1:0").unwrap();
        let port = l.local_addr().unwrap().port();
        let t = std::thread::spawn(move || {
            let (mut c, _) = l.accept().unwrap();   // first: accepts and closes without answering (still starting)
            drop(c);
            let (mut c2, _) = l.accept().unwrap();
            let mut buf = [0u8; 256];
            let _ = c2.read(&mut buf);
            c2.write_all(b"HTTP/1.1 307 Temporary Redirect\r\nLocation: /dashboard\r\n\r\n").unwrap();
            c = c2;
            drop(c);
        });
        assert!(!http_ready(port, "/"), "open port, no answer: not ready");
        assert!(http_ready(port, "/"), "a redirect is a real answer");
        t.join().unwrap();
        assert_eq!(ready_path(&plans(Path::new("C:/r"))[0]), "/api/v1/health");
    }

    #[test]
    fn waiting_gives_up_with_a_reason() {
        let l = TcpListener::bind("127.0.0.1:0").unwrap();
        let port = l.local_addr().unwrap().port();
        drop(l);
        let err = wait_ready(port, &mut None, Duration::from_millis(400)).unwrap_err();
        assert!(err.contains("did not answer"));
    }

    #[test]
    fn the_repo_root_holds_the_apps() {
        assert!(repo_root().join("apps").join("api").exists());
    }
}
