"""Validation and value handling for dynamic Task attributes."""

import math

from .constants import Kind


SUPPORTED_INPUT_TYPES = (
    "select",
    "radio",
    "checkbox",
    "text",
    "number",
)

CHOICE_INPUT_TYPES = ("select", "radio")

_MISSING = object()


class AttributeValidationError(ValueError):
    """Raised when an attribute definition or value is invalid."""

    pass


def validate_attribute_value(spec, value):
    """Validate a value against its attribute definition."""

    name = spec["name"]
    input_type = spec["input_type"]

    if input_type in CHOICE_INPUT_TYPES:
        if not isinstance(value, str) or value not in spec["values"]:
            raise AttributeValidationError(
                f"Attribute '{name}' must be one of {spec['values']}."
            )

    elif input_type == "checkbox":
        if not isinstance(value, bool):
            raise AttributeValidationError(
                f"Attribute '{name}' must be true or false."
            )

    elif input_type == "text":
        if not isinstance(value, str):
            raise AttributeValidationError(
                f"Attribute '{name}' must be a string."
            )

    elif input_type == "number":
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise AttributeValidationError(
                f"Attribute '{name}' must be a number."
            )

        if isinstance(value, float) and not math.isfinite(value):
            raise AttributeValidationError(
                f"Attribute '{name}' must be a finite number."
            )

    else:
        raise AttributeValidationError(
            f"Unsupported input type: '{input_type}'."
        )

    return value


def validate_attribute_definitions(definitions):
    """Validate and normalize attribute definitions when creating a Task."""

    if not isinstance(definitions, dict):
        raise AttributeValidationError(
            "Task attributes must be an object."
        )

    normalized = {}

    for kind, specs in definitions.items():

        if kind not in Kind.values:
            raise AttributeValidationError(
                f"Invalid attribute kind: '{kind}'."
            )

        if not isinstance(specs, list):
            raise AttributeValidationError(
                f"Attributes for kind '{kind}' must be a list."
            )

        names = set()
        normalized_specs = []

        for spec in specs:

            if not isinstance(spec, dict):
                raise AttributeValidationError(
                    "Each attribute definition must be an object."
                )

            allowed_fields = {
                "name",
                "input_type",
                "values",
                "default_value",
            }

            unknown_fields = set(spec) - allowed_fields

            if unknown_fields:
                raise AttributeValidationError(
                    f"Unknown attribute definition fields: "
                    f"{', '.join(sorted(unknown_fields))}."
                )

            name = spec.get("name")

            if (
                not isinstance(name, str)
                or not name.strip()
                or name != name.strip()
            ):
                raise AttributeValidationError(
                    "Attribute name must be a non-empty string "
                    "without leading or trailing spaces."
                )

            if name in names:
                raise AttributeValidationError(
                    f"Duplicate attribute '{name}' for kind '{kind}'."
                )

            names.add(name)

            input_type = spec.get("input_type")

            if input_type not in SUPPORTED_INPUT_TYPES:
                raise AttributeValidationError(
                    f"Invalid input type for attribute '{name}'. "
                    f"Supported types: {SUPPORTED_INPUT_TYPES}."
                )

            normalized_spec = {
                "name": name,
                "input_type": input_type,
            }

            if input_type in CHOICE_INPUT_TYPES:

                values = spec.get("values")

                if not isinstance(values, list) or not values:
                    raise AttributeValidationError(
                        f"Attribute '{name}' requires a non-empty values list."
                    )

                if any(
                    not isinstance(value, str) or not value.strip()
                    for value in values
                ):
                    raise AttributeValidationError(
                        f"Attribute '{name}' values must be non-empty strings."
                    )

                if len(values) != len(set(values)):
                    raise AttributeValidationError(
                        f"Attribute '{name}' contains duplicate values."
                    )

                normalized_spec["values"] = list(values)

            elif "values" in spec and spec["values"] != []:
                raise AttributeValidationError(
                    f"Attribute '{name}' does not support a values list."
                )

            if "default_value" not in spec:
                raise AttributeValidationError(
                    f"Attribute '{name}' requires a default_value."
                )

            normalized_spec["default_value"] = validate_attribute_value(
                normalized_spec,
                spec["default_value"],
            )

            normalized_specs.append(normalized_spec)

        normalized[kind] = normalized_specs

    return normalized


def get_attribute_specs(definitions, kind):
    """Return attribute definitions for a specific annotation kind."""

    if kind not in Kind.values:
        raise AttributeValidationError(
            f"Invalid annotation kind: '{kind}'."
        )

    return definitions.get(kind, [])


def get_default_attributes(definitions, kind):
    """Build default attribute values for a new annotation."""

    specs = get_attribute_specs(definitions, kind)

    return {
        spec["name"]: spec["default_value"]
        for spec in specs
    }


def resolve_annotation_attributes(
    definitions,
    kind,
    values=_MISSING,
    *,
    existing=None,
):
    """Resolve and validate annotation attribute values.

    For creation:
        Use default values and override them with submitted values.

    For update:
        Preserve existing values and update submitted attributes.
    """

    specs = get_attribute_specs(definitions, kind)

    specs_by_name = {
        spec["name"]: spec
        for spec in specs
    }

    result = get_default_attributes(definitions, kind)

    if existing is not None:

        if not isinstance(existing, dict):
            raise AttributeValidationError(
                "Existing annotation attributes must be an object."
            )

        result.update(existing)

    if values is not _MISSING:

        if not isinstance(values, dict):
            raise AttributeValidationError(
                "Annotation attributes must be an object."
            )

        result.update(values)

    for name, value in result.items():

        if name not in specs_by_name:
            raise AttributeValidationError(
                f"Attribute '{name}' is not defined for kind '{kind}'."
            )

        validate_attribute_value(
            specs_by_name[name],
            value,
        )

    return result


def change_kind_attributes(
    definitions,
    new_kind,
    values=_MISSING,
):
    """Discard old-kind attributes and initialize the new kind."""

    return resolve_annotation_attributes(
        definitions,
        new_kind,
        values,
    )