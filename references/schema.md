# Result schema and field dictionary

The original `/input/case.json` `output_contract` is authoritative. Preserve its field names, nesting, required keys, types, and any requested additional serialization. The structure below is the default nanopublication extension when the contract does not already supply equivalent fields. Do not emit `output_contract` itself as a result field unless requested.

## Top-level result

| Field | JSON type | Meaning |
|---|---|---|
| `case_id` | string/number, exactly as input | Unmodified input identifier. |
| `answer` | contract-dependent | Direct requested answer or main product when the contract calls for it. |
| `assertions` | array of objects | Atomic assertions; use the contract's equivalent key when specified. |
| `sources` | array of objects | Provenance records referenced by evidence. |
| `status` | string | `success`, `partial`, `unable_to_determine`, `refused`, or `failed`, unless the contract defines another controlled status field. |
| `uncertainty` | array of objects | Specific missing evidence, conflicts, OCR/tool limitations, and manual takeover points. Use `[]` only when no concrete uncertainty remains. |
| `change_records` | array of objects | Actual saved revisions and corrections, in execution order. |

A default uncertainty item is `{"item":"assertion/source/field ID","reason":"specific gap","needed":"specific evidence or manual action"}`. For a source conflict, use `{"type":"conflict","assertion_ids":["a001","a002"],"evidence_ids":["e001","e002"],"reason":"exact disagreement","needed":"scope clarification or manual review"}`. A default change record is `{"sequence":1,"action":"saved_partial_result","reason":"actual reason"}`. Do not record actions that were not performed.

A contract-required field must be present with the declared type, but it is not automatically nonempty. Honor explicit `minItems`, `minLength`, `minProperties`, `enum`, and `const` constraints. An empty assertion collection can be valid when the requested scope contains no eligible conclusions; explain that scope in the main result or change record rather than inventing assertions.

## Assertion object

| Field | JSON type | Requirement |
|---|---|---|
| `id` | string | Stable unique ID such as `a001`. |
| `statement` | string | One self-contained, scoped, independently checkable statement; preserve source strength. |
| `subject` | object | `label` required; `identifier` optional or null when not supplied. |
| `predicate` | string | Contract-declared controlled vocabulary when supplied; otherwise the fallback vocabulary in `method.md`. |
| `predicate_verbatim` | string | Source relation wording; mandatory for `other`, otherwise retain when useful. |
| `object` | object | `label` and, where relevant, `value`, `unit`, `identifier`; use null rather than inventing. |
| `qualifiers` | object | Only applicable scope keys, such as `population`, `condition`, `method`, `dose`, `time`, `location`, `statistical_threshold`, or `study`. Use `{}` if none. |
| `polarity` | string | `positive` or `negative`; negation must also remain explicit in `statement`. |
| `claim_type` | string | `observation`, `author_interpretation`, or `inference`. |
| `evidence` | array of objects | One or more for supported/contradicted assertions; empty only for an explicitly unsupported verification claim. |
| `support_status` | string | `supported`, `partially_supported`, `unsupported`, or `contradicted`. |
| `confidence` | string | `high`, `medium`, or `low`; this rates evidence alignment, not universal truth. |
| `confidence_basis` | string | Concrete reason covering directness, completeness of qualifiers, extraction quality, and conflicts. |
| `related_assertions` | array | Optional IDs for causal/scope relations, merges, or conflicts; do not use it to hide compound assertions. |

### Confidence and support rules

- `supported` + `high`: direct evidence supports all load-bearing elements and essential qualifiers, with no unresolved extraction ambiguity.
- `supported` + `medium`: support is direct but a non-essential limitation remains, or necessary multiple spans jointly support the assertion.
- `partially_supported` + `medium`/`low`: some elements are supported but at least one load-bearing element remains unverified; name it in `confidence_basis`.
- `unsupported` + `low`: no adequate passage was found in the stated search scope; do not fabricate evidence.
- `contradicted` + `high`/`medium`: identified evidence conflicts with the claim; explain the conflict.
- `inference` must not receive `high` merely because its premises are direct. OCR ambiguity, unclear figure reading, and source conflicts lower alignment confidence only when they affect the specific assertion.

## Evidence object

| Field | JSON type | Requirement |
|---|---|---|
| `evidence_id` | string | Unique ID such as `e001`. |
| `source_id` | string | Must resolve to one item in `sources` or the contract-equivalent provenance collection. |
| `quote` | string | Exact source span after only disclosed whitespace/line-break normalization; no paraphrase presented as quote. For OCR, this is exact OCR output with `extraction=ocr`, not a claim that original typography was independently verified. |
| `location` | object | Enough information to return to the exact span. |
| `support` | string | `direct`, `indirect`, or `contradicts`. |
| `extraction` | string | `text`, `ocr`, `table`, `figure`, `xml`, or another actual method. |
| `normalization` | string | Optional; disclose only whitespace/line-break normalization applied to `quote`. Omit for unmodified text. |
| `reading_note` | string | Optional separate explanation of dehyphenation, OCR correction, translation, or visual interpretation; never substitute this text for the verbatim `quote`. |

`location` supports `file`, `pdf_page` (1-based physical PDF page), `printed_page`, `section`, `paragraph`, `figure`, `panel`, `table`, `row`, `column`, `caption`, `field`, `equation`, `xml_path`, and exact character offsets when actually computed. Character offsets require both `start_char` and `end_char` with `0 <= start_char <= end_char`. Include the relevant available fields; never guess an unavailable locator. For multi-span support, each span has its own complete evidence object.

When the checker is called with `--materials`, a readable direct-text `quote` must occur in the referenced source after whitespace-only normalization. OCR, figure, table, unavailable, or unreadable sources are reported as skipped rather than treated as automatically verified. Quote presence alone does not prove scientific support.

## Source object

| Field | JSON type | Requirement |
|---|---|---|
| `source_id` | string | Unique ID such as `src001`. |
| `file` | string | Actual supplied filename or relative material path. |
| `title` | string/null | Actual source title, if available. |
| `authors` | array of strings | Actual authors; use `[]` when unavailable and flag material traceability impact. |
| `year` | integer/string/null | Actual publication or version year as represented in the material. |
| `version` | string/null | Actual version, if available. |
| `identifier` | string/null | DOI or another genuine identifier; do not invent one. |
| `url` | string/null | Genuine source URL, if present or retrieved under task permissions. |
| `access` | string | `read`, `partially_read`, `ocr_only`, or `unavailable`. |

For the default model, include every listed source key even when its honest value is null or `[]`; this distinguishes a checked-but-unreported field from an omitted field. Contract-specific source schemas remain authoritative.

## Default shape (illustrative, not a formal-case answer)

```json
{
  "case_id": "synthetic-demo",
  "assertions": [
    {
      "id": "a001",
      "statement": "Under the synthetic demonstration condition, treatment X increased endpoint Y relative to control.",
      "subject": {"label": "treatment X", "identifier": null},
      "predicate": "increases",
      "predicate_verbatim": "increased",
      "object": {"label": "endpoint Y", "value": null, "unit": null, "identifier": null},
      "qualifiers": {"condition": "synthetic demonstration condition", "comparator": "control"},
      "polarity": "positive",
      "claim_type": "observation",
      "evidence": [
        {
          "evidence_id": "e001",
          "source_id": "src001",
          "quote": "Under the synthetic demonstration condition, treatment X increased endpoint Y relative to control.",
          "location": {"file": "synthetic.txt", "paragraph": 1},
          "support": "direct",
          "extraction": "text"
        }
      ],
      "support_status": "supported",
      "confidence": "high",
      "confidence_basis": "The single direct quote contains the subject, direction, endpoint, comparator, and condition.",
      "related_assertions": []
    }
  ],
  "sources": [
    {
      "source_id": "src001",
      "file": "synthetic.txt",
      "title": "Synthetic interface example; not a real publication",
      "authors": [],
      "year": null,
      "version": null,
      "identifier": null,
      "url": null,
      "access": "read"
    }
  ],
  "status": "success",
  "uncertainty": [],
  "change_records": [
    {"sequence": 1, "action": "saved_result", "reason": "Completed the synthetic demonstration."}
  ]
}
```

The JSON file itself must contain no Markdown fence, comments, trailing commas, NaN, or Infinity. Keep all requested translations, tables, or answer fields alongside this structure when required. If an editable diagram or other Office artifact is requested, also provide its real rendered PDF/PNG preview; never claim a preview that was not rendered.
