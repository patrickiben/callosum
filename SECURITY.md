# Data handling and reporting

The browser edition processes selected material locally. Loading the hosted demo contacts the hosting provider. The app contains no analytics or account integration. The demo uses memory for its workspace. For private projects, download and open the HTML file offline in a browser profile you control. Treat every HTML application as executable software.

## What stays on the device

The file edition uses IndexedDB with a localStorage fallback. Its workspace includes imported copies, historical notes, comparisons, saved ideas, forecasts and research drafts. Browser storage is neither a backup nor an encrypted vault. Archiving a map only hides it. Use **On this device → Download backup** to save a SHA-256-checksummed `callosum-workspace/1` JSON snapshot that can be restored atomically into another browser or updated HTML build (corrupted or modified backups are rejected on restore). Use the same file in one tab at a time and keep your original notes. If saving fails, the app stops accepting work in that tab. Read the message before reloading. An unsaved change may be lost.

Site storage can be shared by pages on the same origin. A folder-specific key separates workspaces operationally, without providing access control. Clearing browser data may erase other work too. Review your browser’s storage settings and keep independent copies before clearing anything.

## What leaves the workspace

Only open trusted inputs. Inspect downloads before sending them anywhere. Titles, links, free text, document fingerprints, filenames and research decisions can identify people or projects. Downloading a map for exchange omits note bodies and history. Keep a separate copy of the source notes.

The separate Python command-line experiments are for developers. Running the optional embedding matcher sends note text to a locally configured Ollama service. Browser use does not invoke that service. Use only trusted scripts and study directories when running command-line tools.

## Reporting a problem

Please use GitHub’s **Report a vulnerability** option if available. Otherwise, contact the maintainer privately via the [maintainer profile](https://github.com/patrickiben). Share the affected commit, browser, operating system and minimal steps with invented data. Keep real maps, research records, personal paths and credentials out of public issues.
