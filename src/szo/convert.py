"""String-to-value conversion: str, bool, int, float, str-only Literal, list, NamedTuple.

A list is written as a JSON array (``["a", "b"]``); a list of str, int or
float also as comma-separated text (``a,b``). A NamedTuple is written as a
JSON object, with one key per field. JSON values are type-checked strictly:
``"5"`` and ``true`` are not ints.

Callers pass non-empty strings; empty-value handling is the caller's job.
Call qualified — ``convert.to_int(...)``, ``convert.supports(...)`` — the
module name is part of each function's name.
"""

import json
import types
import typing

from typing import Literal, NamedTuple

from szo.text import get_choices_text, get_type_text

_TRUE_STRINGS = {"1", "t", "true", "yes", "on"}
_FALSE_STRINGS = {"0", "f", "false", "no", "off"}

_SCALAR_TYPES = (str, int, float, bool)
_LIST_ITEM_TYPES = (str, int, float)


class _Field(NamedTuple):
    name: str
    field_type: object  # wrappers stripped: Annotated[int, "text"] -> int, str | None -> str (+ is_optional)
    is_optional: bool


def is_named_tuple(target_type: object) -> bool:
    return isinstance(target_type, type) and issubclass(target_type, tuple) and hasattr(target_type, "_fields")


def supports(target_type: object) -> bool:
    """True when ``to_type`` can handle the type.

    Raises ``TypeError`` naming the field when a NamedTuple has a field of an unsupported type.
    """
    if target_type in _SCALAR_TYPES:
        return True
    if typing.get_origin(target_type) is Literal:
        # str-only choices: values to convert arrive as strings.
        return all(isinstance(choice, str) for choice in typing.get_args(target_type))
    if is_named_tuple(target_type):
        _get_fields(target_type)
        return True
    if typing.get_origin(target_type) is not list:
        return False
    args = typing.get_args(target_type)
    return len(args) == 1 and (args[0] in _LIST_ITEM_TYPES or is_named_tuple(args[0]) and supports(args[0]))


def _get_fields(tuple_type: type) -> list[_Field]:
    fields = []
    for name, type_hint in typing.get_type_hints(tuple_type, include_extras=True).items():
        field = _get_field(name, type_hint)
        if field is None or not supports(field.field_type):
            raise TypeError(f"{tuple_type.__name__}.{name}: unsupported field type {type_hint!r}")
        fields.append(field)
    return fields


def _get_field(name: str, type_hint: object) -> _Field | None:
    """None when the annotation is more than a type, a description and ``| None``."""
    is_optional = False
    while True:
        origin = typing.get_origin(type_hint)
        if origin is typing.Annotated:
            type_hint, *metadata = typing.get_args(type_hint)
            # Only a description: a marker such as Secret has no meaning inside a JSON value.
            if not all(isinstance(item, str) for item in metadata):
                return None
        elif origin is typing.Union or origin is types.UnionType:
            base_types = [arg for arg in typing.get_args(type_hint) if arg is not type(None)]
            if len(base_types) != 1:
                return None
            is_optional = True
            type_hint = base_types[0]
        else:
            return _Field(name, type_hint, is_optional)


def to_bool(value: str) -> bool:
    value_lower = value.strip().lower()
    if value_lower in _TRUE_STRINGS:
        return True
    if value_lower in _FALSE_STRINGS:
        return False
    raise ValueError(f"{value!r} is not a valid bool (use true/false)")


def to_int(value: str) -> int:
    try:
        return int(value.strip())
    except ValueError:
        raise ValueError(f"{value!r} is not a valid int") from None


def to_float(value: str) -> float:
    try:
        return float(value.strip())
    except ValueError:
        raise ValueError(f"{value!r} is not a valid float") from None


def to_type(value: str, target_type: object) -> object:
    if target_type is str:
        return value
    if target_type is bool:
        return to_bool(value)
    if target_type is int:
        return to_int(value)
    if target_type is float:
        return to_float(value)
    if typing.get_origin(target_type) is Literal:
        if value in typing.get_args(target_type):
            return value
        raise ValueError(f"{value!r} is not one of: {get_choices_text(target_type)}")

    if is_named_tuple(target_type):
        return _json_value_to_type(_parse_json(value), target_type)

    if typing.get_origin(target_type) is not list:
        raise TypeError(f"unsupported conversion target {target_type!r}")

    item_type = typing.get_args(target_type)[0]
    if value.lstrip().startswith("["):
        return _json_value_to_type(_parse_json(value), target_type)
    if is_named_tuple(item_type):
        raise ValueError(f"{value!r} is not a JSON array of objects")
    if item_type not in _LIST_ITEM_TYPES:
        raise TypeError(f"unsupported list item type {item_type!r}")

    items = []
    for index, item in enumerate(value.split(","), start=1):
        item = item.strip()
        try:
            items.append(to_type(item, item_type))
        except ValueError:
            raise ValueError(f"{item!r} is not a valid {item_type.__name__} (item {index} of list)") from None
    return items


def to_json_text(value: object) -> str:
    """JSON text of a value that holds NamedTuples: what a consumer could type to provide it."""
    return json.dumps(_to_json(value), ensure_ascii=False)


def _to_json(value: object) -> object:
    if is_named_tuple(type(value)):
        return {name: _to_json(getattr(value, name)) for name in value._fields}  # type: ignore[attr-defined]
    if isinstance(value, list):
        return [_to_json(item) for item in value]
    return value


def _parse_json(value: str) -> object:
    try:
        return json.loads(value)
    except json.JSONDecodeError as exc:
        raise ValueError(f"invalid JSON: {exc.msg} (line {exc.lineno}, column {exc.colno})") from None


def _json_value_to_type(json_value: object, target_type: object) -> object:
    """The parsed JSON value converted to ``target_type``. For example:

    - `1` as `int` is `1`, as `float` is `1.0`, and as `str` is an error,
    - `'5'` as `str` is `'5'`, and as `int` is an error,
    - `['a', 'b']` as `list[str]` is `['a', 'b']`, each item converted to `str`,
    - `{'slug': 'first'}` as the NamedTuple `Channel` is `Channel(slug='first')`.

    Raises ``ValueError`` that names the item and the field."""
    json_text = json.dumps(json_value, ensure_ascii=False)
    if is_named_tuple(target_type):
        if not isinstance(json_value, dict):
            raise ValueError(f"{json_text} is not a JSON object")
        return _json_object_to_tuple(json_value, target_type)  # type: ignore[arg-type]

    if typing.get_origin(target_type) is list:
        if not isinstance(json_value, list):
            raise ValueError(f"{json_text} is not a JSON array")
        item_type = typing.get_args(target_type)[0]
        items = []
        for index, item in enumerate(json_value, start=1):
            try:
                items.append(_json_value_to_type(item, item_type))
            except ValueError as exc:
                if is_named_tuple(item_type):
                    raise ValueError(f"item {index}: {exc}") from None
                raise ValueError(f"{exc} (item {index} of list)") from None
        return items

    if typing.get_origin(target_type) is Literal:
        if json_value in typing.get_args(target_type):
            return json_value
        raise ValueError(f"{json_text} is not one of: {get_choices_text(target_type)}")

    # bool is an int subclass; true is not a number.
    is_number = isinstance(json_value, (int, float)) and not isinstance(json_value, bool)
    if target_type is float and is_number:
        return float(json_value)  # type: ignore[arg-type]
    if target_type is int and is_number and isinstance(json_value, int):
        return json_value
    if target_type in (str, bool) and isinstance(json_value, target_type):  # type: ignore[arg-type]
        return json_value
    raise ValueError(f"{json_text} is not a valid {get_type_text(target_type)}")


def _json_object_to_tuple(json_object: dict[str, object], tuple_type: type) -> object:
    """The NamedTuple of a parsed JSON object. For example, for `Channel(slug: str, language: str = 'pl')`:

    - `{'slug': 'first'}` can be converted to `Channel(slug='first', language='pl')`,
    - `{'language': 'en'}` is an error: `slug` is required,
    - `{'slug': 'first', 'name': 'x'}` is an error: `name` is not a field.

    Raises ``ValueError`` that names the field."""
    fields = _get_fields(tuple_type)
    field_names = [field.name for field in fields]
    for key in json_object:
        if key not in field_names:
            raise ValueError(f"unknown field {key!r} (fields: {', '.join(field_names)})")

    defaults: dict[str, object] = tuple_type._field_defaults  # type: ignore[attr-defined]
    values: dict[str, object] = {}
    for field in fields:
        if field.name not in json_object:
            if field.name not in defaults:
                raise ValueError(f"{field.name} is required")
            default = defaults[field.name]
            # Copy so tuples never share one mutable list default.
            values[field.name] = list(default) if isinstance(default, list) else default
            continue
        field_value = json_object[field.name]
        if field_value is None and field.is_optional:
            values[field.name] = None
            continue
        try:
            values[field.name] = _json_value_to_type(field_value, field.field_type)
        except ValueError as exc:
            raise ValueError(f"{field.name}: {exc}") from None
    return tuple_type(**values)
