# Callosum Research: Offline Knowledge-Graph Pushouts, Blind Tests & Reproducible Trees

[Watch on YouTube](https://youtu.be/Dy8dLrSTCYA) · [Interactive demo](https://patrickiben.github.io/callosum/research/) · [Educational companion (PDF)](Callosum_Research_Companion.pdf)

Select a timestamp to play that chapter. This transcript follows the narration, with numbers and technical terms written out for reading.

## [00:00](https://youtu.be/Dy8dLrSTCYA?t=0) Compare Two Research Graphs Offline

What happens when you merge two research vaults, say one on network topology and another on contagion dynamics, and ask which unlinked ideas genuinely bridge them? Most tools hand you a ranked list of keyword hits and ask you to trust it. Callosum Research runs completely offline on your machine to compute the exact graph pushout, calibrate baselines without leakage, test candidate bridges blind, and verify every result from scratch.

## [00:28](https://youtu.be/Dy8dLrSTCYA?t=28) How the Workbench Fits Together

Here's how the workbench fits together. First, you join two Markdown, BibTeX, or GraphML vaults into an exact graph pushout and inspect shared anchors alongside candidate 2-hop bridges. Second, you calibrate a text baseline strictly within each vault so cross-vault choices never leak, then judge discordant bridges blind before running exact statistical tests. Third, you examine persistent loops, directed spillover, and hash-chained research trees inside self-contained reproducibility capsules. Keep three boundaries in mind: everything stays on your device, graph scores summarize your supplied notes rather than causal ground truth, and every verification check states its exact scope.

## [01:14](https://youtu.be/Dy8dLrSTCYA?t=74) Pushout Join & Colorblind-Safe Palettes

Let's open the built-in two-vault benchmark right inside the browser. One click loads 14 notes on topology and community structure beside 15 notes on contagion and directed spillover, joined across three methodological anchors into 26 topics and 43 candidate bridges. Because dense graphs can be tough to read by hue alone, the palette panel pairs colorblind-safe Okabe-Ito, IBM, and monochrome ink schemes with distinct geometric node shapes for each vault and anchor. You can also collapse the glass inspector whenever you want a full-bleed view of the graph.

## [01:51](https://youtu.be/Dy8dLrSTCYA?t=111) Rule B Null Calibration & Bridge Ranking

In the inspector, bridges are ranked by Resource Allocation across shared 2-hop intermediaries, keeping structural evidence separate from raw wording overlap. Click any bridge to light up its exact path on the canvas. To set a fair text threshold without peeking across vaults, switch to Rule B Null and calibrate strictly from distant pairs inside each vault alone. Right from that same panel, you can export the full calculation trace or a self-contained reproducibility capsule.

## [02:23](https://youtu.be/Dy8dLrSTCYA?t=143) H1 Persistence & Directed Spillover

Open Topology and Spillover to look beyond pairwise links. First, a live corpus ablation toggle lets you test whether YAML frontmatter shifts agreement between structure and wording. Switch to persistence barcodes to see which loops survive across similarity thresholds over the field of two elements. Next, open directed spillover to inspect a 9-point damping sweep comparing forward and reversed link flow, then overlay net senders and receivers straight back onto the main canvas.

## [02:56](https://youtu.be/Dy8dLrSTCYA?t=176) Strict Blinded Pair Evaluation

Whenever a graph method claims to beat keyword search, confirmation bias is the main trap. In Blind Evaluation, Callosum pools discordant pairs found only by your graph score, pairs found only above the Rule B text bar, and matched random controls, then shuffles them behind 8-character hex codes. Arm labels and numerical scores stay sealed inside the local worker while you judge each pair blind. Once you lock your marks and unblind, Callosum runs an exact one-sided Fisher test and exports a publication-ready LaTeX report.

## [03:31](https://youtu.be/Dy8dLrSTCYA?t=211) Vault Diagnostics, BibTeX Import & Stage 1

Bringing your own research into Callosum takes seconds. Under Vaults and Audit, you can import local Markdown folders, GraphML graphs, or BibTeX and citation files, preview every parsed node and edge, and run single-vault structural diagnostics with PageRank, betweenness, and GraphML export. Over in Studies, a Lean-gated Stage 1 record keeps your research question, preregistered protocol, and downstream ledger locked until required checks are complete.

## [04:02](https://youtu.be/Dy8dLrSTCYA?t=242) Stage 2 Lifecycle Trees & ProMorph

Once a study moves into active work, the Lifecycle workspace turns complex multi-step execution into a hash-chained directed acyclic graph. Click ProMorph a problem to break an open research goal into explicit project-management roles, like Data Steward, Execution Engineer, and Red-Team Reviewer, arranged under a calm nocturnal canopy. Click any node to highlight its upstream trail or downstream impact, or open Step Reproducibility to attach evidence, negative controls, and holds before exporting a Stage 3 brief.

## [04:39](https://youtu.be/Dy8dLrSTCYA?t=279) Clean-Sandbox Reproducibility & Self-Tests

Provenance metadata alone doesn't prove a result still reproduces. Open the Reproducibility hub, drop in any exported capsule, and Callosum re-executes the calculation from scratch in a clean sandbox, confirming byte-identical digests and proving that three deliberate corruptions fail loudly. Notice the 6-scope epistemic ledger right below: it credits exact replay while explicitly marking independent implementation, mathematical validity, and third-party replication out of scope until verified separately. You can also run six live known-answer self-tests directly against the active runtime.

## [05:19](https://youtu.be/Dy8dLrSTCYA?t=319) Browser Edition vs. Native macOS Rust App

Callosum Research ships in two completely local editions. The single-file browser edition runs offline through WebAssembly with zero installation and handles vaults up to 500 notes. When your corpus grows larger, the native macOS Rust desktop app replaces WebAssembly with a multi-core binary scaling to 5,000 notes, links local Markdown folders read-only on disk, and matches the Python engine's cryptographic digests across all five capsule types. Re-running a browser capsule inside the Rust desktop app even checks off the independent-implementation row on your epistemic ledger.

## [05:59](https://youtu.be/Dy8dLrSTCYA?t=359) Try Live or Run Locally

You can launch the live Callosum Research demo in your browser, download the standalone offline file, or build the native macOS Rust desktop app from the GitHub links in the description below. Thanks for watching.
