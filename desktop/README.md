# Callosum · Research Desktop (macOS Native Rust Edition)

Join two research libraries, trace a connection that wording alone might miss, and judge candidate pairs before seeing their scores.

**[YouTube tutorial](https://youtu.be/Dy8dLrSTCYA)** · **[Educational companion (PDF)](https://github.com/patrickiben/callosum/blob/main/education/Callosum_Research_Companion.pdf)** · [Interactive demo](https://patrickiben.github.io/callosum/research/) · [Chapters and transcript](https://github.com/patrickiben/callosum/blob/main/education/Callosum_Research_Transcript.md)

<a href="https://youtu.be/Dy8dLrSTCYA"><img src="https://raw.githubusercontent.com/patrickiben/callosum/main/education/Callosum_Research_Thumbnail.png" width="448" alt="Watch Callosum Research: Offline Knowledge-Graph Pushouts, Blind Tests &amp; Reproducible Trees"></a>

[Jump to the native macOS setup](#quick-start) · [Personal maps tutorial](../README.md#personal-maps)

Standalone native macOS desktop workbench and multi-core Rust compute engine for **Callosum · Research**. Eliminates the 8 MB WebAssembly/Pyodide runtime in favor of an `8.2 MB` native Apple Silicon (`arm64`) binary with `rayon` multi-core parallelism, a hardened `127.0.0.1` loopback server (`axum`), and a native macOS `NSWindow` + `WKWebView` shell (`tao` + `wry`).

## Quick Start

Build and install the signed macOS bundle into `~/Applications/Callosum Research.app`:

```bash
cd desktop
./bundle_macos.sh
open "$HOME/Applications/Callosum Research.app"
```

Or run in headless loopback server mode (for Safari/Chrome/Firefox or automated verification):

```bash
./target/release/callosum-research-desktop --serve
```

### CLI Options

- `--serve`, `--no-window`: Run hardened `127.0.0.1` loopback server without opening an `NSWindow`; emits a single ready JSON line on `stdout`.
- `--port <PORT>`: Bind a specific `127.0.0.1` loopback port (defaults to `8828`, `8838..8898`, or OS-assigned).
- `--data-dir <DIR>`: Override private `0700` workspace folder (defaults to `~/Library/Application Support/Callosum Research`).
- `--open-browser`: In `--serve` mode, open the local URL in the default browser.

## Desktop Capabilities Beyond Browser WASM

1. **Multi-Core Native Rust Engine (`rayon`)**:
   - Exact unweighted Brandes betweenness centrality scaled across all Apple Silicon cores (`n ≤ 5,000` notes vs `n ≤ 500` in WASM) with deterministic source-order floating-point reduction.
   - Bit-exact SHA-256 parity with the Python/Pyodide reference across all five `.repro.json` capsule types (`diagnostics`, `vault-diff`, `rule-b-calibration`, `topology-and-spillover`, and `blind-eval`).
   - **Independent-Implementation Verification**: Re-executing a Python/browser `.repro.json` capsule inside the Rust desktop app (or vice versa via `python3 -IB verification/reproduce_capsule.py`) establishes the **Independent implementation** row in the 6-scope epistemic ledger.
2. **Live Read-Only Disk Vault Linking**:
   - Link any local Obsidian or Markdown folder in place (`kind: "linked"`) without copying or mutating notes; make a one-click private editable copy when needed.
3. **Unlimited `0600` Disk `evidence/` Archives**:
   - Retain Stage 2 Tree of Life Cycle primary evidence sets directly from local disk directories without the 10 MB browser upload cap, verify 3 negative controls, restore verified archives + `PLAN.json` to disk, and place an automatic Evidence Hold if any retained archive byte is tampered with on disk.
4. **Live macOS Telemetry & Local Agent Catalog**:
   - Samples Mach `host_statistics` CPU load, `vm_stat` memory room, macOS VM pressure, swap usage, and free disk space to compute `Responsive`, `Balanced`, and `Focused` thread budgets (`RAYON_NUM_THREADS` / `OMP_NUM_THREADS`).
   - Discovers local model caches (`~/.codex`, `~/.claude`, `~/.qwen`, `~/.ollama`, and live `127.0.0.1:11434` Ollama status with secret-pattern filtering) for Stage 2 Step & Handoff autocomplete.

## Security Boundary

- Loopback-only (`127.0.0.1`); strict validation of `Host`, `Origin`, and `Sec-Fetch-Site`.
- Per-launch 256-bit random session token (`X-Callosum-Token`) checked in constant time (`subtle::ConstantTimeEq`); never written to disk.
- Private `0700` workspace directory protected by an exclusive non-blocking `flock` lock (`.desktop.lock`) and atomic `0600` file writes.
- Native `WKWebView` navigation policy blocks external origins and popup windows.

## Verification

```bash
cargo test --release
PYTHONDONTWRITEBYTECODE=1 python3 -IB ../verification/desktop_browser.py
```
