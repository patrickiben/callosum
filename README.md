# Callosum

**Find common ground between two knowledge maps.** Compare the ideas two people care about, see how each person connects them, and pick something to try together.

**[Download Callosum.html](https://github.com/patrickiben/callosum/releases/latest/download/Callosum.html)** · **[Try the live demo](https://patrickiben.github.io/callosum/)** · [Explore the mathematics](METHODS.md) · [Build and test](DEVELOPMENT.md)

![Two maps of interests joined through Cooking, Hiking and Photography, with a list of shared topics](images/compare.png)

## Try it in a minute

1. Open the demo and select **Try the example**. Maya and Leo share three interests. **Bridges** finds another 29 pairs of topics connected through a common neighbor.
2. Open **Explore the math**. Find **Stargazing & Night skies**. Both topics connect only to Photography, yet the notes use quite different words (scoring **9.4 out of 100** when link names are ignored, or **15.6** when link names are included).
3. In **Loops & gaps**, move the similarity slider. Switch between **Walk me through it** and **Show the math** to see how the same result is calculated. In **What spreads?**, view the arrow map, reverse the arrows, and click **Show on main map** to see which topics send or receive more of a hypothetical message.
4. Return to the map. Toggle **Show arrows** to see link directions, choose a pair and **Save idea**. What could you do together this week? For Maya and Leo, it might be photographing the same patch of sky from two neighborhoods.

![Stargazing and Night skies share all their neighbors but score only 15.6 out of 100 for similar wording](images/explain.png)

## Use your own maps

[Download Callosum.html](https://github.com/patrickiben/callosum/releases/latest/download/Callosum.html) and double-click the file to open it in your browser. It works offline and saves your workspace in that browser profile. Use a current browser with JavaScript and WebAssembly enabled. No installation, account or server is required.

- **Make a map** from a list, an outline, a spreadsheet, guided prompts or a collection of Markdown and text notes. Connect topics with arrows or wiki-style links.
- **Compare two maps** of your own or exchange a selection with someone else. Review ambiguous names, confirm matches and keep related ideas distinct. The topic lists give keyboard access alongside the graph.
- **Save a first step** and optionally estimate whether you will finish it within 14 days. Record the outcome later to see how well your estimates have held up.
- **Research mode** is optional and off by default so navigation stays focused on comparing maps and trying ideas together. Turn it on anytime under **On this device** (or from a saved idea) to plan a formal study question, compare outlets and export records.

## What makes a connection worth exploring?

An unusual shared neighbor can point to a connection that keyword search misses. Callosum keeps several kinds of evidence separate so you can investigate disagreements.

| Question | What Callosum computes |
| --- | --- |
| What lines up across the maps? | A graph pushout using shared identities and reviewed matches |
| Which topics could connect? | Two-step paths, four neighborhood scores, TF-IDF cosine and an optional fitted link model |
| Do wording and structure agree? | Tied ranks, pairwise RMS differences and same-size reference groups |
| What survives a change of threshold? | Connected components, persistent loops and bottleneck distances |
| How could a signal travel? | Directed spillover scenarios, graph burning and a comparison of block models |

The full whole-map math explorer covers **2–48 joined topics**. On larger maps (50–500+ notes), click any topic — or click **Explore the math** — to focus on its nearby neighborhood (up to 48 topics) without leaving the comparison. Scores describe the supplied maps. They cannot tell you how well two people will work together. See [methods, example calculations and limits](METHODS.md).

## Privacy, storage and backups

The hosted demo keeps your work in memory until you reload or close the page. The downloaded file works offline and stores its workspace in the current browser profile. Changing browsers, moving the file, private browsing or clearing site data can make that workspace unavailable. Other people using the same profile may be able to read it, including older revisions. Use **On this device → Download backup** to save a verified backup file you can restore in any browser or updated `Callosum.html`, and keep your original source notes.

A shared map contains its name, selected titles and links. It omits note bodies, so a recipient may see different wording scores. A calculation export includes topic names and links. Research records and plans can contain your own text. Review every file before sharing. [Read the storage and reporting notes](SECURITY.md).

## Research lineage

Created by Patrick Iben. Callosum brings together ideas from [consilience-engine](https://github.com/patrickiben/consilience-engine), the [contact-map anchor audit](https://github.com/patrickiben/contact-map-anchor-audit) and [Anticipating Network Contagions](https://github.com/patrickiben/directed-asymmetry-contagion). The [methods guide](METHODS.md) traces the adaptations and the tests behind them.

[MIT license](LICENSE) · [Third-party software and notices](THIRD_PARTY.md) · [Citation](CITATION.cff)
