use std::fs::{self, File, OpenOptions};
use std::io::Write;
use std::os::unix::fs::OpenOptionsExt;
use std::os::unix::io::AsRawFd;
use std::path::{Path, PathBuf};
use std::sync::mpsc;

use callosum_research_desktop::server::{start_loopback_server, RunningServer};
use callosum_research_desktop::util::{atomic_write, ensure_private_dir, now_iso, AppError, AppResult};
use serde_json::json;

struct CliArgs {
    serve_only: bool,
    open_browser: bool,
    port: Option<u16>,
    data_dir: PathBuf,
}

fn default_data_dir() -> PathBuf {
    if let Ok(home) = std::env::var("HOME") {
        if !home.trim().is_empty() {
            return PathBuf::from(home)
                .join("Library")
                .join("Application Support")
                .join("Callosum Research");
        }
    }
    std::env::temp_dir().join("callosum-research-desktop")
}

fn print_usage() {
    println!(
        "Callosum · Research Desktop v{}\n\
         Standalone native macOS workbench & multi-core Rust compute engine.\n\n\
         USAGE:\n\
           callosum-research-desktop [OPTIONS]\n\n\
         OPTIONS:\n\
           --serve, --no-window   Run hardened 127.0.0.1 loopback server without opening NSWindow\n\
           --port <PORT>          Bind a specific 127.0.0.1 loopback port\n\
           --data-dir <DIR>       Override 0700 workspace directory\n\
           --open-browser         In --serve mode, open the local URL in the default browser\n\
           -v, --version          Print version and exit\n\
           -h, --help             Print help and exit",
        env!("CARGO_PKG_VERSION")
    );
}

fn parse_args() -> Result<Option<CliArgs>, String> {
    let mut serve_only = false;
    let mut open_browser = false;
    let mut port: Option<u16> = None;
    let mut data_dir = default_data_dir();

    let mut it = std::env::args().skip(1);
    while let Some(arg) = it.next() {
        match arg.as_str() {
            "--serve" | "--no-window" => serve_only = true,
            "--open-browser" => open_browser = true,
            "--port" => {
                let raw = it.next().ok_or_else(|| "Missing port value after --port.".to_string())?;
                let p = raw
                    .parse::<u16>()
                    .map_err(|_| format!("Invalid --port number: {}", raw))?;
                port = Some(p);
            }
            "--data-dir" => {
                let raw = it
                    .next()
                    .ok_or_else(|| "Missing path after --data-dir.".to_string())?;
                data_dir = PathBuf::from(raw);
            }
            "-v" | "--version" => {
                println!("callosum-research-desktop {}", env!("CARGO_PKG_VERSION"));
                return Ok(None);
            }
            "-h" | "--help" => {
                print_usage();
                return Ok(None);
            }
            // macOS Finder sometimes passes -psn_0_... when launching .app bundles
            s if s.starts_with("-psn_") => {}
            other => {
                return Err(format!("Unknown option: {}. Pass --help for usage.", other));
            }
        }
    }

    Ok(Some(CliArgs {
        serve_only,
        open_browser,
        port,
        data_dir,
    }))
}

struct WorkspaceLock {
    _file: File,
    session_file: PathBuf,
}

impl WorkspaceLock {
    fn acquire(data_dir: &Path) -> AppResult<Self> {
        ensure_private_dir(data_dir)?;
        let lock_path = data_dir.join(".desktop.lock");
        let file = OpenOptions::new()
            .read(true)
            .write(true)
            .create(true)
            .mode(0o600)
            .open(&lock_path)?;
        let rc = unsafe { libc::flock(file.as_raw_fd(), libc::LOCK_EX | libc::LOCK_NB) };
        if rc != 0 {
            return Err(AppError::input(format!(
                "Another Callosum · Research Desktop instance is already using workspace {}.",
                data_dir.display()
            )));
        }
        Ok(Self {
            _file: file,
            session_file: data_dir.join(".launcher-session.json"),
        })
    }

    fn write_session_meta(&self, running: &RunningServer) -> AppResult<()> {
        let meta = json!({
            "pid": std::process::id(),
            "port": running.port,
            "url": running.url,
            "started_at": now_iso(),
            "version": env!("CARGO_PKG_VERSION"),
        });
        let mut s = serde_json::to_string_pretty(&meta)?;
        s.push('\n');
        atomic_write(&self.session_file, s.as_bytes())
    }
}

impl Drop for WorkspaceLock {
    fn drop(&mut self) {
        let _ = fs::remove_file(&self.session_file);
    }
}

fn run_headless(args: CliArgs, lock: WorkspaceLock) -> AppResult<()> {
    let rt = tokio::runtime::Builder::new_multi_thread()
        .enable_all()
        .build()
        .map_err(|e| AppError::internal(format!("Failed to initialize Tokio runtime: {}", e)))?;

    rt.block_on(async move {
        let (running, _handle) = start_loopback_server(&args.data_dir, args.port).await?;
        lock.write_session_meta(&running)?;
        if args.open_browser {
            let _ = std::process::Command::new("/usr/bin/open")
                .arg(&running.url)
                .status();
        }
        let banner = json!({
            "ready": true,
            "mode": "serve",
            "url": running.url,
            "port": running.port,
            "workspace": args.data_dir.to_string_lossy(),
            "pid": std::process::id(),
        });
        println!("{}", serde_json::to_string(&banner)?);
        let _ = std::io::stdout().flush();

        // Wait cleanly for Ctrl-C / SIGINT
        let (tx, rx) = tokio::sync::oneshot::channel::<()>();
        let _ = tx; // Keep alive until process signal or channel close
        // Use standard signal polling via unix signal stream
        #[cfg(unix)]
        {
            use tokio::signal::unix::{signal, SignalKind};
            let mut sigint = signal(SignalKind::interrupt())
                .map_err(|e| AppError::internal(format!("SIGINT handler failed: {}", e)))?;
            let mut sigterm = signal(SignalKind::terminate())
                .map_err(|e| AppError::internal(format!("SIGTERM handler failed: {}", e)))?;
            tokio::select! {
                _ = sigint.recv() => {},
                _ = sigterm.recv() => {},
                _ = rx => {},
            }
        }
        Ok(())
    })
}

#[cfg(target_os = "macos")]
#[allow(deprecated, unexpected_cfgs)]
fn install_macos_menu_bar() {
    use cocoa::appkit::{NSApp, NSApplication, NSEventModifierFlags, NSMenu, NSMenuItem};
    use cocoa::base::{id, nil};
    use cocoa::foundation::{NSAutoreleasePool, NSString};
    use objc::{msg_send, sel, sel_impl};

    unsafe fn add_item(
        menu: id,
        title: &str,
        action: objc::runtime::Sel,
        key: &str,
        mask: Option<NSEventModifierFlags>,
    ) {
        let t = NSString::alloc(nil).init_str(title).autorelease();
        let k = NSString::alloc(nil).init_str(key).autorelease();
        let item = NSMenuItem::alloc(nil)
            .initWithTitle_action_keyEquivalent_(t, action, k)
            .autorelease();
        if let Some(m) = mask {
            item.setKeyEquivalentModifierMask_(m);
        }
        menu.addItem_(item);
    }

    unsafe {
        let pool = NSAutoreleasePool::new(nil);
        let app = NSApp();
        let menubar = NSMenu::new(nil).autorelease();

        // 1. Application menu
        let app_menu_item = NSMenuItem::new(nil).autorelease();
        let app_menu = NSMenu::new(nil).autorelease();
        let app_title = NSString::alloc(nil).init_str("Callosum · Research").autorelease();
        let _: () = msg_send![app_menu, setTitle: app_title];
        add_item(
            app_menu,
            "Hide Callosum · Research",
            sel!(hide:),
            "h",
            Some(NSEventModifierFlags::NSCommandKeyMask),
        );
        add_item(
            app_menu,
            "Hide Others",
            sel!(hideOtherApplications:),
            "h",
            Some(
                NSEventModifierFlags::NSCommandKeyMask
                    | NSEventModifierFlags::NSAlternateKeyMask,
            ),
        );
        add_item(
            app_menu,
            "Show All",
            sel!(unhideAllApplications:),
            "",
            Some(NSEventModifierFlags::empty()),
        );
        app_menu.addItem_(NSMenuItem::separatorItem(nil));
        add_item(
            app_menu,
            "Quit Callosum · Research",
            sel!(terminate:),
            "q",
            Some(NSEventModifierFlags::NSCommandKeyMask),
        );
        app_menu_item.setSubmenu_(app_menu);
        menubar.addItem_(app_menu_item);

        // 2. Edit menu (enables Cmd+C/V/X/A/Z/Shift+Cmd+Z inside WKWebView)
        let edit_menu_item = NSMenuItem::new(nil).autorelease();
        let edit_menu = NSMenu::new(nil).autorelease();
        let edit_title = NSString::alloc(nil).init_str("Edit").autorelease();
        let _: () = msg_send![edit_menu, setTitle: edit_title];
        add_item(
            edit_menu,
            "Undo",
            sel!(undo:),
            "z",
            Some(NSEventModifierFlags::NSCommandKeyMask),
        );
        add_item(
            edit_menu,
            "Redo",
            sel!(redo:),
            "z",
            Some(
                NSEventModifierFlags::NSCommandKeyMask
                    | NSEventModifierFlags::NSShiftKeyMask,
            ),
        );
        edit_menu.addItem_(NSMenuItem::separatorItem(nil));
        add_item(
            edit_menu,
            "Cut",
            sel!(cut:),
            "x",
            Some(NSEventModifierFlags::NSCommandKeyMask),
        );
        add_item(
            edit_menu,
            "Copy",
            sel!(copy:),
            "c",
            Some(NSEventModifierFlags::NSCommandKeyMask),
        );
        add_item(
            edit_menu,
            "Paste",
            sel!(paste:),
            "v",
            Some(NSEventModifierFlags::NSCommandKeyMask),
        );
        add_item(
            edit_menu,
            "Select All",
            sel!(selectAll:),
            "a",
            Some(NSEventModifierFlags::NSCommandKeyMask),
        );
        edit_menu_item.setSubmenu_(edit_menu);
        menubar.addItem_(edit_menu_item);

        // 3. Window menu (Cmd+M minimize, Cmd+W close)
        let win_menu_item = NSMenuItem::new(nil).autorelease();
        let win_menu = NSMenu::new(nil).autorelease();
        let win_title = NSString::alloc(nil).init_str("Window").autorelease();
        let _: () = msg_send![win_menu, setTitle: win_title];
        add_item(
            win_menu,
            "Minimize",
            sel!(performMiniaturize:),
            "m",
            Some(NSEventModifierFlags::NSCommandKeyMask),
        );
        add_item(
            win_menu,
            "Close Window",
            sel!(performClose:),
            "w",
            Some(NSEventModifierFlags::NSCommandKeyMask),
        );
        win_menu_item.setSubmenu_(win_menu);
        menubar.addItem_(win_menu_item);

        app.setMainMenu_(menubar);
        let _: () = msg_send![app, setWindowsMenu: win_menu];
        let _: () = msg_send![pool, drain];
    }
}

fn run_native_window(args: CliArgs, lock: WorkspaceLock) -> AppResult<()> {
    use tao::dpi::LogicalSize;
    use tao::event::{Event, StartCause, WindowEvent};
    use tao::event_loop::{ControlFlow, EventLoop};
    use tao::window::{Theme, WindowBuilder};
    use wry::WebViewBuilder;

    let (ready_tx, ready_rx) = mpsc::channel::<AppResult<RunningServer>>();
    let (shutdown_tx, shutdown_rx) = tokio::sync::oneshot::channel::<()>();
    let ws_dir = args.data_dir.clone();
    let pref_port = args.port;

    std::thread::spawn(move || {
        let rt = match tokio::runtime::Builder::new_multi_thread()
            .enable_all()
            .build()
        {
            Ok(r) => r,
            Err(e) => {
                let _ = ready_tx.send(Err(AppError::internal(format!(
                    "Tokio runtime error: {}",
                    e
                ))));
                return;
            }
        };
        rt.block_on(async move {
            match start_loopback_server(&ws_dir, pref_port).await {
                Ok((running, _handle)) => {
                    let _ = ready_tx.send(Ok(running));
                    let _ = shutdown_rx.await;
                }
                Err(e) => {
                    let _ = ready_tx.send(Err(e));
                }
            }
        });
    });

    let running = ready_rx
        .recv()
        .map_err(|e| AppError::internal(format!("Server startup channel closed: {}", e)))??;
    lock.write_session_meta(&running)?;

    let event_loop = EventLoop::new();
    let window = WindowBuilder::new()
        .with_title("Callosum · Research")
        .with_inner_size(LogicalSize::new(1440.0, 900.0))
        .with_min_inner_size(LogicalSize::new(900.0, 620.0))
        .with_theme(Some(Theme::Dark))
        .build(&event_loop)
        .map_err(|e| AppError::internal(format!("Cannot create macOS window: {}", e)))?;

    let allow_ip = format!("http://127.0.0.1:{}/", running.port);
    let allow_lh = format!("http://localhost:{}/", running.port);

    let _webview = WebViewBuilder::new()
        .with_background_color((16, 21, 37, 255))
        .with_initialization_script("window.__CALLOSUM_NATIVE_WINDOW__ = true;")
        .with_url(&running.url)
        .with_navigation_handler(move |uri: String| {
            uri.starts_with(&allow_ip)
                || uri.starts_with(&allow_lh)
                || uri.starts_with("blob:")
                || uri == "about:blank"
        })
        .with_new_window_req_handler(|_| false)
        .build(&window)
        .map_err(|e| AppError::internal(format!("Cannot create macOS WKWebView: {}", e)))?;

    let mut shutdown_opt = Some(shutdown_tx);
    let mut lock_opt = Some(lock);

    event_loop.run(move |event, _, control_flow| {
        *control_flow = ControlFlow::Wait;
        match event {
            Event::NewEvents(StartCause::Init) => {
                #[cfg(target_os = "macos")]
                install_macos_menu_bar();
            }
            Event::WindowEvent {
                event: WindowEvent::CloseRequested,
                ..
            } => {
                if let Some(tx) = shutdown_opt.take() {
                    let _ = tx.send(());
                }
                let _ = lock_opt.take();
                *control_flow = ControlFlow::Exit;
            }
            Event::LoopDestroyed => {
                if let Some(tx) = shutdown_opt.take() {
                    let _ = tx.send(());
                }
                let _ = lock_opt.take();
            }
            _ => {}
        }
    });
}

fn main() {
    let parsed = match parse_args() {
        Ok(Some(a)) => a,
        Ok(None) => return,
        Err(msg) => {
            eprintln!("STOP: {}", msg);
            std::process::exit(2);
        }
    };

    let lock = match WorkspaceLock::acquire(&parsed.data_dir) {
        Ok(l) => l,
        Err(e) => {
            eprintln!("STOP: {}", e.message());
            std::process::exit(1);
        }
    };

    let result = if parsed.serve_only {
        run_headless(parsed, lock)
    } else {
        run_native_window(parsed, lock)
    };

    if let Err(e) = result {
        eprintln!("STOP: {}", e.message());
        std::process::exit(1);
    }
}
