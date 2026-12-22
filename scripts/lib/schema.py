"""JSON Schema の一部（$ref, type, required, properties, items, enum, pattern）だけを扱う小さな検証器。

外部ライブラリを使わずに research/schema.json などを検証するためのもの。
未知のキーは誤字の可能性があるので警告として返す。
"""
from __future__ import annotations

import re

TYPES = {
    "object": dict,
    "array": list,
    "string": str,
    "boolean": bool,
    "number": (int, float),
    "integer": int,
}


def resolve(schema_root: dict, node: dict) -> dict:
    while "$ref" in node:
        ref = node["$ref"]
        if not ref.startswith("#/"):
            raise ValueError(f"未対応の $ref: {ref}")
        target = schema_root
        for part in ref[2:].split("/"):
            target = target[part]
        node = target
    return node


def validate(value, node: dict, schema_root: dict, path: str = "$"):
    """(errors, warnings) を返す。"""
    errors: list[str] = []
    warnings: list[str] = []
    node = resolve(schema_root, node)
    t = node.get("type")
    if t:
        py = TYPES[t]
        if isinstance(value, bool) and t in ("number", "integer"):
            errors.append(f"{path}: {t} であるべきです")
            return errors, warnings
        if not isinstance(value, py):
            errors.append(f"{path}: {t} であるべきです（実際は {type(value).__name__}）")
            return errors, warnings
    if "enum" in node and value not in node["enum"]:
        errors.append(f"{path}: {value!r} は許可されていません（{', '.join(map(str, node['enum']))}）")
    if "pattern" in node and isinstance(value, str) and not re.search(node["pattern"], value):
        errors.append(f"{path}: {value!r} が形式 {node['pattern']} に合いません")
    if isinstance(value, dict):
        for key in node.get("required", []):
            if key not in value:
                errors.append(f"{path}: 必須項目 '{key}' がありません")
        props = node.get("properties", {})
        for key, sub in value.items():
            if key in props:
                e, w = validate(sub, props[key], schema_root, f"{path}.{key}")
                errors += e
                warnings += w
            elif props and not key.startswith("_"):
                warnings.append(f"{path}: 定義にない項目 '{key}'（誤字の可能性）")
    if isinstance(value, list) and "items" in node:
        for i, item in enumerate(value):
            e, w = validate(item, node["items"], schema_root, f"{path}[{i}]")
            errors += e
            warnings += w
    return errors, warnings
