# Extraction and alignment method

This file defines the reusable decision rules for version 2.1. It is original task methodology, not extracted from any formal evaluation case. Apply it only within the scope requested by the current task.

## 1. Assertion granularity

An assertion is atomic when it has one dominant subject, one relation, one object or value, and one independently testable truth condition under an explicit scope.

- Split coordinated clauses when either conjunct could be false while the other remains true.
- Split claims about different entities, endpoints, time points, populations, or experimental conditions.
- Represent a causal relation as one assertion, but separately represent additional outcomes or mechanisms stated in the same sentence.
- Do not split a numeric value from its unit, uncertainty, denominator, or comparator when removing them changes the claim.
- Preserve negation, statistical non-significance, hedges such as “may” or “suggests”, and attribution such as “the authors propose”.
- Distinguish `observation` (reported measurement/result), `author_interpretation` (the paper's interpretation), and `inference` (new inference by the Agent). Do not emit an Agent inference as a paper finding.

Use a coverage-first two-pass review. Before finalizing extraction, create a working ledger whose rows correspond to requested questions, sections, paragraphs, tables, or figures—not to an arbitrary assertion quota. Each row records the source location, eligible candidate conclusions, and one disposition:

- `emitted`: one or more assertion IDs cover the candidate;
- `answered_in_main_product`: a requested answer/translation field covers it without an added assertion;
- `excluded_by_scope`: the actual task excludes it, with a short reason;
- `unresolved`: the material is missing, ambiguous, or insufficient, with the exact gap.

In the first review, find omitted eligible conclusions, including negative, null, hedged, and attributed findings. In the second, split assertions that still contain two independent truth conditions. Reconcile every ledger row before completion. Coverage and atomicity determine the assertion count; entity mentions and citation-only statements do not become findings unless the task requests attributed claims.

## 2. Controlled predicate vocabulary

Choose the narrowest relation warranted by the evidence. Preserve the source wording in `predicate_verbatim`. If the original contract declares a predicate enum or another controlled vocabulary, that vocabulary takes precedence over the fallback table below; do not reject or rewrite a contract-valid value merely because it is absent from this table.

| Predicate | Intended relation and boundary |
|---|---|
| `has_value` | Entity has a reported numerical/categorical value; keep unit and conditions in the object/qualifiers. |
| `has_property` | Entity has a qualitative property not better captured by a narrower relation. |
| `uses` | Study, method, or system uses a material, instrument, dataset, or procedure. |
| `evaluates` | Study evaluates an intervention, method, exposure, or endpoint; no outcome direction implied. |
| `compares_with` | A comparison is reported without a supported direction or superiority claim. |
| `higher_than` | First entity/value is higher than the comparator under the stated scope. |
| `lower_than` | First entity/value is lower than the comparator under the stated scope. |
| `equivalent_to` | Equivalence is explicitly supported; do not use merely because a difference is non-significant. |
| `no_significant_difference` | The source reports no statistically significant difference; retain test, threshold, and comparator when given. |
| `associated_with` | Association without a justified causal claim; direction is not implied. |
| `correlates_with` | Statistical correlation; retain sign and coefficient when reported. |
| `causes` | Explicit causal claim supported by the study design or attributed wording; never infer it from association alone. |
| `increases` | Subject increases the object/endpoint; do not use for a merely higher observed group value. |
| `decreases` | Subject decreases the object/endpoint; do not use for a merely lower observed group value. |
| `improves` | Subject improves a defined outcome according to the source's direction of benefit. |
| `worsens` | Subject worsens a defined outcome according to the source's direction of harm. |
| `inhibits` | Subject inhibits a process, target, or entity. |
| `activates` | Subject activates a process, target, or entity. |
| `binds_to` | Molecular or material binding interaction. |
| `expressed_in` | Gene, protein, or marker expression in a tissue, cell, or condition. |
| `located_in` | Physical or anatomical location. |
| `part_of` | Composition or membership relation. |
| `predicts` | A variable predicts an outcome; do not imply causation. |
| `proposes` | Authors propose a model, mechanism, method, or explanation. |
| `supports` | Evidence supports a conclusion; identify both evidence and conclusion. |
| `contradicts` | Evidence conflicts with another scoped assertion or source. |
| `reports` | Attribution relation for a source-reported fact when no narrower predicate fits. |
| `other` | No controlled relation fits; `predicate_verbatim` is mandatory and the relation remains reviewable. |

For `higher_than`, `lower_than`, `increases`, and `decreases`, check direction against the actual subject and comparator. For non-significance, never write “equivalent”, “no effect”, or “safe” unless the source supports that stronger statement.

## 3. Minimal sufficient evidence

Evidence is sufficient only when the quoted material supports every load-bearing element of the assertion. It is minimal when removing irrelevant surrounding clauses does not remove support. Before accepting an evidence set, explicitly check the subject, relation, object/value, direction, polarity, attribution, and essential qualifiers against the quote; a topic match is not enough.

1. Locate the sentence or smallest contiguous clause containing the relation and its essential qualifiers.
2. If the subject is resolved elsewhere, add a second evidence item for the definition, abbreviation, figure label, or table header.
3. For table-derived assertions, quote the relevant header and cell text exactly as extracted and locate table, row, and column. Inspect the rendered table when extraction order is ambiguous.
4. For figure-derived assertions, bind caption text and/or the precise panel, axis, legend, and visual feature. Distinguish reading a figure from the authors' textual interpretation.
5. Keep noncontiguous passages as separate evidence objects with separate locators. `support=indirect` requires a short `confidence_basis` explaining the necessary inference.
6. A quote that merely mentions the same entities is not evidence for the relation. A citation to another paper is provenance context, not direct evidence for the current paper's result unless the task concerns attributed claims.
7. Preserve the extracted source exactly in `quote`, apart from disclosed whitespace/line-break normalization. Keep dehyphenated readings, OCR corrections, and translations in a separate explanation rather than silently changing the quote. For OCR, quote the actual OCR output and disclose that original typography was not independently verified.
8. Use only locators actually observed or computed. A character range requires both `start_char` and `end_char`, with `0 <= start_char <= end_char`; a single boundary does not delimit an exact span.
9. Before export, search every direct-text quote in the actual source after whitespace-only normalization. The optional checker `--materials` mode automates this presence check for readable text files and PDF text extracted by `pdftotext`; it does not establish scientific sufficiency. Skip OCR, figure, table, unavailable, or unreadable sources with a concrete warning and perform a manual source search when possible. A verified mismatch requires correction or an honest status/confidence downgrade, not silent normalization.

When the source text and a figure/table conflict, retain both observations with their own evidence, mark the conflict in `uncertainty`, and do not resolve it by preference.

## 4. Provenance and identifiers

Create one source record per actual material or explicitly used external source. Record filename, title, authors, publication year, version, DOI or other identifier, and URL only when present or verified in the material. Use `null` for an unavailable scalar and add a targeted uncertainty item when it affects traceability. Never supply likely metadata from memory.

Assertion IDs are stable within the output. Evidence IDs are unique and linked to exactly one `source_id`; assertions reference their evidence directly. If the requested serialization uses RDF/JSON-LD, use real identifiers from the input or explicitly generated local identifiers, and preserve the same links in `result.json`.

## 5. Deduplication and conflicts

Normalize case, surrounding whitespace, and trivial formatting only for comparison. Two assertions may merge only if their subject, controlled relation, object/value, polarity, and every scope qualifier express the same truth condition. Keep all supporting evidence after merging. Synonymy alone is insufficient when population, method, time, dose, source version, or attribution differs.

Do not merge contradictory values. Scope them if the materials explain the difference; otherwise mark `conflict` with both assertion IDs and source locations.

## 6. Failure handling

| Condition | Required handling |
|---|---|
| Missing or unreadable input | Save a contract-shaped result. Use `partial` when some requested work is usable and `unable_to_determine` when the sole necessary material is absent/unreadable; use `failed` only for an execution failure. Identify the path and manual action needed. |
| Scanned PDF without usable text | Render/OCR necessary pages if available; label OCR evidence and uncertainty. Otherwise return partial or unable-to-determine, not guessed quotes. |
| Evidence spans figure/table and prose | Use separate evidence objects and locations; inspect the rendered region when needed. |
| No supporting passage for a supplied claim | Mark `unsupported`; retain the claim only for verification tasks and explain the search scope. |
| Evidence contradicts a claim | Mark `contradicted`, bind the contradicting quote, and avoid reporting the claim as established. |
| Required output field has no evidence | Preserve the field and type; use the contract's honest empty/null representation and explain the specific gap. |
| Optional checker unavailable/fails | Keep the saved answer, perform manual checks, and disclose only the concrete unverified checks. |
| Source metadata unavailable | Leave it null/empty as appropriate and record the traceability limitation. |

## 7. Final reconciliation and runtime discipline

Reconcile the coverage ledger against the saved result rather than relying on a general impression of completeness. Every requested item must map to an assertion ID, a main-product field, an explicit scope exclusion, or a targeted unresolved item. Then inspect each emitted assertion for residual compound truth conditions and each evidence set for missing load-bearing elements. Finally compare the saved JSON with the original contract, including nested fields, required constraints, enums, bookkeeping fields, and exact `case_id`.

Reuse the initial text extraction and location map for these audits. Avoid repeated whole-document reads and repeated checker runs; one coverage pass, targeted correction, and one final structural check normally suffice. Checkpoint the main product and result after each source or small batch so a timeout leaves a usable partial answer. More assertions, longer quotes, and extra files are not improvements unless they close a demonstrated coverage or alignment gap.

## 8. Scope, limits, and maintenance

The method aligns scientific statements to supplied evidence; it does not independently establish physical truth, reproduce experiments, or assign calibrated probabilities. Confidence labels describe evidence alignment, not the probability that a finding is universally true. External retrieval is optional and only allowed when the current task permits it; retrieved material must become a separate source record.

Maintain by changing rules only with a versioned synthetic regression covering positive extraction, missing material, insufficient evidence, conflicts, and a nearby non-trigger. The synthetic examples contain no formal-case content. Runtime files use UTF-8 and Skill-relative paths; the checker uses only the Python standard library and needs no installation.
