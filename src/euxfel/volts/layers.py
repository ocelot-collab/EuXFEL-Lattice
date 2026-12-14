"""Read VOLTS files in application order, with paths relative to each parent."""

from pathlib import Path

import yaml


class _Loader(yaml.SafeLoader):
    def construct_mapping(self, node, deep=False):
        # PyYAML normally discards an earlier occurrence of the very same key,
        # hiding e.g. two incompatible settings for one magnet in a single file.
        seen = set()
        for key_node, _ in node.value:
            if key_node.tag == "tag:yaml.org,2002:merge":
                continue
            key = self.construct_object(key_node)
            if key in seen:
                raise ValueError(f"Duplicate key {key!r} at {key_node.start_mark}.")
            seen.add(key)
        return super().construct_mapping(node, deep=deep)


def layers(path, ancestors=(), *, exclude=None):
    """Yield each YAML mapping or legacy text path. Only active ancestors cycle."""
    path = Path(path).resolve()
    if exclude is not None and (
        path == exclude or (exclude.exists() and path.samefile(exclude))
    ):
        raise ValueError(f"Cannot overwrite a baseline or its parent: {path}")
    if path in ancestors:
        chain = " -> ".join(map(str, (*ancestors, path)))
        raise ValueError(f"Cycle in VOLTS extends: {chain}")
    if path.suffix.lower() == ".txt":
        yield path
        return

    with path.open(encoding="utf-8") as stream:
        raw = yaml.load(stream, Loader=_Loader)
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        raise TypeError(f"{path}: expected a YAML mapping.")
    parents = raw.pop("extends", [])
    if isinstance(parents, str):
        parents = [parents]
    if not isinstance(parents, list) or not all(
        isinstance(p, str) and p.strip() for p in parents
    ):
        raise ValueError(f"{path}: extends must be a path or a list of paths.")
    for parent in parents:
        yield from layers(path.parent / parent, (*ancestors, path), exclude=exclude)
    yield raw
