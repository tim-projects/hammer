"""Strict, targeted edits for the task store configuration."""

import json
import os
import stat
import tempfile
from dataclasses import dataclass

import yaml

from .utils import store_lock

CONFIG_FILENAME = "config.yaml"


class ConfigEditError(Exception):
    """A configuration mutation cannot be applied safely."""

    def __init__(self, code, detail):
        self.code = code
        self.detail = detail
        super().__init__(detail)


class _DuplicateKeyError(ValueError):
    pass


class _StrictLoader(yaml.SafeLoader):
    pass


def _construct_strict_mapping(loader, node, deep=False):
    mapping = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        try:
            duplicate = key in mapping
        except TypeError as exc:
            raise yaml.constructor.ConstructorError(
                "while constructing a mapping",
                node.start_mark,
                "unhashable key",
                key_node.start_mark,
            ) from exc
        if duplicate:
            raise _DuplicateKeyError(f"found duplicate key {key!r}")
        mapping[key] = loader.construct_object(value_node, deep=deep)
    return mapping


_StrictLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG,
    _construct_strict_mapping,
)


@dataclass
class _LockContext:
    tasks_path: str


@dataclass
class _Target:
    node: yaml.ScalarNode
    value: object


@dataclass
class _Insertion:
    mapping: yaml.MappingNode
    entries: dict[str, dict[tuple[str, ...], object]]


def _validate_tags(node):
    allowed = {
        "tag:yaml.org,2002:map",
        "tag:yaml.org,2002:seq",
        "tag:yaml.org,2002:str",
        "tag:yaml.org,2002:int",
        "tag:yaml.org,2002:float",
        "tag:yaml.org,2002:bool",
        "tag:yaml.org,2002:null",
        "tag:yaml.org,2002:timestamp",
    }
    if node.tag not in allowed:
        raise ConfigEditError("CONFIG_UNSUPPORTED", f"unsupported YAML tag {node.tag!r}")
    if isinstance(node, yaml.MappingNode):
        for key_node, value_node in node.value:
            if not isinstance(key_node, yaml.ScalarNode) or key_node.tag != (
                "tag:yaml.org,2002:str"
            ):
                raise ConfigEditError(
                    "CONFIG_UNSUPPORTED", "configuration keys must be strings"
                )
            _validate_tags(key_node)
            _validate_tags(value_node)
    elif isinstance(node, yaml.SequenceNode):
        for value_node in node.value:
            _validate_tags(value_node)


def _parse(text):
    try:
        data = yaml.load(text, Loader=_StrictLoader)
    except _DuplicateKeyError as exc:
        raise ConfigEditError("CONFIG_PARSE_FAILED", str(exc)) from exc
    except yaml.constructor.ConstructorError as exc:
        if "could not determine a constructor" in str(exc):
            raise ConfigEditError("CONFIG_UNSUPPORTED", str(exc)) from exc
        raise ConfigEditError("CONFIG_PARSE_FAILED", str(exc)) from exc
    except yaml.YAMLError as exc:
        raise ConfigEditError("CONFIG_PARSE_FAILED", str(exc)) from exc
    try:
        root = yaml.compose(text, Loader=_StrictLoader)
    except yaml.YAMLError as exc:
        raise ConfigEditError("CONFIG_PARSE_FAILED", str(exc)) from exc
    if not isinstance(root, yaml.MappingNode) or not isinstance(data, dict):
        raise ConfigEditError(
            "CONFIG_UNSUPPORTED", "configuration root must be a YAML mapping"
        )
    _validate_tags(root)
    return data, root


def _mapping_entries(node):
    return {
        key.value: value
        for key, value in node.value
        if isinstance(key, yaml.ScalarNode)
    }


def _same_value(left, right):
    return type(left) is type(right) and left == right


def _nested_lookup(data, segments):
    current = data
    for segment in segments:
        if not isinstance(current, dict) or segment not in current:
            return False, None
        current = current[segment]
    return True, current


def _nested_node(root, segments):
    current = root
    for segment in segments:
        if not isinstance(current, yaml.MappingNode):
            raise ConfigEditError(
                "CONFIG_UNSUPPORTED",
                f"logical path segment {segment!r} is not a mapping",
            )
        entries = _mapping_entries(current)
        if segment not in entries:
            return None
        current = entries[segment]
    return current


def _format_scalar(value, style=None):
    if isinstance(value, str):
        if style == "'" and "\n" not in value:
            return "'" + value.replace("'", "''") + "'"
        if style == '"':
            return json.dumps(value, ensure_ascii=False)
        candidate = str(value)
        try:
            parsed = yaml.safe_load(candidate)
        except yaml.YAMLError:
            parsed = None
        if type(parsed) is str and parsed == value:
            return candidate
        return json.dumps(value, ensure_ascii=False)
    if value is None:
        return "null"
    if value is True:
        return "true"
    if value is False:
        return "false"
    return str(value)


def _is_flow_mapping(node, text):
    start = node.start_mark.index
    end = node.end_mark.index
    return text[start:end].lstrip().startswith("{")


def _is_empty_mapping(node):
    return not node.value


def _existing_targets(data, root, key_path):
    """Return existing representations of a logical path."""
    segments = tuple(key_path.split("."))
    root_entries = _mapping_entries(root)
    flat_node = root_entries.get(key_path)
    has_flat = key_path in data
    nested_node = _nested_node(root, segments)
    has_nested, nested_value = _nested_lookup(data, segments)

    targets = []
    if has_flat:
        if not isinstance(flat_node, yaml.ScalarNode):
            raise ConfigEditError(
                "CONFIG_UNSUPPORTED",
                f"configuration value {key_path!r} is not a scalar",
            )
        targets.append(_Target(flat_node, data[key_path]))
    if has_nested:
        if not isinstance(nested_node, yaml.ScalarNode):
            raise ConfigEditError(
                "CONFIG_UNSUPPORTED",
                f"configuration value {key_path!r} is not a scalar",
            )
        targets.append(_Target(nested_node, nested_value))
    if len(targets) == 2 and not _same_value(targets[0].value, targets[1].value):
        raise ConfigEditError(
            "CONFIG_AMBIGUOUS_PATH",
            f"configuration path {key_path!r} has conflicting flat and nested values",
        )
    return targets


def _family(data, root, key_path):
    """Choose an existing flat or nested family for a missing dotted key."""
    segments = tuple(key_path.split("."))
    if len(segments) == 1:
        return "flat"

    parent = segments[0]
    flat_prefix = f"{parent}."
    flat_keys = {
        key for key in data if isinstance(key, str) and key.startswith(flat_prefix)
    }
    root_entries = _mapping_entries(root)
    nested_node = root_entries.get(parent)
    nested_keys = set()
    if isinstance(nested_node, yaml.MappingNode):
        nested_keys = set(_mapping_entries(nested_node))
    if flat_keys and nested_keys:
        raise ConfigEditError(
            "CONFIG_AMBIGUOUS_PATH",
            f"configuration mixes flat and nested {parent!r} keys",
        )
    if flat_keys:
        return "flat"
    return "nested"


def _parent_mapping(root, key_path):
    segments = tuple(key_path.split("."))
    parent = root
    for segment in segments[:-1]:
        entries = _mapping_entries(parent)
        if segment not in entries:
            return None
        parent = entries[segment]
        if not isinstance(parent, yaml.MappingNode):
            raise ConfigEditError(
                "CONFIG_UNSUPPORTED",
                f"logical path segment {segment!r} is not a mapping",
            )
    return parent


def _insertion_position(mapping, text):
    """Return the safest byte position for a new mapping entry."""
    if _is_flow_mapping(mapping, text):
        return mapping.end_mark.index - 1, True
    if not mapping.value:
        return mapping.end_mark.index, False
    last_value = mapping.value[-1][1]
    position = last_value.end_mark.index
    while position < len(text) and text[position] not in "\r\n":
        position += 1
    if position < len(text):
        position += 1
    return position, False


def _render_insertion(mapping, entries, text):
    position, flow = _insertion_position(mapping, text)
    if flow:
        prefix = "" if not mapping.value else ", "
        rendered = []
        for key, values in entries.items():
            for path, value in values.items():
                if path:
                    inner = ", ".join(
                        f"{part}: {_format_scalar(value)}" for part in path
                    )
                    rendered.append(f"{key}: {{{inner}}}")
                else:
                    rendered.append(f"{key}: {_format_scalar(value)}")
        return position, prefix + ", ".join(rendered)

    indent = " " * mapping.value[0][0].start_mark.column if mapping.value else ""
    lines = []
    for key, values in entries.items():
        for path, value in values.items():
            if not path:
                lines.append(f"{indent}{key}: {_format_scalar(value)}")
                continue
            lines.append(f"{indent}{key}:")
            child_indent = indent + "  "
            for part in path:
                lines.append(f"{child_indent}{part}: {_format_scalar(value)}")
                child_indent += "  "
    rendered = "\n".join(lines)
    prefix = "" if position == 0 or text[position - 1] == "\n" else "\n"
    suffix = "" if position == len(text) or text[position] == "\n" else "\n"
    return position, prefix + rendered + suffix


def _merge_insertions(insertions):
    merged = []
    by_mapping = {}
    for insertion in insertions:
        existing = by_mapping.get(id(insertion.mapping))
        if existing is None:
            existing = _Insertion(insertion.mapping, {})
            by_mapping[id(insertion.mapping)] = existing
            merged.append(existing)
        for key, values in insertion.entries.items():
            existing.entries.setdefault(key, {}).update(values)
    return merged


def _apply_edits(text, targets, insertions):
    edits = []
    for target in targets:
        node = target.node
        if node.style in ("|", ">"):
            raise ConfigEditError(
                "CONFIG_UNSUPPORTED",
                "block scalar configuration values cannot be edited safely",
            )
        edits.append(
            (
                node.start_mark.index,
                node.end_mark.index,
                _format_scalar(target.value, node.style),
            )
        )
    for insertion in _merge_insertions(insertions):
        position, rendered = _render_insertion(insertion.mapping, insertion.entries, text)
        edits.append((position, position, rendered))
    for start, end, rendered in sorted(edits, reverse=True):
        text = text[:start] + rendered + text[end:]
    return text


def _canonical_document(values):
    document = {}
    for key_path, value in values.items():
        segments = key_path.split(".")
        current = document
        for segment in segments[:-1]:
            child = current.setdefault(segment, {})
            if not isinstance(child, dict):
                raise ConfigEditError(
                    "CONFIG_AMBIGUOUS_PATH",
                    f"configuration path {key_path!r} conflicts with another path",
                )
            current = child
        current[segments[-1]] = value
    return yaml.safe_dump(document, sort_keys=False)


def _default_mode():
    current = os.umask(0)
    os.umask(current)
    return 0o666 & ~current


def _atomic_replace(path, content, mode, owner=None):
    directory = os.path.dirname(path) or "."
    fd, temporary = tempfile.mkstemp(prefix=".config.yaml.", dir=directory)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        if owner is not None:
            try:
                os.chown(temporary, owner[0], owner[1])
            except PermissionError:
                pass
        os.chmod(temporary, mode)
        os.replace(temporary, path)
        try:
            directory_fd = os.open(directory, os.O_RDONLY)
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)
        except OSError:
            pass
    except Exception:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
        raise


def load_config(tasks_path):
    """Read configuration strictly without treating malformed YAML as empty."""
    path = os.path.join(tasks_path, CONFIG_FILENAME)
    if not os.path.exists(path):
        return {}
    try:
        with open(path, "rb") as handle:
            text = handle.read().decode("utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise ConfigEditError("CONFIG_PARSE_FAILED", str(exc)) from exc
    return _parse(text)[0]


def get_config_value(tasks_path, key_path):
    """Read one logical configuration path."""
    path = os.path.join(tasks_path, CONFIG_FILENAME)
    if not os.path.exists(path):
        return None
    try:
        with open(path, "rb") as handle:
            text = handle.read().decode("utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise ConfigEditError("CONFIG_PARSE_FAILED", str(exc)) from exc
    data, root = _parse(text)
    targets = _existing_targets(data, root, key_path)
    if targets:
        return targets[0].value
    has_nested, value = _nested_lookup(data, tuple(key_path.split(".")))
    return value if has_nested else None


def set_config_values(tasks_path, values):
    """Apply targeted configuration edits in one locked atomic transaction."""
    if not values:
        return False
    path = os.path.join(tasks_path, CONFIG_FILENAME)
    with store_lock(_LockContext(tasks_path)):
        # The lock covers the complete read, validation, edit, and replace.
        try:
            with open(path, "rb") as handle:
                original = handle.read()
        except FileNotFoundError:
            original = b""
            content = _canonical_document(values).encode("utf-8")
            try:
                _atomic_replace(path, content, _default_mode())
            except OSError as exc:
                raise ConfigEditError("CONFIG_SAVE_FAILED", str(exc)) from exc
            return True
        except OSError as exc:
            raise ConfigEditError("CONFIG_PARSE_FAILED", str(exc)) from exc
        try:
            text = original.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ConfigEditError("CONFIG_PARSE_FAILED", str(exc)) from exc
        data, root = _parse(text)

        targets = []
        insertions = []
        for key_path, value in values.items():
            existing = _existing_targets(data, root, key_path)
            for target in existing:
                target.value = value
            targets.extend(existing)
            if existing:
                continue

            segments = tuple(key_path.split("."))
            family = _family(data, root, key_path)
            if family == "flat":
                entries = {key_path: {(): value}}
                mapping = root
            else:
                parent = _parent_mapping(root, key_path)
                if parent is None:
                    mapping = root
                    entries = {segments[0]: {segments[1:]: value}}
                else:
                    mapping = parent
                    entries = {segments[-1]: {(): value}}
            insertions.append(_Insertion(mapping, entries))

        updated = _apply_edits(text, targets, insertions)
        if updated == text:
            return False
        try:
            with open(path, "rb") as handle:
                if handle.read() != original:
                    raise ConfigEditError(
                        "CONFIG_AMBIGUOUS_PATH",
                        "configuration changed while it was being edited",
                    )
        except FileNotFoundError as exc:
            raise ConfigEditError(
                "CONFIG_AMBIGUOUS_PATH",
                "configuration was removed while it was being edited",
            ) from exc
        except OSError as exc:
            raise ConfigEditError("CONFIG_SAVE_FAILED", str(exc)) from exc
        original_stat = os.stat(path)
        try:
            _atomic_replace(
                path,
                updated.encode("utf-8"),
                stat.S_IMODE(original_stat.st_mode),
                (original_stat.st_uid, original_stat.st_gid),
            )
        except OSError as exc:
            raise ConfigEditError("CONFIG_SAVE_FAILED", str(exc)) from exc
        return True
