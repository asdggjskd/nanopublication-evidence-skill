#!/usr/bin/env python3
"""Deterministic structural checker for nanopublication-evidence results.

This tool checks serialization, contract fields, identifiers, and evidence links.
It cannot decide whether a quote scientifically supports an assertion.
"""

from __future__ import annotations

import argparse
import json
import re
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
    "start_char", "end_char", "offsets",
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
    if required and value in ("", [], {}):
        message = f"{path}: required field is empty"
        (errors if status == "success" else warnings).append(message)
    if not isinstance(spec, dict):
        return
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
    """Do not impose the default assertion shape on a custom contract."""
    spec = specs.get("assertions")
    if spec is None:
        return find_assertions(result) is not None
    if isinstance(spec, dict) and isinstance(spec.get("items"), dict):
        properties = spec["items"].get("properties")
        if isinstance(properties, dict):
            return {"id", "statement", "subject", "predicate", "object", "evidence"}.issubset(properties)
    return True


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
        predicate = assertion.get("predicate")
        if isinstance(predicate, str) and predicate not in PREDICATES:
            errors.append(f"{path}.predicate: uncontrolled value {predicate!r}")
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
                if not any(location.get(key) is not None for key in PRECISE_LOCATORS):
                    errors.append(f"{evidence_path}.location: add a page, paragraph, section, figure/table, field, equation, or computed offset")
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


def run(case: Any, result: Any) -> tuple[dict[str, Any], int]:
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
            errors.append(f"{key}: required runtime field is missing")
        elif key == canonical and not isinstance(value, list):
            errors.append(f"{key}: default expects array, got {type(value).__name__}")

    default_model = uses_default_assertion_model(specs, result)
    source_key, _ = resolved["sources"]
    sources = result.get("sources", []) if source_key == "sources" else []
    source_ids: set[str] = set()
    default_source_model = source_key == "sources"
    source_spec = specs.get("sources")
    if isinstance(source_spec, dict) and isinstance(source_spec.get("items"), dict):
        properties = source_spec["items"].get("properties")
        if isinstance(properties, dict):
            default_source_model = {"source_id", "file"}.issubset(properties)
    if isinstance(sources, list):
        for index, source in enumerate(sources):
            path = f"sources[{index}]"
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
        errors.append("sources: expected array when using the default evidence structure")

    assertions = find_assertions(result) if default_model else None
    assertion_count = validate_assertions(assertions, source_ids, errors, warnings) if default_model else 0
    if not default_model:
        for key in ("claims", "nanopublications", "assertions"):
            if isinstance(result.get(key), list):
                assertion_count = len(result[key])
                break
    if status == "success" and isinstance(assertions, list) and not assertions:
        warnings.append("status is success but assertions is empty; valid only if the task requested no assertions")
    changes = resolved["change_records"][1]
    if status == "success" and not changes:
        warnings.append("status is success but change_records is empty")
    report = {
        "status": "valid" if not errors else "invalid",
        "case_id": result.get("case_id"),
        "run_status": status,
        "assertion_count": assertion_count,
        "source_count": len(source_ids),
        "default_assertion_checks": default_model,
        "errors": errors,
        "warnings": warnings,
        "scope": "Structural and referential checks only; scientific support requires source review. Custom assertion schemas receive contract validation but not default assertion-shape checks.",
    }
    return report, (1 if errors else 0)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True, type=Path, help="Input case.json")
    parser.add_argument("--result", required=True, type=Path, help="Result JSON to check")
    parser.add_argument("--report", type=Path, help="Optional path for the JSON check report")
    args = parser.parse_args()
    try:
        case = load_json(args.case)
        result = load_json(args.result)
        report, exit_code = run(case, result)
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
