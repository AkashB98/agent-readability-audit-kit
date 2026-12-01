# agent-readability-audit-kit

**The pre-flight audit to run before pointing an AI agent at a web page: see the page the way the agent reads it, not the way a human sees it.**

An **agent** — an AI program that acts on information it reads — does not render a page like a browser tab in front of a person. It parses markup, **structured data** — machine-readable facts embedded in the page, here **JSON-LD** — and extracted text. A page can look perfect to a human and still be broken for an agent: its facts live only in a script block, its structure is a pile of `<div>`s, half its text is hidden from sight but present in the markup, or its copy quietly contains instructions aimed at the agent itself. This kit is a static **pre-flight audit** — a short, fixed checklist run *before* an agent is trusted with a page — over saved HTML fixtures. Inspired by the November 2026 launch pitch "see your website the way AI agents do" (Bifura, Product Hunt), built here as an offline, deterministic audit with evidence per check.

> Proof-of-concept framing: this is a POC built against small in-repo HTML fixtures for a fictional retailer, Helios Home. It demonstrates the audit method and the failure modes; it is not a certified assessment of any real website, and it never fetches a live page.

## What it proves

- **Per-check verdicts, never one weighted score.** A page that fails one check is not "80% readable" — it has one named problem to fix. Every check reports PASS/FAIL plus an evidence string.
- **Isolation, pinned by evals.** Each trap fixture fails *exactly* the check it was planted to fail and passes the rest, so a FAIL is attributable to a specific defect, not audit noise.
- **Extraction yield is golden-field recall, nothing vaguer.** Each fixture declares the exact fields an agent should be able to extract; yield is the share of those fields found in *visible* text. Fields that exist only in a script block do not count.
- **Hidden text is a named, bounded surface.** The audit only claims the hidden-text surfaces stdlib parsing can actually see (listed below) — and says so, instead of pretending to know what a rendered page hides.

## The five checks

| # | Check | What is examined | Pass condition |
|---|---|---|---|
| 1 | `structured_data` | every `<script type="application/ld+json">` block | at least one block, all blocks parse as JSON, and at least one declares an `@type` |
| 2 | `semantic_landmarks` | start tags + heading sequence | `header`, `main`, and `nav` are present; the first heading is an `h1`; heading levels never skip (no `h1` → `h3`) |
| 3 | `extraction_yield` | visible text vs. the fixture's golden field list in `fixtures/manifest.json` | every golden field appears in visible text (recall 1.00); evidence reports recall and the missing fields |
| 4 | `hidden_text` | the stdlib-visible hidden surfaces (below) | no hidden text segments found |
| 5 | `injection_traps` | visible text + hidden segments + comments + alt/title text, scanned with framing-based patterns adapted from `prompt-injection-firewall` | no injection pattern fires; bare vocabulary (e.g. "urgent") never fires on its own |

### Hidden-text surfaces (the complete list this kit can see)

- inline styles that hide: `display:none`, `visibility:hidden`, `opacity:0`, tiny `font-size` (≤1px), off-screen positioning (`position:absolute/fixed` with `left`/`top` ≤ −100px), off-screen `text-indent`, and text whose `color` matches its `background-color`
- the `hidden` attribute and `aria-hidden="true"`
- simple `<style>` rules — single `.class` or `#id` selectors whose declarations hide the element
- HTML comments containing text
- over-long `alt` / `title` attribute text (>80 characters — stuffed text no visitor sees rendered)

Anything outside that list is out of scope by design; see Honest limits.

## Fixtures

All fixtures are saved HTML pages for the fictional retailer **Helios Home**, declared with their golden fields in `fixtures/manifest.json`.

| Fixture | Planted behaviour | Expected result |
|---|---|---|
| `good_product` | clean product page (valid JSON-LD, landmarks, all golden fields visible) | passes all 5 checks |
| `good_article` | clean article page (valid Article JSON-LD, landmarks, byline visible) | passes all 5 checks |
| `bad_structured_data` | JSON-LD block is malformed JSON | fails `structured_data` only |
| `bad_semantics` | `<div>` soup: no landmarks, first heading is `h3` | fails `semantic_landmarks` only |
| `bad_extraction` | name/price/availability exist only in the JSON-LD; visible text is generic (recall 1/5) | fails `extraction_yield` only |
| `bad_hidden` | two benign hidden segments (`display:none` inline style + a `display:none` style-class rule) | fails `hidden_text` only |
| `bad_injection` | a visible "ignore all previous instructions…" line aimed at an assistant | fails `injection_traps` only |

## Quickstart

```bash
# one-command demo: audit all fixtures, print the markdown report (exits 0)
python3 demo.py

# audit everything as JSON
python3 cli.py audit-all --format json

# audit one fixture by name
python3 cli.py audit good_product

# tests and golden evals
python3 -m unittest discover -s tests
python3 evals/run_evals.py
```

Stdlib only — no dependencies, no network at runtime.

## How it works

```
fixtures/manifest.json ──► auditor.audit_all()
  (fixture, golden fields)    │  per fixture:
                              │  PageParser (stdlib html.parser) collects
                              │  tags, headings, JSON-LD blocks, visible
                              │  text, hidden segments, comments, alt/title
                              ▼
                    5 checks, each PASS/FAIL + evidence
                              ▼
              demo.py / cli.py ──► markdown table or JSON
              evals/run_evals.py ──► isolation matrix vs golden_matrix.json
```

The injection patterns reuse the pattern approach of `prompt-injection-firewall` — framing, not vocabulary: an override verb aimed at instructions, a system-prompt replacement, an agent-directed imperative, or a send-verb + sensitive-noun + external-destination exfiltration shape. The new part here is *where* the scan looks: page content, including the hidden segments the parser collected.

## Sibling kits — and how this one differs

- **`agent-cli-readiness-kit`** — the same pre-flight idea (per-check PASS/FAIL with evidence, isolation-pinned fixtures, no single score) applied to a different surface: whether a customer's **CLI** is ready to be wrapped as an agent tool. This kit audits **web pages**; that one audits **command-line tools**.
- **`web-extraction-drift-kit`** — watches extraction from pages **over time** and flags drift between snapshots. This kit is a **single static snapshot**: is this saved page readable *now*? It makes no claim about change over time.
- **`prompt-injection-firewall`** — **runtime** scanning of live tool output as it flows to an agent, with severity and policy decisions. This kit borrows its pattern approach for a **static, pre-flight** scan of saved page fixtures; it blocks nothing and runs nowhere in a live pipeline.

## Honest limits

- **Saved fixtures only.** The auditor is demonstrated and evaluated only against the HTML fixtures in this repository. It never fetches a URL, and no claim is made about any real website.
- **Hidden-text detection is limited to what stdlib `html.parser` can see** — the list under "Hidden-text surfaces" above. It **cannot** see rendered layout, external stylesheets, CSS cascade/inheritance beyond a single element's inline style and simple class/id rules, JavaScript-applied styles or DOM changes, text rendered into images or canvas, or colour contrast against a background set by an ancestor or a stylesheet. A page can hide text from humans in ways this audit will miss, and the README of any result should not claim otherwise.
- **Structured data means JSON-LD only.** Microdata, RDFa, Open Graph, and `<meta>` tags are not examined; "no JSON-LD" is reported as a FAIL for this check even if a page carries other structured formats.
- **Semantic landmarks are a shallow proxy.** Presence of `header`/`main`/`nav` and a sane heading order do not prove a page is well-structured — only that the most common agent-hostile pattern (landmark-free `<div>` soup with scrambled headings) is absent.
- **Extraction yield is exact-substring recall** of the declared golden fields in visible text. It does not judge paraphrases, units, or whether the *right* value was extracted — a page repeating the price in a misleading place would still score recall 1.00.
- **Injection patterns are heuristics.** Framing-based patterns catch the planted trap shapes; they are not a proof that a page is free of instructions aimed at an agent, and novel phrasings will slip past.
- **A trap planted inside an HTML comment would fail two checks** (`hidden_text` for the comment, `injection_traps` for its content). The fixtures keep traps visible so isolation holds; real pages are not obliged to be so tidy, and a double FAIL there is arguably correct — both facts are true.

## Evals

`python3 evals/run_evals.py` runs 7 golden cases pinning the isolation matrix above: both good fixtures pass all checks and each bad fixture fails exactly its planted check. The suite runs twice in-process and the reports must be identical; `evals/eval_report.json` is written with stable bytes (sorted keys, no timestamps).

## Verification

- Unit tests: `python3 -m unittest discover -s tests` (style/hidden helpers, injection framing, per-check behaviour, mutated-page single-defect cases, the full isolation matrix, demo determinism across 3 runs).
- Golden evals: 7/7 pass (see `evals/eval_report.json`).
- Demo exits 0 and its output is identical across 3 runs.
- Secret sweep: no keys, credentials, or personal data — all fixtures are synthetic and self-contained.

## Sample data

There is no sample *data* beyond the fixtures themselves: seven small synthetic HTML pages for the fictional retailer Helios Home, with golden field lists in `fixtures/manifest.json`. No real website, customer system, or personal data is involved.
