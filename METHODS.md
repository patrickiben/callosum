# From shared words to shared structure

Two people describe the night sky. One writes about finding a dark place outside the city, the other about long exposures. How much of their connection is visible in the words alone?

In **Try the example → Explore the math**, select **Stargazing & Night skies**. Both topics have one neighbor, Photography. The intersection and union each contain one topic, so their neighborhood score is **1/1 = 1**. With `[[link]]` syntax excluded from wording (the default in Explore the math so link names do not inflate wording similarity), their wording score is about **0.094** (`9.4 / 100`, sharing only `"city"`); uncheck **Ignore link names in wording** to include link text and recover **0.156** (`15.6 / 100`). That difference is a reason to ask what each person likes to photograph. It cannot establish that the two people mean the same thing.

[Open the app](https://patrickiben.github.io/callosum/) · [See the example inputs](toolkit_app/studio.py) · [Run the checks](DEVELOPMENT.md)

## 1. Join two maps without losing their origins

Each map is a directed multigraph with labeled edges. Callosum normalizes note titles, identifies exact keys and sets aside ambiguous identities. Generic front pages and repeated filenames are excluded as name keys. A confirmed identity takes precedence. A rejected identity stays separate. A related pair gets a link instead of an identification.

The [graph reader](crossfield/crossfield_bridge.py) and [join](toolkit_app/vault_blend.py) form the pushout $G_A \sqcup_S G_B$. Starting from disjoint copies, union–find identifies the vertices specified by $S$ and separately identifies compatible edges with matching labels and endpoints. This retains the provenance of each class. Distinct purposes use different projections of that join.

| View | What it counts |
| --- | --- |
| Bridges | Cross-map note pairs at distance two in the undirected join. Other graph nodes can serve as intermediaries. Parallel links count once. |
| Wording | Original notes with separate documents for each side. |
| Explore the math | Joined topics, each counted once. Tags, unresolved names and inferred model matches stay out. Reviewed relationships add undirected edges. |
| What spreads? | Only distinct, explicit, directed topic links, excluding self-links. |

In the example, 24 notes minus 3 matches give 21 topics. There are $\binom{21}{2}=210$ unordered topic pairs, 27 arrows and 25 undirected links. The 29 bridges answer a narrower question about cross-map paths. Positions on the canvas are for layout only. On larger comparisons ($>48$ joined topics), the optional **Subgraph Lens** selects a deterministic BFS neighborhood of 1–3 hops (default 2 hops, capped at 48 topics ordered by hop distance, degree and title) around a chosen seed topic, while keeping whole-corpus TF-IDF weights and recording exact `scope` provenance in the export.

## 2. Score a bridge

Let $N_i$ denote an undirected neighborhood, $k_i$ its size and $C=N_i\cap N_j$. A candidate requires distinct endpoints, no direct link and at least one common neighbor.

| Score | Calculation | Interpretation |
| --- | --- | --- |
| Common neighbors | $\lvert C\rvert$ | How many intermediate topics? |
| Jaccard | $\lvert C\rvert / \lvert N_i\cup N_j\rvert$ | What share of all neighbors is shared? |
| Resource allocation | $\sum_{u\in C}1/k_u$ | A less connected intermediary contributes more. |
| Adamic–Adar | $\sum_{u\in C,\,k_u>1}1/\ln(k_u+10^{-9})$ | A slower discount for popular intermediaries. |

[Bridge scoring](toolkit_app/link_scores.py) orders candidates by resource allocation. Two intermediaries of degrees 2 and 3 contribute $1/2+1/3=5/6$. A regression test runs the original scoring block from [consilience-engine](https://github.com/patrickiben/consilience-engine/blob/46b2cd549db48dcd4a0975770fa96dbc01c707a9/figures/lbd_roc.py) on invented records. The [reference file](engine/lbd_roc.py) is retained alongside its license.

## 3. Compare words and links

[TF-IDF](crossfield/crossfield_baseline.py) uses the title and body of every source note in one corpus. The reader strips front matter and fenced code. It normalizes accents and case, drops URLs and filters [stop words](crossfield/out/baseline_prerun_2026-11-14.md). For count $c_{td}$, document frequency $df_t$ and $D$ documents, the weight is

$$w_{td}=c_{td}\left(1+\ln\frac{1+D}{1+df_t}\right).$$

Normalize each vector to unit length and take the dot product. Empty vectors score zero. The wording list uses a 0.30 cutoff. For the joined-topic calculation in **Explore the math**, `[[link]]` syntax is stripped by default (`strip_links: true`) so explicit link names do not leak into the wording lens; users can toggle link-name inclusion on or off interactively to inspect sensitivity. For a matched topic, add the two unit vectors and normalize again.

[The comparison code](toolkit_app/lenses.py) computes Jaccard $J$ and cosine $T$ on exactly the same pairs, assigning zero to two empty neighborhoods. For $m$ pairs,

$$\mathrm{RMS}=\sqrt{\frac{1}{m}\sum_{i<j}(J_{ij}-T_{ij})^2}.$$

RMS gives larger disagreements more weight. Gaps of 0 and 40 points give $\sqrt{800}\approx28.3$ points. The full example gives about **18.03 points** with `[[link]]` names excluded (or **18.27 points** when link names are included). Spearman’s $\rho$ compares ordering with average ranks for ties. It is omitted for fewer than ten pairs or a constant view.

For each map-only group and the shared group, separation is mean similarity within the group minus mean similarity from the group to its complement. For $2\le |G|<n$, draw 1,000 same-size groups using seed 1. The one-sided reference fraction is $(1+\#\{S^\ast\ge S\})/1001$. The standardized difference uses the population standard deviation of the draws and is undefined when it is zero. This adapts the [consilience approach](https://github.com/patrickiben/consilience-engine). Group membership comes from the maps themselves, so interpret these as exploratory comparisons.

## 4. Follow loops through thresholds

![Barcodes comparing the loops that survive different similarity thresholds for neighborhoods and wording](images/loops.png)

Keep edges where similarity is at least the slider value. Three mutually connected topics fill a triangle. A four-cycle can surround a gap until a diagonal fills it with two triangles.

The filtration uses negative similarity so stronger edges enter first. All vertices are present throughout. A spanning forest tracks component merges ($H_0$). Non-tree edges give coordinates for cycles. A cycle supported only on a forest must be zero, so projection onto the non-tree edges loses no cycle information. Reducing triangle boundaries in those coordinates over $\mathbb F_2$ produces the positive-length $H_1$ intervals $[b,d)$. Tied edges precede any triangle requiring them. The code drops intervals born and killed at the same level.

The bottleneck distance minimizes the largest $\ell_\infty$ displacement over matchings, with cost $(d-b)/2$ to match a bar to the diagonal. The centered comparison adds each view’s own mean pair similarity to both endpoints of its bars. In the example, raw bottleneck distance is about `0.1667` (and after mean-centering stays `0.1667` with `[[link]]` names excluded, or shifts to `0.1490` when link names are included). The sensitivity to centering and link-name exclusion is the point of comparing both. See the [contact-map audit](https://github.com/patrickiben/contact-map-anchor-audit) and [Zomorodian and Carlsson](https://doi.org/10.1007/s00454-004-1146-y).

## 5. Reverse a cascade

A topic $j$ passes fraction $\alpha$ of its signal equally to its outgoing neighbors. For each arrow $j\to i$, set $\Phi_{ij}=\alpha/k_j^{out}$. Other entries are zero. Sinks pass nothing on. For each $\alpha\in\{0.3,0.6,0.9\}$, calculate both orientations, rebuilding degrees after reversal.

With independent unit innovations, the share received at $i$ from $j$ is

$$\theta_{ij}=\frac{\sum_{h=0}^{9}[(\Phi^h)_{ij}]^2}{\sum_k\sum_{h=0}^{9}[(\Phi^h)_{ik}]^2}.$$

The identity at $h=0$ keeps denominators positive. Incoming percentages sum off-diagonal rows, outgoing percentages sum off-diagonal columns, net is outgoing minus incoming and the total index is mean incoming. Net sums to zero. Separately, the impulse measure sums absolute off-diagonal responses from each source through $h=15$.

For a single arrow the receiving topic gets $100\alpha^2/(1+\alpha^2)$ percent from its neighbor. Reversing that arrow swaps sender and receiver but leaves the total unchanged. This is a scenario built from a static graph. No time series is fitted and no causal effect is identified. Related work includes [Anticipating Network Contagions](https://github.com/patrickiben/directed-asymmetry-contagion) and [Diebold and Yilmaz](https://doi.org/10.1016/j.ijforecast.2011.02.006).

## 6. Test the structure and candidate links

- [Graph burning](toolkit_app/graph_burn.py) asks how many rounds suffice if old sources spread one hop and one new source can be lit per round. The equivalent covering problem uses balls of radii $k-1,\ldots,0$. The explorer allows 40,000 search steps. If the bounds do not meet, it reports a range. The exported sequence lists useful starts and can finish before the remaining spread-only rounds. See [Bonato, Janssen and Roshanbin](https://arxiv.org/abs/1507.06524).
- [Degree-corrected block models](toolkit_app/block_model.py) compare a single group with groups by map origin on a graph with edges. Under the Poisson model, $\lambda_{ij}=\theta_i\theta_j\omega_{g_i g_j}$. The comparison uses $\mathrm{BIC}=-2\ell+[K(K+1)/2+n-K]\ln(n(n+1)/2)$ with $K$ represented groups. Lower values favor a partition under this specification. See [Karrer and Newman](https://arxiv.org/abs/1008.3926).
- The optional [link model](toolkit_app/link_chance.py) fits penalized logistic regression to within-map note pairs. Predictors are standardized text cosine after removing wiki links, resource allocation and $\ln((1+k_i)(1+k_j))$ with the pair’s own link removed from the degrees. The ridge coefficient is 1 for slopes only. Five folds hide links before recomputing graph features. Each fold needs both classes. The [candidate builder](toolkit_app/vault_connect.py) temporarily joins eligible mutual-best wording matches, respects prior decisions and ranks up to 100 eligible pairs. Within-map discrimination and calibration cannot establish performance across maps.
- **Saved** keeps the user’s own probability of completing a first step within 14 days. The [Brier score](toolkit_app/page/library.js) averages $(p-y)^2$ over resolved yes/no forecasts. Open, unknown and example cases are excluded. Selective follow-up can bias the result.

## Reading an export

**Download calculations** returns JSON with zero-based topic indices. Pair rows are ordered as *first index, second index, Jaccard, cosine*. The two entries in the raw diagrams are structure then wording. Each signal setting stores the drawn orientation then its reverse. The generated comparison filename varies between runs. Keep the source maps to reconstruct word weights and review decisions. The export alone cannot reconstruct those inputs.

The [formal model](verification/StageOne.lean) covers a separate question. It proves the logical conditions for releasing a study plan’s process ledger in an eight-Boolean model. The [exporter test](verification/check.py) exercises the corresponding 256 combinations. It cannot establish whether the user chose a scientifically meaningful question or a suitable venue.
