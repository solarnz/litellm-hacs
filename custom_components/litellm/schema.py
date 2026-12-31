"""Convert output schemas for the strict structured output format."""
# Documentation: https://platform.openai.com/docs/guides/structured-outputs

from typing import Any

# Providers reject the other formats that Home Assistant selectors use, such as
# `entity_id`.
_SUPPORTED_FORMATS = {
    "date",
    "date-time",
    "duration",
    "email",
    "hostname",
    "ipv4",
    "ipv6",
    "time",
    "uuid",
}


def adjust_schema(schema: dict[str, Any]) -> None:
    """Make a selector schema acceptable to strict providers.

    Every property has to be required, so optional ones become nullable.
    """
    if schema.get("format") not in _SUPPORTED_FORMATS:
        schema.pop("format", None)
    schema.pop("uniqueItems", None)

    if "items" in schema:
        adjust_schema(schema["items"])

    if "properties" not in schema:
        return

    schema.setdefault("additionalProperties", False)
    required = schema.setdefault("required", [])
    for name, prop in schema["properties"].items():
        adjust_schema(prop)
        if name in required:
            continue
        required.append(name)
        if "type" not in prop:
            schema["properties"][name] = {"anyOf": [prop, {"type": "null"}]}
            continue
        prop["type"] = [prop["type"], "null"]
        if "enum" in prop:
            prop["enum"] = [*prop["enum"], None]
