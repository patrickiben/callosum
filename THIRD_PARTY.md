# Software bundled with Callosum

The original Callosum code is distributed under the MIT license. The same license accompanies Patrick Iben’s [consilience-engine scoring reference](https://github.com/patrickiben/consilience-engine/blob/46b2cd549db48dcd4a0975770fa96dbc01c707a9/figures/lbd_roc.py) in engine/LICENSE. The figure script is included for source comparison. The application does not generate the original paper’s figures.

The standalone file contains the unmodified [Pyodide 0.29.3 npm distribution](https://registry.npmjs.org/pyodide/-/pyodide-0.29.3.tgz) under [MPL 2.0](licenses/Pyodide.txt). The corresponding source, build definitions and patches are available at [pyodide/pyodide, tag 0.29.3](https://github.com/pyodide/pyodide/tree/0.29.3). Callosum’s browser adapter is in separate files in browser/. No additional packages listed in the runtime’s package index are downloaded by the app.

The runtime includes [CPython 3.13.2](https://github.com/python/cpython/tree/v3.13.2) and its standard library, with [Python license and historical notices](licenses/Python.txt). It was built with [Emscripten 4.0.9](https://github.com/emscripten-core/emscripten/tree/4.0.9) ([license and notices](licenses/Emscripten.txt)). See the [upstream build settings](https://github.com/pyodide/pyodide/blob/0.29.3/Makefile.envs) and [additional Python component notices](https://docs.python.org/3.13/license.html). These components retain their own terms. The HTML includes these notices under On this device → Software licenses.

Playwright, its browser binaries and Lean are developer test tools. They are separate from the application.
