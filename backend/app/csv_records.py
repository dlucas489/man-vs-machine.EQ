"""Lossless CSV rows for nested record metadata, without opaque payload cells."""

import csv
import math

from .master_csv import MODEL_COLUMNS
from urllib.parse import quote, unquote

DIMENSIONS = ("valence", "arousal", "dominance")
SCORE_FIELDS = {
    **{f"normalized/{name}": short for name, short in zip(DIMENSIONS, ("V", "A", "D"))},
    **{
        f"raw/{name}": f"raw_{short}"
        for name, short in zip(DIMENSIONS, ("V", "A", "D"))
    },
}
SCORE_PATHS = {column: path for path, column in SCORE_FIELDS.items()}


def flatten(value, path=""):
    """Use explicit container/type headers so strings and numbers round-trip exactly."""
    if isinstance(value, dict):
        result = {f"{path} [dict]": "DICT"} if path else {}
        for key, item in value.items():
            child = f"{path}/{quote(key, safe='')}".lstrip("/")
            result.update(flatten(item, child))
        return result
    if isinstance(value, list):
        result = {f"{path} [list]": str(len(value))}
        for index, item in enumerate(value):
            result.update(flatten(item, f"{path}/{index}"))
        return result
    if path in SCORE_FIELDS:
        return {SCORE_FIELDS[path]: repr(float(value))}
    if value is None:
        return {f"{path} [null]": "NONE"}
    if isinstance(value, bool):
        return {f"{path} [bool]": str(value).lower()}
    if isinstance(value, int):
        return {f"{path} [int]": str(value)}
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError("CSV records require finite numbers")
        return {f"{path} [float]": repr(value)}
    if isinstance(value, str):
        # A present empty string differs from a column absent on this record type.
        return {
            f"{path} [str]": (
                "\\0"
                if value == ""
                else "\\" + value if value.startswith("\\") else value
            )
        }
    raise ValueError(f"Unsupported CSV value at {path}: {type(value).__name__}")


def inflate(row):
    result = {}
    fields = []
    for header, cell in row.items():
        if header in SCORE_PATHS:
            if cell not in (None, "", "NOT_APPLICABLE"):
                fields.append((SCORE_PATHS[header], "float", cell))
        elif header.endswith("]") and cell not in (None, ""):
            path, kind = header.rsplit(" [", 1)
            fields.append((path, kind[:-1], cell))
    for path, kind, cell in sorted(fields, key=lambda item: item[0].count("/")):
        if kind == "dict":
            value = {}
        elif kind == "list":
            value = [None] * int(cell)
        elif kind == "null":
            value = None
        elif kind == "bool":
            if cell not in ("true", "false"):
                raise ValueError(f"Invalid boolean in {path}")
            value = cell == "true"
        elif kind == "int":
            value = int(cell)
        elif kind == "float":
            value = float(cell)
            if not math.isfinite(value):
                raise ValueError(f"Invalid number in {path}")
        elif kind == "str":
            value = (
                "" if cell == "\\0" else cell[1:] if cell.startswith("\\\\") else cell
            )
        else:
            raise ValueError(f"Unknown CSV type: {kind}")
        parent = result
        parts = [unquote(part) for part in path.split("/")]
        for part in parts[:-1]:
            if isinstance(parent, list):
                parent = parent[int(part)]
            else:
                parent = parent.setdefault(part, {})
        key = int(parts[-1]) if isinstance(parent, list) else parts[-1]
        parent[key] = value
    return result


def read_records(path):
    with path.open(newline="", encoding="utf-8") as source:
        reader = csv.DictReader(source)
        if not reader.fieldnames or "record_type" not in reader.fieldnames:
            raise ValueError(f"Not a study detail CSV: {path}")
        return [(row["record_type"], inflate(row)) for row in reader]


def record_rows(records):
    rows = []
    for category, record in records:
        row = {"record_type": category, **flatten(record)}
        row["rater_id"] = (
            "Gtruth"
            if category == "reference"
            else record.get(
                "csv_rater_id", MODEL_COLUMNS.get(record.get("model"), "NOT_APPLICABLE")
            )
        )
        row["status"] = "OK" if "normalized" in record else "NOT_APPLICABLE"
        if record.get("outside_unit_interval"):
            row["status"] = "OUT_OF_RANGE"
        for field in SCORE_PATHS:
            row.setdefault(field, "NOT_APPLICABLE")
        rows.append(row)
    first = [
        "record_type",
        "id [str]",
        "rater_id",
        "status",
        "V",
        "A",
        "D",
        "raw_V",
        "raw_A",
        "raw_D",
    ]
    columns = first + sorted({key for row in rows for key in row} - set(first))
    return columns, rows
