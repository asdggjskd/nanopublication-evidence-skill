#!/usr/bin/env python3
"""Deterministic structural checker for nanopublication-evidence results.

This tool checks serialization, contract fields, identifiers, and evidence links.
It cannot decide whether a quote scientifically supports an assertion.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

PREDICATES = {
    "has_value", "has_property", "uses", "evaluates", "compares_with",
    "higher_than", "lower_than", "equivalent_to", "no_significant_difference",
    "associated_with", "correlates_with", "causes", "increases", "decreases",
    "improves", "worsens", "inhibits", "activates", "binds_to", "expressed_in",
    "located_in", "part_of", "predicts", "proposes", "supports", "contradicts",
    "reports", "other",
}
SUPPORT_STATUSES = {"supported", "partially_supported", "unsupported", "contradicted"}
SUPPORT_ROLES = {"direct", "indirect", "contradicts"}
CONFIDENCE_LEVELS = {"high", "medium", "low"}
CLAIM_TYPES = {"observation", "author_interpretation", "inference"}
POLARITIES = {"positive", "negative"}
STATUSES = {"success", "partial", "unable_to_determine", "refused", "failed"}
PRECISE_LOCATORS = {
    "pdf_page", "printed_page", "section", "paragraph", "figure", "panel",
    "table", "row", "column", "caption", "field", "equation", "xml_path",
}
SOURCE_KEYS = ("source_id", "file", "title", "authors", "year", "version", "identifier", "url", "access")
SOURCE_ACCESS = {"read", "partially_read", "ocr_only", "unavailable"}
CONTRACT_METADATA = {
    "$schema", "$id", "title", "description", "type", "required",
    "properties", "fields", "additionalProperties", "definitions", "$defs",
}
TYPE_ALIASES = {
    "str": "string", "string": "string", "text": "string",
    "list": "array", "array": "array",
    "dict": "object", "object": "object", "map": "object",
    "float": "number", "number": "number", "numeric": "number",
    "int": "integer", "integer": "integer",
    "bool": "boolean", "boolean": "boolean",
    "null": "null", "any": "any", "unknown": "any",
}


def reject_constant(value: str) -> None:
    raise ValueError(f"non-standard JSON constant: {value}")


def load_json(path: Path) -> Any:
    text = path.read_text(encoding="utf-8-sig")
    return json.loads(text, parse_constant=reject_constant)


def normalized_types(spec: Any) -> set[str]:
    raw: Any = spec
    if isinstance(spec, dict):
        raw = spec.get("type", "any")
    if raw is None:
        return {"any"}
    values = raw if isinstance(raw, list) else [raw]
    answer: set[str] = set()
    for value in values:
        if isinstance(value, str):
            answer.add(TYPE_ALIASES.get(value.strip().lower(), value.strip().lower()))
    return answer or {"any"}


def matches_type(value: Any, expected: str) -> bool:
    if expected == "any":
        return True
    if expected == "null":
        return value is None
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected == "string":
        return isinstance(value, str)
    if expected == "array":
        return isinstance(value, list)
    if expected == "object":
        return isinstance(value, dict)
    return True


def find_field_spec(specs: Any, key: str) -> Any:
    """Find the contract spec for a field, including nested object properties."""
    if not isinstance(specs, dict):
        return None
    if key in specs:
        return specs[key]
    for child in specs.values():
        if isinstance(child, dict) and isinstance(child.get("properties"), dict):
            found = find_field_spec(child["properties"], key)
            if found is not None:
                return found
    return None


def uses_default_items(spec: Any, required_properties: set[str]) -> bool:
    """Extend unconstrained arrays/objects, but honor any explicit non-object item model."""
    if not normalized_types(spec).intersection({"array", "any"}):
        return False
    if not isinstance(spec, dict) or "items" not in spec:
        return True
    items = spec["items"]
    if not isinstance(items, dict):
        return False
    if not normalized_types(items).intersection({"object", "any"}):
        return False
    properties = items.get("properties")
    if properties is None:
        return True
    return isinstance(properties, dict) and required_properties.issubset(properties)


def has_precise_location(location: dict[str, Any]) -> bool:
    start = location.get("start_char")
    end = location.get("end_char")
    has_boundary = "start_char" in location or "end_char" in location
    valid_pair = (isinstance(start, int) and not isinstance(start, bool)
                  and isinstance(end, int) and not isinstance(end, bool)
                  and 0 <= start <= end)
    if has_boundary and not valid_pair:
        return False
    return valid_pair or any(location.get(key) is not None for key in PRECISE_LOCATORS)


def contract_predicates(specs: dict[str, Any]) -> set[str]:
    """A nested or top-level contract enum/const overrides the fallback vocabulary."""
    spec = find_field_spec(specs, "assertions")
    if isinstance(spec, dict) and isinstance(spec.get("items"), dict):
        properties = spec["items"].get("properties")
        if isinstance(properties, dict) and isinstance(properties.get("predicate"), dict):
            predicate_spec = properties["predicate"]
            enum = predicate_spec.get("enum")
            if isinstance(enum, list) and enum and all(isinstance(x, str) and x for x in enum):
                return set(enum)
            if isinstance(predicate_spec.get("const"), str) and predicate_spec["const"]:
                return {predicate_spec["const"]}
    return PREDICATES


def qualifiers_allow_null(specs: dict[str, Any]) -> bool:
    spec = find_field_spec(specs, "assertions")
    if isinstance(spec, dict) and isinstance(spec.get("items"), dict):
        properties = spec["items"].get("properties")
        if isinstance(properties, dict) and "qualifiers" in properties:
            return bool(normalized_types(properties["qualifiers"]).intersection({"null", "any"}))
    return False


def field_specs(contract: Any) -> tuple[dict[str, Any], set[str]]:
    """Read plain field maps, field lists, and object JSON schemas."""
    if isinstance(contract, list):
        specs: dict[str, Any] = {}
        required: set[str] = set()
        for item in contract:
            if isinstance(item, str):
                specs[item] = "any"
                required.add(item)
            elif isinstance(item, dict):
                name = item.get("name", item.get("field", item.get("key")))
                if isinstance(name, str) and name:
                    specs[name] = item
                    if item.get("required", True) is not False:
                        required.add(name)
        return specs, required
    if not isinstance(contract, dict):
        return {}, set()
    if isinstance(contract.get("properties"), dict):
        required = {x for x in contract.get("required", []) if isinstance(x, str)}
        return dict(contract["properties"]), required
    if "fields" in contract:
        return field_specs(contract["fields"])
    specs = {k: v for k, v in contract.items() if k not in CONTRACT_METADATA}
    return specs, set(specs)


def validate_value(
    value: Any,
    spec: Any,
    path: str,
    required: bool,
    status: str | None,
    errors: list[str],
    warnings: list[str],
) -> None:
    expected = normalized_types(spec)
    if not any(matches_type(value, item) for item in expected):
        errors.append(f"{path}: expected {sorted(expected)}, got {type(value).__name__}")
        return
    if not isinstance(spec, dict):
        return
    if isinstance(spec.get("enum"), list) and value not in spec["enum"]:
        errors.append(f"{path}: value is not in the contract enum")
    if "const" in spec and value != spec["const"]:
        errors.append(f"{path}: value does not match the contract const")
    minimums = (("minLength", str, len), ("minItems", list, len), ("minProperties", dict, len))
    for key, expected_type, measure in minimums:
        minimum = spec.get(key)
        if (isinstance(value, expected_type) and isinstance(minimum, int)
                and not isinstance(minimum, bool) and measure(value) < minimum):
            errors.append(f"{path}: violates {key}={minimum}")
    if isinstance(value, dict) and isinstance(spec.get("properties"), dict):
        child_required = {x for x in spec.get("required", []) if isinstance(x, str)}
        for key, child_spec in spec["properties"].items():
            child_path = f"{path}.{key}"
            if key not in value:
                if key in child_required:
                    errors.append(f"{child_path}: missing required field")
                continue
            validate_value(value[key], child_spec, child_path, key in child_required, status, errors, warnings)
    if isinstance(value, list) and "items" in spec:
        for index, item in enumerate(value):
            validate_value(item, spec["items"], f"{path}[{index}]", False, status, errors, warnings)


def find_assertions(value: Any) -> Any:
    if isinstance(value, dict):
        if "assertions" in value:
            return value["assertions"]
        for key in ("answer", "main_result", "result", "nanopublication", "knowledge"):
            if key in value and isinstance(value[key], dict):
                found = find_assertions(value[key])
                if found is not None:
                    return found
    return None


def uses_default_assertion_model(specs: dict[str, Any], result: dict[str, Any]) -> bool:
    """Extend an unconstrained array, but never override a declared item model."""
    spec = find_field_spec(specs, "assertions")
    if spec is None:
        return find_assertions(result) is not None
    return uses_default_items(spec, {"id", "statement", "subject", "predicate", "object", "evidence"})


def resolve_concept(
    result: dict[str, Any], specs: dict[str, Any], canonical: str, aliases: tuple[str, ...]
) -> tuple[str | None, Any]:
    for key in (canonical, *aliases):
        if key in result or key in specs:
            return key, result.get(key)
    return None, None


def validate_assertions(
    assertions: Any,
    source_ids: set[str],
    predicates: set[str],
    allow_null_qualifiers: bool,
    errors: list[str],
    warnings: list[str],
) -> int:
    if assertions is None:
        return 0
    if not isinstance(assertions, list):
        errors.append(f"assertions: expected array, got {type(assertions).__name__}")
        return 0
    assertion_ids: set[str] = set()
    evidence_ids: set[str] = set()
    statements: dict[str, str] = {}
    truth_conditions: dict[str, str] = {}
    for index, assertion in enumerate(assertions):
        path = f"assertions[{index}]"
        if not isinstance(assertion, dict):
            errors.append(f"{path}: expected object")
            continue
        assertion_id = assertion.get("id")
        if not isinstance(assertion_id, str) or not assertion_id.strip():
            errors.append(f"{path}.id: missing non-empty string")
            assertion_id = path
        elif assertion_id in assertion_ids:
            errors.append(f"{path}.id: duplicate {assertion_id!r}")
        assertion_ids.add(assertion_id)
        for key in ("statement", "predicate", "support_status", "confidence", "confidence_basis"):
            if not isinstance(assertion.get(key), str) or not assertion.get(key).strip():
                errors.append(f"{path}.{key}: missing non-empty string")
        for key in ("subject", "object"):
            if not isinstance(assertion.get(key), dict):
                errors.append(f"{path}.{key}: expected object")
            elif not isinstance(assertion[key].get("label"), str) or not assertion[key]["label"].strip():
                errors.append(f"{path}.{key}.label: missing non-empty string")
        if "qualifiers" not in assertion:
            errors.append(f"{path}.qualifiers: missing scope object")
        elif assertion["qualifiers"] is None and allow_null_qualifiers:
            pass
        elif not isinstance(assertion.get("qualifiers"), dict):
            errors.append(f"{path}.qualifiers: expected object; use an empty object only when no scope qualifier exists")
        predicate = assertion.get("predicate")
        if isinstance(predicate, str) and predicate not in predicates:
            errors.append(f"{path}.predicate: value {predicate!r} is outside the active contract/fallback vocabulary")
        if predicate == "other" and not str(assertion.get("predicate_verbatim", "")).strip():
            errors.append(f"{path}.predicate_verbatim: required when predicate is 'other'")
        if assertion.get("support_status") not in SUPPORT_STATUSES:
            errors.append(f"{path}.support_status: invalid value")
        if assertion.get("confidence") not in CONFIDENCE_LEVELS:
            errors.append(f"{path}.confidence: expected high/medium/low")
        if assertion.get("claim_type") not in CLAIM_TYPES:
            errors.append(f"{path}.claim_type: expected observation/author_interpretation/inference")
        if assertion.get("polarity") not in POLARITIES:
            errors.append(f"{path}.polarity: expected positive/negative")
        statement = assertion.get("statement")
        if isinstance(statement, str) and statement.strip():
            key = re.sub(r"\s+", " ", statement.strip()).casefold()
            if key in statements:
                warnings.append(f"{path}.statement: possible duplicate of {statements[key]}")
            else:
                statements[key] = str(assertion_id)
        truth_key = json.dumps(
            [assertion.get("subject"), assertion.get("predicate"), assertion.get("object"),
             assertion.get("polarity"), assertion.get("qualifiers", {})],
            ensure_ascii=False, sort_keys=True, separators=(",", ":"),
        )
        if truth_key in truth_conditions:
            warnings.append(f"{path}: identical scoped subject/predicate/object as {truth_conditions[truth_key]}; merge or explain")
        else:
            truth_conditions[truth_key] = str(assertion_id)
        evidence = assertion.get("evidence")
        if not isinstance(evidence, list):
            errors.append(f"{path}.evidence: expected array")
            continue
        support_status = assertion.get("support_status")
        if support_status in {"supported", "partially_supported", "contradicted"} and not evidence:
            errors.append(f"{path}.evidence: at least one item required for {support_status}")
        if support_status == "unsupported" and evidence:
            warnings.append(f"{path}: unsupported assertion has evidence; verify the status semantics")
        evidence_roles: set[str] = set()
        for evidence_index, item in enumerate(evidence):
            evidence_path = f"{path}.evidence[{evidence_index}]"
            if not isinstance(item, dict):
                errors.append(f"{evidence_path}: expected object")
                continue
            evidence_id = item.get("evidence_id")
            if not isinstance(evidence_id, str) or not evidence_id.strip():
                errors.append(f"{evidence_path}.evidence_id: missing non-empty string")
            elif evidence_id in evidence_ids:
                errors.append(f"{evidence_path}.evidence_id: duplicate {evidence_id!r}")
            else:
                evidence_ids.add(evidence_id)
            source_id = item.get("source_id")
            if not isinstance(source_id, str) or source_id not in source_ids:
                errors.append(f"{evidence_path}.source_id: unresolved source {source_id!r}")
            if not isinstance(item.get("quote"), str) or not item["quote"].strip():
                errors.append(f"{evidence_path}.quote: missing non-empty source text")
            location = item.get("location")
            if not isinstance(location, dict) or not location:
                errors.append(f"{evidence_path}.location: expected non-empty object")
            else:
                if not location.get("file"):
                    errors.append(f"{evidence_path}.location.file: missing filename")
                if not has_precise_location(location):
                    errors.append(f"{evidence_path}.location: add a page, paragraph, section, figure/table, field, equation, computed offsets, or a valid start_char/end_char pair")
            role = item.get("support")
            evidence_roles.add(role)
            if role not in SUPPORT_ROLES:
                errors.append(f"{evidence_path}.support: expected direct/indirect/contradicts")
            if not isinstance(item.get("extraction"), str) or not item["extraction"].strip():
                errors.append(f"{evidence_path}.extraction: missing actual extraction method")
        if support_status == "contradicted" and "contradicts" not in evidence_roles:
            warnings.append(f"{path}: contradicted status has no evidence marked 'contradicts'")
        if support_status == "supported" and "contradicts" in evidence_roles:
            warnings.append(f"{path}: supported assertion also has contradicting evidence; check conflict handling")
    return len(assertions)


def normalized_source_text(text: str) -> str:
    """Whitespace-only comparison; case, punctuation, spelling, and hyphens remain significant."""
    return re.sub(r"\s+", " ", text).strip()


def verify_source_quotes(
    assertions: Any,
    sources: Any,
    materials: Path | None,
    errors: list[str],
    warnings: list[str],
) -> dict[str, Any]:
    """Verify direct text quotes when the actual source can be read without inference."""
    report: dict[str, Any] = {"enabled": materials is not None, "verified": 0, "skipped": 0,
                              "mismatched": 0, "sources_read": 0}
    if materials is None:
        return report
    if not isinstance(assertions, list) or not isinstance(sources, list):
        warnings.append("quote verification: default assertions/sources arrays are unavailable; skipped")
        return report
    root = materials.resolve()
    if not root.is_dir():
        warnings.append(f"quote verification: materials directory is unavailable: {materials}")
        return report
    source_by_id = {source.get("source_id"): source for source in sources
                    if isinstance(source, dict) and isinstance(source.get("source_id"), str)}
    text_cache: dict[Path, str | None] = {}
    warned: set[str] = set()

    def warn_once(key: str, message: str) -> None:
        if key not in warned:
            warned.add(key)
            warnings.append(message)

    def resolve_source(filename: str) -> Path | None:
        supplied = Path(filename)
        candidate = supplied if supplied.is_absolute() else root / supplied
        resolved = candidate.resolve()
        try:
            resolved.relative_to(root)
        except ValueError:
            warn_once(f"outside:{filename}", f"quote verification: source is outside materials root; skipped: {filename}")
            return None
        if resolved.is_file():
            return resolved
        matches = [path for path in root.rglob(supplied.name) if path.is_file()] if supplied.name else []
        if len(matches) == 1:
            resolved_match = matches[0].resolve()
            try:
                resolved_match.relative_to(root)
            except ValueError:
                warn_once(f"outside:{filename}", f"quote verification: resolved source is outside materials root; skipped: {filename}")
                return None
            return resolved_match
        warn_once(f"missing:{filename}", f"quote verification: source file not uniquely found; skipped: {filename}")
        return None

    def read_source(path: Path) -> str | None:
        if path in text_cache:
            return text_cache[path]
        suffix = path.suffix.lower()
        text = None
        try:
            if suffix in {".txt", ".md", ".json", ".jsonl", ".csv", ".tsv", ".xml", ".html"}:
                text = path.read_text(encoding="utf-8-sig")
            elif suffix == ".pdf":
                executable = shutil.which("pdftotext")
                if executable:
                    completed = subprocess.run([executable, str(path), "-"], stdout=subprocess.PIPE,
                                               stderr=subprocess.PIPE, check=False, timeout=45)
                    if completed.returncode == 0:
                        text = completed.stdout.decode("utf-8", "replace")
                    else:
                        detail = completed.stderr.decode("utf-8", "replace").strip()[:200]
                        warn_once(f"pdf:{path}", f"quote verification: pdftotext failed for {path.name}: {detail}")
                else:
                    warn_once("pdftotext", "quote verification: pdftotext unavailable; PDF quotes need manual source search")
            else:
                warn_once(f"suffix:{path}", f"quote verification: unsupported direct-text source type; skipped: {path.name}")
        except (OSError, UnicodeError, subprocess.SubprocessError) as exc:
            warn_once(f"read:{path}", f"quote verification: cannot read {path.name}: {exc}")
        text_cache[path] = normalized_source_text(text) if text is not None else None
        return text_cache[path]

    for assertion in assertions:
        if not isinstance(assertion, dict):
            continue
        evidence_items = assertion.get("evidence", [])
        if not isinstance(evidence_items, list):
            continue
        for evidence in evidence_items:
            if not isinstance(evidence, dict):
                continue
            if str(evidence.get("extraction", "")).strip().lower() != "text":
                report["skipped"] += 1
                continue
            source_id = evidence.get("source_id")
            source = source_by_id.get(source_id) if isinstance(source_id, str) else None
            if not isinstance(source, dict) or not isinstance(source.get("file"), str):
                report["skipped"] += 1
                warn_once(f"source:{evidence.get('source_id')}", "quote verification: unresolved source metadata; skipped")
                continue
            access = source.get("access")
            if isinstance(access, str) and access in {"ocr_only", "unavailable"}:
                report["skipped"] += 1
                continue
            path = resolve_source(source["file"])
            if path is None:
                report["skipped"] += 1
                continue
            text = read_source(path)
            raw_quote = evidence.get("quote")
            if not isinstance(raw_quote, str):
                report["skipped"] += 1
                continue
            normalized_quote = normalized_source_text(raw_quote)
            if text is None or not text or not normalized_quote:
                report["skipped"] += 1
                continue
            if normalized_quote not in text:
                report["mismatched"] += 1
                errors.append(f"evidence {evidence.get('evidence_id')}: quote not found in {source['file']} using whitespace-only matching")
            else:
                report["verified"] += 1
    report["sources_read"] = sum(value is not None for value in text_cache.values())
    return report


def run(case: Any, result: Any, materials: Path | None = None) -> tuple[dict[str, Any], int]:
    errors: list[str] = []
    warnings: list[str] = []
    if not isinstance(case, dict):
        errors.append("case: expected JSON object")
        case = {}
    if not isinstance(result, dict):
        errors.append("result: expected JSON object")
        result = {}
    if "case_id" not in case:
        errors.append("case.case_id: missing input identifier")
    elif "case_id" not in result:
        errors.append("result.case_id: missing")
    elif result["case_id"] != case["case_id"] or type(result["case_id"]) is not type(case["case_id"]):
        errors.append("result.case_id: does not exactly match input case_id")

    contract = case.get("output_contract")
    if contract is None:
        warnings.append("case.output_contract: absent; checked only the default evidence structure")
    specs, required = field_specs(contract)
    declared_status = result.get("status", result.get("run_status", result.get("execution_status")))
    if isinstance(declared_status, dict):
        declared_status = declared_status.get("value", declared_status.get("code"))
    for key, spec in specs.items():
        if key not in result:
            errors.append(f"result.{key}: missing original output_contract field")
            continue
        validate_value(result[key], spec, f"result.{key}", key in required, declared_status, errors, warnings)

    status_key, status_value = resolve_concept(result, specs, "status", ("run_status", "execution_status"))
    if status_key is None:
        errors.append("status: no contract-equivalent machine-readable run status found")
        status = None
    else:
        status = status_value
        if isinstance(status, dict):
            status = status.get("value", status.get("code"))
        if not isinstance(status, str) or not status.strip():
            errors.append(f"{status_key}: missing machine-readable status string")
            status = None
        elif status not in STATUSES:
            warnings.append(f"{status_key}: non-default value {status!r}; verify against the original contract")

    concept_aliases = {
        "sources": ("source_metadata", "provenance"),
        "uncertainty": ("uncertainties", "limitations", "unknowns"),
        "change_records": ("changes", "revision_history", "change_log"),
    }
    resolved: dict[str, tuple[str | None, Any]] = {}
    for canonical, aliases in concept_aliases.items():
        key, value = resolve_concept(result, specs, canonical, aliases)
        resolved[canonical] = (key, value)
        if key is None:
            errors.append(f"{canonical}: no contract-equivalent field found")
        elif value is None:
            runtime_spec = specs.get(key)
            if runtime_spec is None or not normalized_types(runtime_spec).intersection({"null", "any"}):
                errors.append(f"{key}: required runtime field is missing")
        elif key == canonical and key not in specs and not isinstance(value, list):
            errors.append(f"{key}: default expects array, got {type(value).__name__}")

    default_model = uses_default_assertion_model(specs, result)
    source_key, source_value = resolved["sources"]
    sources = source_value if source_key is not None else []
    source_ids: set[str] = set()
    source_spec = specs.get(source_key) if source_key is not None else None
    default_source_model = (source_key is not None and
                            (source_spec is None or uses_default_items(source_spec, {"source_id", "file"})))
    if isinstance(sources, list):
        for index, source in enumerate(sources):
            path = f"{source_key}[{index}]"
            if not isinstance(source, dict):
                if default_source_model:
                    errors.append(f"{path}: expected object")
                continue
            source_id = source.get("source_id")
            if isinstance(source_id, str) and source_id.strip():
                if source_id in source_ids:
                    errors.append(f"{path}.source_id: duplicate {source_id!r}")
                else:
                    source_ids.add(source_id)
            elif default_source_model:
                errors.append(f"{path}.source_id: missing non-empty string")
            if default_source_model:
                for key in SOURCE_KEYS:
                    if key not in source:
                        errors.append(f"{path}.{key}: missing default source metadata key")
                if not isinstance(source.get("file"), str) or not source["file"].strip():
                    errors.append(f"{path}.file: missing actual source filename")
                if not isinstance(source.get("authors"), list) or not all(isinstance(x, str) for x in source.get("authors", [])):
                    errors.append(f"{path}.authors: expected an array of strings")
                if source.get("year") is not None and not isinstance(source.get("year"), (str, int)):
                    errors.append(f"{path}.year: expected string/integer/null")
                if source.get("access") not in SOURCE_ACCESS:
                    errors.append(f"{path}.access: expected read/partially_read/ocr_only/unavailable")
    elif sources is not None and default_source_model:
        errors.append(f"{source_key}: expected array when using the default evidence structure")

    assertions = find_assertions(result) if default_model else None
    assertion_count = (validate_assertions(assertions, source_ids, contract_predicates(specs),
                                           qualifiers_allow_null(specs), errors, warnings)
                       if default_model else 0)
    if not default_model:
        custom_assertions = find_assertions(result)
        if isinstance(custom_assertions, list):
            assertion_count = len(custom_assertions)
        else:
            for key in ("claims", "nanopublications", "assertions"):
                if isinstance(result.get(key), list):
                    assertion_count = len(result[key])
                    break
    if status == "success" and isinstance(assertions, list) and not assertions:
        warnings.append("status is success but assertions is empty; valid only if the task requested no assertions")
    changes = resolved["change_records"][1]
    if status == "success" and not changes:
        warnings.append("status is success but change_records is empty")
    quote_report = verify_source_quotes(assertions, sources, materials if default_model else None, errors, warnings)
    report = {
        "status": "valid" if not errors else "invalid",
        "case_id": result.get("case_id"),
        "run_status": status,
        "assertion_count": assertion_count,
        "source_count": len(source_ids),
        "default_assertion_checks": default_model,
        "quote_verification": quote_report,
        "errors": errors,
        "warnings": warnings,
        "scope": "Structural, referential, and optional direct-text quote-presence checks only; scientific support requires source review. Custom assertion schemas receive contract validation but not default assertion-shape checks.",
    }
    return report, (1 if errors else 0)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True, type=Path, help="Input case.json")
    parser.add_argument("--result", required=True, type=Path, help="Result JSON to check")
    parser.add_argument("--materials", type=Path, help="Optional actual input root for direct-text quote verification")
    parser.add_argument("--report", type=Path, help="Optional path for the JSON check report")
    args = parser.parse_args()
    try:
        case = load_json(args.case)
        result = load_json(args.result)
        report, exit_code = run(case, result, materials=args.materials)
        rendered = json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
        if args.report:
            args.report.parent.mkdir(parents=True, exist_ok=True)
            args.report.write_text(rendered, encoding="utf-8", newline="\n")
        sys.stdout.write(rendered)
        return exit_code
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
        sys.stderr.write(f"checker input failure: {exc}\n")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
