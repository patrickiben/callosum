# Building and testing Callosum

To use the application, [download Callosum.html](https://github.com/patrickiben/callosum/releases/latest/download/Callosum.html) and double-click it, or open the [live demo](https://patrickiben.github.io/callosum/). The steps below are for contributors.

## Rebuild

Use Python 3.14 with its standard library. From the repository root, run

```sh
python3 -IB build.py
python3 -IB build.py --check
```

The builder downloads the pinned Pyodide 0.29.3 archive from npm and verifies SHA-512 before reading it. To build offline, save the [original archive](https://registry.npmjs.org/pyodide/-/pyodide-0.29.3.tgz) and pass its path with `--runtime` on each invocation. A second output must have a fresh filename.

```sh
python3 -IB build.py --runtime pyodide-0.29.3.tgz --output rebuilt.html
python3 -IB build.py --runtime pyodide-0.29.3.tgz --check
```

The default build writes `docs/Callosum.html` locally (git-ignored so 8 MB binary builds do not bloat Git history). GitHub Actions builds and verifies `docs/Callosum.html` automatically in [checks.yml](.github/workflows/checks.yml), deploys it to GitHub Pages in [pages.yml](.github/workflows/pages.yml), and attaches `Callosum.html` + `SHA256SUMS.txt` on tagged releases in [release.yml](.github/workflows/release.yml). The check compares bytes. The builder reads a fixed list of modules and resources. It never crawls a user workspace. The original archive is embedded unchanged. Its member offsets are resolved during packaging to avoid relying on a particular gzip compressor or timestamp. This reproduces the application from source and a prebuilt runtime. It does not rebuild CPython or the WebAssembly toolchain.

## Source layout

| Location | Role |
| --- | --- |
| [toolkit_app/page](toolkit_app/page) | Map builder and navigation, graph and list views, math explanations, saved ideas and research drafts |
| [toolkit_app/studio.py](toolkit_app/studio.py) | Workspace operations, synthetic examples and comparison state |
| [crossfield](crossfield) and [engine](engine) | Graph reader, pushout, cross-map paths, text weights and original scoring reference |
| [toolkit_app/lenses.py](toolkit_app/lenses.py) | Topic projections, comparisons, persistence and directed scenarios |
| [browser](browser) | Local storage, WebAssembly loader and a Python adapter restricted to bundled comparison programs |
| [verification](verification) | Regression checks, release checks, browser scenarios and a Lean specification |
| [docs](docs) | The static demo entry point and downloadable file |

The browser runs the Python engine in a worker where supported. The WebKit compatibility path runs it on the page thread, where large comparisons can temporarily pause interaction. The browser cannot run a desktop Python command. The optional local embedding and blind-match experiments are separate developer tools. The loopback server in the test directory is a fixture for exercising comparison endpoints.

## Regression tests

Run from a clean checkout with no local study folders. Keep assertions enabled. The following commands use only synthetic inputs and require no live model.

```sh
python3 -IB verification/release.py
python3 -IB verification/check.py
for test in toolkit_app/tests/test_*.py; do python3 -IB "$test" || exit 1; done
```

- The release check decodes the distributed file, compares its 21 embedded project assets with their sources, verifies the reference code, rejects a damaged runtime and tests a stale HTML file with source absent. It checks analytic spillover cases and the 1, 2, 48 and 49 topic boundaries.
- The numerical check compares persistence to full boundary-matrix ranks and bottleneck distances to exhaustive small assignments. It also checks reviewed joins, stale inputs, forecasts, the fitted model and research exports.
- The nine test programs cover graph joins, burning, block models, text, scoring, decisions and matching. Some tests bind ephemeral loopback ports. The embedding tests start a synthetic service. A separate real-model test is opt-in via CALLOSUM_TEST_LOCAL_MODEL=1.

To include the formal check, use Lean 4.36.0 and pass the path to its executable.

```sh
python3 -IB verification/check.py --lean "$(command -v lean)"
```

The Lean program proves facts about the Boolean decision model and enumerates accepting assignments. Python tests the actual exporter on the same grid, with additional checks for stale versions and incomplete fields. These tests do not prove the entire application.

## Browser tests

Install development dependencies in a virtual environment. On Linux, Playwright may also need its documented [system dependencies](https://playwright.dev/python/docs/browsers).

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install playwright==1.64.1
python -m playwright install chromium firefox webkit
for engine in chromium firefox webkit; do
  python -IB verification/browser.py --browser "$engine" || exit 1
done
```

Each run opens the actual file offline in a new browser context. It checks the example, all 210 topic pairs, graph and wording disagreement, display width at 390 pixels, model results, research exports and workspace reload. Chromium additionally tests the demo under a simulated project URL. Pass `--screens` with a new directory name to capture screenshots and the example export. The generated comparison identifier changes with each workspace.

## Serving the demo

The same file detects whether it was opened from disk or served over HTTP. The hosted version uses a temporary workspace and offers a download. To preview it locally, serve only the docs folder.

```sh
python3 -m http.server --bind 127.0.0.1 --directory docs 8000
```

Open [the local demo](http://127.0.0.1:8000/) (after running `python3 -IB build.py` locally). For GitHub Pages, set **Settings → Pages → Source** to **GitHub Actions** so [pages.yml](.github/workflows/pages.yml) builds and deploys `docs/` cleanly on every push to `main` without tracking `docs/Callosum.html` in Git. Tagging a release (`v*`) triggers [release.yml](.github/workflows/release.yml) to publish `Callosum.html` and `SHA256SUMS.txt`. The repository links assume patrickiben/callosum. Update them if the owner or repository changes. The [checks workflow](.github/workflows/checks.yml) has read-only permissions and performs no deployment.
