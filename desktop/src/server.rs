use std::net::SocketAddr;
use std::path::Path;
use std::sync::Arc;

use axum::body::Body;
use axum::extract::{DefaultBodyLimit, Path as AxumPath, Request, State};
use axum::http::{header, HeaderMap, HeaderValue, StatusCode};
use axum::middleware::{self, Next};
use axum::response::{IntoResponse, Response};
use axum::routing::{get, post};
use axum::{Json, Router};
use serde_json::{json, Value};
use subtle::ConstantTimeEq;
use tokio::net::TcpListener;

use crate::studio::DesktopStudio;
use crate::util::{token_hex32, AppError, AppResult};

const RAW_INDEX_HTML: &str = include_str!("../../research_app/page/index.html");
const DESKTOP_BRIDGE_JS: &str = include_str!("desktop_bridge.js");
const DESKTOP_UI_JS: &str = include_str!("desktop_ui.js");
const APP_CSS: &str = include_str!("../../research_app/page/app.css");
const APP_JS: &str = include_str!("../../research_app/page/app.js");
const GRAPH_VIEW_JS: &str = include_str!("../../research_app/page/graph_view.js");
const TOPOLOGY_VIEW_JS: &str = include_str!("../../research_app/page/topology_view.js");
const AUDIT_VIEW_JS: &str = include_str!("../../research_app/page/audit_view.js");
const BLIND_VIEW_JS: &str = include_str!("../../research_app/page/blind_view.js");
const VAULTS_VIEW_JS: &str = include_str!("../../research_app/page/vaults_view.js");
const STUDIES_VIEW_JS: &str = include_str!("../../research_app/page/studies_view.js");
const LIFECYCLE_VIEW_JS: &str = include_str!("../../research_app/page/lifecycle_view.js");
const ICON_SVG: &str = include_str!("../../research_app/page/icon.svg");

const DESKTOP_LICENSES: &str = "Callosum · Research Desktop (Native Rust + macOS WebKit Edition)\n\
Copyright (c) 2026 Patrick Iben · MIT License\n\n\
Compute & Storage Engine:\n\
- Pure Rust native multi-core engine (rayon, axum, tokio, sha2, serde_json, unicode-normalization, num-bigint)\n\
- Native macOS window & WebView shell (tao, wry / Apple WKWebView)\n\
- Zero telemetry, zero outbound cloud calls, 0700 private local workspace.";

const CSP_POLICY: &str = "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; connect-src 'self'; font-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'";

pub struct ServerState {
    pub studio: Arc<DesktopStudio>,
    pub token: String,
    pub port: u16,
    pub index_html: String,
}

pub struct RunningServer {
    pub port: u16,
    pub token: String,
    pub url: String,
    pub studio: Arc<DesktopStudio>,
}

fn build_desktop_index_html() -> String {
    let mut html = RAW_INDEX_HTML.replace(
        "<script defer src=\"/app.js\"></script>",
        "<script defer src=\"/desktop_bridge.js\"></script>\n    <script defer src=\"/app.js\"></script>",
    );
    html = html.replace(
        "<script defer src=\"/lifecycle_view.js\"></script>",
        "<script defer src=\"/lifecycle_view.js\"></script>\n    <script defer src=\"/desktop_ui.js\"></script>",
    );
    html = html.replace(
        "Initializing local WebAssembly runtime…",
        "Connecting to native Rust compute engine…",
    );
    html = html.replace(
        "Enable JavaScript and WebAssembly to run Callosum · Research.",
        "Enable JavaScript to run Callosum · Research Desktop.",
    );
    let lic_tag = format!(
        "    <script type=\"text/plain\" id=\"licenses\" hidden>{}</script>\n  </body>",
        DESKTOP_LICENSES
    );
    html = html.replace("  </body>", &lic_tag);
    html
}

fn constant_time_str_eq(a: &str, b: &str) -> bool {
    let ab = a.as_bytes();
    let bb = b.as_bytes();
    ab.len() == bb.len() && bool::from(ab.ct_eq(bb))
}

fn apply_security_headers(headers: &mut HeaderMap) {
    headers.insert(
        header::HeaderName::from_static("content-security-policy"),
        HeaderValue::from_static(CSP_POLICY),
    );
    headers.insert(
        header::CACHE_CONTROL,
        HeaderValue::from_static("no-store, max-age=0"),
    );
    headers.insert(
        header::HeaderName::from_static("x-content-type-options"),
        HeaderValue::from_static("nosniff"),
    );
    headers.insert(
        header::HeaderName::from_static("x-frame-options"),
        HeaderValue::from_static("DENY"),
    );
    headers.insert(
        header::HeaderName::from_static("referrer-policy"),
        HeaderValue::from_static("no-referrer"),
    );
}

fn forbidden_json(msg: &str) -> Response {
    let mut resp = (StatusCode::FORBIDDEN, Json(json!({"error": msg}))).into_response();
    apply_security_headers(resp.headers_mut());
    resp
}

async fn loopback_guard(
    State(st): State<Arc<ServerState>>,
    req: Request,
    next: Next,
) -> Response {
    let headers = req.headers();
    let expected_host_ip = format!("127.0.0.1:{}", st.port);
    let expected_host_lh = format!("localhost:{}", st.port);

    let host = headers
        .get(header::HOST)
        .and_then(|v| v.to_str().ok())
        .unwrap_or("")
        .to_ascii_lowercase();
    if host != expected_host_ip && host != expected_host_lh {
        return forbidden_json("Blocked: non-loopback Host header.");
    }

    if let Some(origin_val) = headers.get(header::ORIGIN) {
        let origin = origin_val.to_str().unwrap_or("").to_ascii_lowercase();
        let exp_o1 = format!("http://{}", expected_host_ip);
        let exp_o2 = format!("http://{}", expected_host_lh);
        if origin != exp_o1 && origin != exp_o2 {
            return forbidden_json("Blocked: cross-origin request rejected.");
        }
    }

    if let Some(sfs_val) = headers.get("sec-fetch-site") {
        let sfs = sfs_val.to_str().unwrap_or("");
        if sfs != "same-origin" && sfs != "none" {
            return forbidden_json("Blocked: cross-site Sec-Fetch-Site rejected.");
        }
    }

    let mut resp = next.run(req).await;
    apply_security_headers(resp.headers_mut());
    resp
}

async fn get_session(State(st): State<Arc<ServerState>>, headers: HeaderMap) -> Response {
    let marker = headers
        .get("x-callosum-session")
        .and_then(|v| v.to_str().ok())
        .unwrap_or("");
    if marker != "page" {
        return forbidden_json("Blocked: missing same-origin session handshake header.");
    }
    (
        StatusCode::OK,
        Json(json!({
            "token": st.token,
            "desktop": true,
        })),
    )
        .into_response()
}

async fn post_rpc(
    State(st): State<Arc<ServerState>>,
    AxumPath(op): AxumPath<String>,
    headers: HeaderMap,
    body: axum::body::Bytes,
) -> Response {
    let supplied = headers
        .get("x-callosum-token")
        .and_then(|v| v.to_str().ok())
        .unwrap_or("");
    if !constant_time_str_eq(supplied, &st.token) {
        return forbidden_json("Blocked: invalid or missing X-Callosum-Token.");
    }
    let payload: Value = if body.is_empty() {
        json!({})
    } else {
        let ct = headers
            .get(header::CONTENT_TYPE)
            .and_then(|v| v.to_str().ok())
            .unwrap_or("")
            .trim()
            .to_ascii_lowercase();
        let ct_ok = ct == "application/json" || ct.starts_with("application/json;");
        if !ct_ok {
            return (
                StatusCode::UNSUPPORTED_MEDIA_TYPE,
                Json(json!({"error": "Blocked: Content-Type must be application/json."})),
            )
                .into_response();
        }
        match serde_json::from_slice(&body) {
            Ok(v) => v,
            Err(e) => {
                return (
                    StatusCode::BAD_REQUEST,
                    Json(json!({"error": format!("Invalid JSON request body: {}", e)})),
                )
                    .into_response();
            }
        }
    };

    let studio = Arc::clone(&st.studio);
    let op_owned = op.clone();
    let res = tokio::task::spawn_blocking(move || studio.dispatch(&op_owned, &payload)).await;
    match res {
        Ok(Ok(val)) => (StatusCode::OK, Json(val)).into_response(),
        Ok(Err(AppError::Input(msg))) => {
            (StatusCode::BAD_REQUEST, Json(json!({"error": msg}))).into_response()
        }
        Ok(Err(AppError::Forbidden(msg))) => {
            (StatusCode::FORBIDDEN, Json(json!({"error": msg}))).into_response()
        }
        Ok(Err(AppError::Internal(msg))) => (
            StatusCode::INTERNAL_SERVER_ERROR,
            Json(json!({"error": msg})),
        )
            .into_response(),
        Err(join_err) => (
            StatusCode::INTERNAL_SERVER_ERROR,
            Json(json!({"error": format!("Worker thread panicked: {}", join_err)})),
        )
            .into_response(),
    }
}

fn static_asset(content: &'static str, content_type: &'static str) -> Response {
    let mut resp = Response::new(Body::from(content));
    *resp.status_mut() = StatusCode::OK;
    resp.headers_mut().insert(
        header::CONTENT_TYPE,
        HeaderValue::from_static(content_type),
    );
    resp
}

async fn serve_index(State(st): State<Arc<ServerState>>) -> Response {
    let mut resp = Response::new(Body::from(st.index_html.clone()));
    *resp.status_mut() = StatusCode::OK;
    resp.headers_mut().insert(
        header::CONTENT_TYPE,
        HeaderValue::from_static("text/html; charset=utf-8"),
    );
    resp
}

pub fn build_router(state: Arc<ServerState>) -> Router {
    Router::new()
        .route("/", get(serve_index))
        .route("/index.html", get(serve_index))
        .route(
            "/desktop_bridge.js",
            get(|| async { static_asset(DESKTOP_BRIDGE_JS, "text/javascript; charset=utf-8") }),
        )
        .route(
            "/desktop_ui.js",
            get(|| async { static_asset(DESKTOP_UI_JS, "text/javascript; charset=utf-8") }),
        )
        .route(
            "/app.css",
            get(|| async { static_asset(APP_CSS, "text/css; charset=utf-8") }),
        )
        .route(
            "/app.js",
            get(|| async { static_asset(APP_JS, "text/javascript; charset=utf-8") }),
        )
        .route(
            "/graph_view.js",
            get(|| async { static_asset(GRAPH_VIEW_JS, "text/javascript; charset=utf-8") }),
        )
        .route(
            "/topology_view.js",
            get(|| async { static_asset(TOPOLOGY_VIEW_JS, "text/javascript; charset=utf-8") }),
        )
        .route(
            "/audit_view.js",
            get(|| async { static_asset(AUDIT_VIEW_JS, "text/javascript; charset=utf-8") }),
        )
        .route(
            "/blind_view.js",
            get(|| async { static_asset(BLIND_VIEW_JS, "text/javascript; charset=utf-8") }),
        )
        .route(
            "/vaults_view.js",
            get(|| async { static_asset(VAULTS_VIEW_JS, "text/javascript; charset=utf-8") }),
        )
        .route(
            "/studies_view.js",
            get(|| async { static_asset(STUDIES_VIEW_JS, "text/javascript; charset=utf-8") }),
        )
        .route(
            "/lifecycle_view.js",
            get(|| async { static_asset(LIFECYCLE_VIEW_JS, "text/javascript; charset=utf-8") }),
        )
        .route(
            "/icon.svg",
            get(|| async { static_asset(ICON_SVG, "image/svg+xml; charset=utf-8") }),
        )
        .route("/session", get(get_session))
        .route("/api/rpc/{op}", post(post_rpc))
        .layer(DefaultBodyLimit::max(128 * 1024 * 1024))
        .layer(middleware::from_fn_with_state(
            Arc::clone(&state),
            loopback_guard,
        ))
        .with_state(state)
}

pub async fn bind_loopback_listener(preferred_port: Option<u16>) -> AppResult<TcpListener> {
    if let Some(p) = preferred_port {
        let addr = SocketAddr::from(([127, 0, 0, 1], p));
        return TcpListener::bind(addr)
            .await
            .map_err(|e| AppError::input(format!("Cannot bind 127.0.0.1:{}: {}", p, e)));
    }
    for candidate in [8828u16, 8838, 8848, 8858, 8868, 8878, 8888, 8898, 0] {
        let addr = SocketAddr::from(([127, 0, 0, 1], candidate));
        if let Ok(listener) = TcpListener::bind(addr).await {
            return Ok(listener);
        }
    }
    Err(AppError::internal(
        "Could not bind any 127.0.0.1 loopback port.",
    ))
}

pub async fn start_loopback_server(
    workspace_dir: &Path,
    preferred_port: Option<u16>,
) -> AppResult<(RunningServer, tokio::task::JoinHandle<()>)> {
    let studio = Arc::new(DesktopStudio::open(workspace_dir)?);
    let listener = bind_loopback_listener(preferred_port).await?;
    let port = listener
        .local_addr()
        .map_err(|e| AppError::internal(format!("Cannot read listener port: {}", e)))?
        .port();
    let token = token_hex32();
    let state = Arc::new(ServerState {
        studio: Arc::clone(&studio),
        token: token.clone(),
        port,
        index_html: build_desktop_index_html(),
    });
    let app = build_router(state);
    let handle = tokio::spawn(async move {
        let _ = axum::serve(listener, app).await;
    });
    let url = format!("http://127.0.0.1:{}/", port);
    Ok((
        RunningServer {
            port,
            token,
            url,
            studio,
        },
        handle,
    ))
}

#[cfg(test)]
mod tests {
    use super::*;
    use axum::http::Method;
    use tower::ServiceExt;

    fn make_test_state(dir: &Path) -> Arc<ServerState> {
        let studio = Arc::new(DesktopStudio::open(dir).unwrap());
        Arc::new(ServerState {
            studio,
            token: "a".repeat(64),
            port: 8828,
            index_html: build_desktop_index_html(),
        })
    }

    #[tokio::test]
    async fn test_loopback_security_guards_reject_forged_host_origin_and_missing_token() {
        let dir = std::env::temp_dir().join(format!("callosum-srv-test-{}", crate::util::uid_hex8()));
        std::fs::create_dir_all(&dir).unwrap();
        let st = make_test_state(&dir);
        let app = build_router(Arc::clone(&st));

        // 1. Forged Host header -> 403
        let req1 = Request::builder()
            .method(Method::GET)
            .uri("/")
            .header("host", "evil.example.com")
            .body(Body::empty())
            .unwrap();
        let res1 = app.clone().oneshot(req1).await.unwrap();
        assert_eq!(res1.status(), StatusCode::FORBIDDEN);

        // 2. Forged Origin header -> 403
        let req2 = Request::builder()
            .method(Method::POST)
            .uri("/api/rpc/state")
            .header("host", "127.0.0.1:8828")
            .header("origin", "https://attacker.invalid")
            .header("x-callosum-token", &st.token)
            .body(Body::from("{}"))
            .unwrap();
        let res2 = app.clone().oneshot(req2).await.unwrap();
        assert_eq!(res2.status(), StatusCode::FORBIDDEN);

        // 3. Cross-site Sec-Fetch-Site -> 403
        let req3 = Request::builder()
            .method(Method::GET)
            .uri("/session")
            .header("host", "127.0.0.1:8828")
            .header("x-callosum-session", "page")
            .header("sec-fetch-site", "cross-site")
            .body(Body::empty())
            .unwrap();
        let res3 = app.clone().oneshot(req3).await.unwrap();
        assert_eq!(res3.status(), StatusCode::FORBIDDEN);

        // 4. GET /session without X-Callosum-Session: page -> 403
        let req4 = Request::builder()
            .method(Method::GET)
            .uri("/session")
            .header("host", "127.0.0.1:8828")
            .body(Body::empty())
            .unwrap();
        let res4 = app.clone().oneshot(req4).await.unwrap();
        assert_eq!(res4.status(), StatusCode::FORBIDDEN);

        // 5. POST /api/rpc/state without X-Callosum-Token -> 403
        let req5 = Request::builder()
            .method(Method::POST)
            .uri("/api/rpc/state")
            .header("host", "127.0.0.1:8828")
            .body(Body::from("{}"))
            .unwrap();
        let res5 = app.clone().oneshot(req5).await.unwrap();
        assert_eq!(res5.status(), StatusCode::FORBIDDEN);

        // 6. Non-JSON Content-Type on POST /api/rpc/state -> 415
        let req6_bad_ct = Request::builder()
            .method(Method::POST)
            .uri("/api/rpc/state")
            .header("host", "127.0.0.1:8828")
            .header("origin", "http://127.0.0.1:8828")
            .header("content-type", "text/plain")
            .header("x-callosum-token", &st.token)
            .body(Body::from("{}"))
            .unwrap();
        let res6_bad_ct = app.clone().oneshot(req6_bad_ct).await.unwrap();
        assert_eq!(res6_bad_ct.status(), StatusCode::UNSUPPORTED_MEDIA_TYPE);

        // 7. Valid same-origin POST /api/rpc/state with token & JSON Content-Type (and uppercase Host) -> 200 + strict CSP header
        let req7 = Request::builder()
            .method(Method::POST)
            .uri("/api/rpc/state")
            .header("host", "LOCALHOST:8828")
            .header("origin", "http://LOCALHOST:8828")
            .header("content-type", "application/json; charset=utf-8")
            .header("x-callosum-token", &st.token)
            .body(Body::from("{}"))
            .unwrap();
        let res7 = app.oneshot(req7).await.unwrap();
        assert_eq!(res7.status(), StatusCode::OK);
        assert!(res7.headers().contains_key("content-security-policy"));

        let _ = std::fs::remove_dir_all(&dir);
    }
}
