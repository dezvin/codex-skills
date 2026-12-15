# Research Method

Use this reference for any substantive multi-question, comparison, causal, contradictory, enumerative, or recommendation task. Adapt query count, pages, branches, and depth to what the decision actually requires.

## 1. Frame the Question & Temporal Boundary

Capture a short working brief in context:

- the decision or question sought;
- material inclusions and exclusions;
- time, version, product, geography, jurisdiction, audience, and risk boundaries;
- user source constraints (`open-web keyword search` unless the user restricted or prioritized named sources);
- expected output type.

Ask only for missing details that could materially change the result. Treat current prices, plans, features, versions, laws, policies, standards, availability, market composition, statistics, roles, schedules, and recent events as changeable facts requiring live verification even when model memory feels certain. For historical questions, pin the requested date or version.

## 2. Stage A (Keyword Discovery) → Resolve → Stage B (Source Selection)

Keep discovery strictly separate from candidate selection:

- **Stage A — Reconnaissance vs. Direct Search:**
  - Use **preliminary reconnaissance** (broad open-web keyword queries across distinct angles without domain filters) for news, releases, emerging topics, open-ended questions, or whenever terminology or where evidence lives is uncertain. **Avoid closed-list anchoring:** do not contaminate initial discovery with assumed legacy entity/version/policy names or a memorized list of vendors from model memory; probe the real open landscape neutrally by category first, and anchor changeable topics to the **current and prior month + year** (e.g., `November December 2026`, `changelog`, `updates`) rather than a bare year. Never glue two separate subjects with `AND` in one `search_web` call.
  - Use **direct targeted search** when the exact question, terminology, evidence type, and canonical document or registry are known.
  - Never restrict open-web searches with coordinator-guessed domain lists, `site:` filters, or `search_web` `domain` parameters unless the user explicitly constrained domains or a branch is checking one known official registry.
  - **Keep queries neutral (anti-search-smuggling):** never embed guessed target numbers, prices, ranges, percentiles, or expected answers into `search_web` queries (e.g., querying for `"$250"` when estimating market rates). Because longer multi-query runs raise the probability of anchoring at least one query, formulate queries by entity, geography, segment, and methodology only, and inspect raw queries—not just cited URLs—when auditing quantitative or disputed findings.
- **Resolve & Deduplicate:** The plugin's `PreInvocation` hook auto-resolves `vertexaisearch` redirects after `search_web` and injects real URLs, domains, titles, and `published_at`. For additional or manual URLs, run `python "<plugin-root>\scripts\fetch_web_sources.py" --resolve "<url1>" "<url2>"` (positional URL arguments) to unwrap redirects into real destination URLs, deduplicate tracking/host variants, and retrieve `title`, `author`, and `published_at` before selecting which pages to read.
- **Read, Search Inside & Navigate (`--fetch` / `--find` / `--links` / `--out`):** `fetch_web_sources.py` reads HTML, plain text, and PDFs (with `[Page N/M]` markers). `--fetch` auto-budgets default stdout output (`12,000` chars for 1 URL; `14,000 / N` for multi-URL batches, min `2,500` each) so output stays below terminal truncation limits; use `--offset` to paginate (`next_offset`), `--find "<pattern>"` (standalone or combined with `--fetch`) to inspect exact matches across full documents/PDFs without truncation, `--out <file>` when a large raw JSON dump is needed on disk, and `--links` (with `--same-domain` / `--link-filter`) to navigate from official hub/changelog pages to primary documents.
- **Stage B — Select by Source Role:** Prioritize resolved candidates by contribution rather than search rank or domain fame:
  1. direct relevance to the evidence target;
  2. fit to date, version, plan, geography, or jurisdiction;
  3. source role appropriate to the claim (official docs for product terms/status; primary papers/benchmarks/repos for methods and technical traces; independent reporting/research for comparative effects; user reports for failure modes);
  4. accessible content that can be read;
  5. ability to close a gap or contradiction;
  6. marginal value beyond already-read sources.

Filter out SEO clickbait and unverified rewrites. Even when a leaderboard or aggregator surfaces a release, price, version, or policy change, verify key dates, versions, and terms directly on the official vendor/primary page before citing them as settled facts. Preserve source incentives even for primary vendor documents.

## 3. Four Conditional Search Purposes

Use these as triggers for action, not four mandatory rounds:

- **Primary:** search an open material question until you have a usable read source or a named gap.
- **Repeat:** derive the next query from a specific gap (date, version, jurisdiction, primary document, alternate term, missing candidate class). Never repeat empty paraphrases.
- **Verify:** recheck exact meaning against already-read pages first; search again only when risk, controversy, changeability, comparison, causality, numbers, incentives, or ambiguous scope make the current basis insufficient.
- **Contrarian:** for recommendations, comparisons, causal claims, disputed issues, or high-impact answers, look for what could falsify, narrow, or condition the conclusion (limitations, counterexamples, failures, competing explanations). Skip ritual contrarian searches for low-risk simple facts.

## 4. Merge First Pass & Expand Branches Selectively

Complete bounded primary acquisition for the questions bearing on the same decision and merge all results (including `partial`, `blocked`, or `failed` branches) into the working picture before launching follow-up waves.

When reading reveals new terms, cited/citing sources, methods, benchmarks, standards, failure modes, or alternatives, run a **branch decision gate** before opening a new direction. Open a branch only when all five hold:

1. it is a distinct question rather than another label for an existing branch;
2. it can materially change, qualify, or de-risk the answer;
3. it stays within current scope;
4. an allowed search or reading action can test it;
5. no active branch already covers it.

Assign one decision: investigate now, keep as background, note as a separate topic, or discard (duplicate or non-material). Rank competing branches by expected impact on the final answer, size of the current gap, risk if unresolved, likelihood of resolution, and resource cost. Stop expanding branches once candidates repeat known facts, add minor trivia, fall outside scope, or cannot change the conclusion.

## 5. Evidence Chain & Evaluating Claims

Keep these states strictly separate:

```text
discovered URL -> resolved URL -> selected candidate -> fetched page (full | partial | blocked | failed) -> finding -> synthesis claim
```

A search summary, snippet, title, or `blocked`/`failed` fetch never supports a material claim. For a `partial` read (`Truncated to ...`), rely only on the text actually returned and preserve the limit.

A claim is **material** when it controls the direct answer or recommendation, alters a decision, carries an influential number/date/version/condition, explains causality, resolves a dispute, or states an important limit. Check every material claim for:

- actual `--fetch` reading (`full` or `partial`);
- exact semantic support in the read passage;
- suitable source role, freshness, and scope;
- relevant contradictions and true provenance independence (treat reprints, press-release syndications, or secondary summaries of one upstream source as a single source, not independent corroboration; trace links back to the primary source when feasible).

*Architectural ceiling:* direct page reading proves the quality and support of sources that were retrieved, not global recall over pages that an opaque `search_web` backend never surfaced. State coverage limits honestly rather than claiming exhaustiveness on the open web.

**Conflicting quantitative sources & cross-boundary splicing:** compare what each measured, the covered time period, the population or sample, the denominator, and whether the search queries themselves pre-filtered for a guessed range before picking a number or combining metrics. Never splice metrics or findings measured on an older generation, different jurisdiction, or narrower cohort onto a newer/different target entity without marking the boundary gap explicitly. If boundaries do not align, explain the discrepancy or preserve the conflict instead of averaging incompatible figures.

## 6. Coverage, Stopping States & Pre-Final Check

For **analytical questions**, track material subquestions, load-bearing claims, contradictions, and alternatives. For **enumerations**, establish the checkable set boundary, constraints, answer unit, time/source scope, and inclusion rules; if no checkable denominator exists, never say "all" or claim completeness.

Distinguish stopping states honestly (query/page/worker counts never prove coverage):

- **Sufficient:** material questions are answered responsibly within stated limits.
- **Saturated:** material questions are closed or visibly bounded, strong alternatives are weighed proportionally, and no concrete query is likely to change the conclusion.
- **Forced incomplete stop:** user stop, permission/sandbox wall, quota limit, or missing critical source halts progress before sufficiency.

**Pre-final check:** identify every load-bearing claim whose failure or narrower scope would alter the answer. Recheck each one directly against the read content for exact wording, date, version, conditions, and scope (no extra searches needed solely to look thorough). Confirm the draft did not invent causality, drop caveats or disagreements, place a URL beside a stronger claim than the text supports, or present a partial branch as complete.
