# SPDX-License-Identifier: MIT
"""Atomic on-disk storage for synchronization baselines and pending conflicts."""
import niebla_core as core


def load(path):
    data = core.read_json(path, {})
    if not isinstance(data, dict):
        return {}, {}
    if "version" not in data:
        # Niebla Link 1.1 stored the peer baselines directly in this file.
        return data, {}
    if data["version"] != 1:
        return {}, {}
    baselines, conflicts = data.get("baselines"), data.get("conflicts")
    return (baselines if isinstance(baselines, dict) else {},
            conflicts if isinstance(conflicts, dict) else {})


def save(path, baselines, conflicts):
    core.write_json(path, {"version": 1, "baselines": baselines, "conflicts": conflicts})


def replace(mapping, key, items):
    if items:
        return mapping | {key: items}
    return {existing: value for existing, value in mapping.items() if existing != key}
