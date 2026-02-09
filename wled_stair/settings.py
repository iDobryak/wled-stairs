from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path
from typing import Any, Dict

from .control_sources import SOURCE_IDS, default_sources_config

SETTINGS_FILE = "settings.json"

DEFAULT_SETTINGS: Dict[str, Any] = {
    "language": "en",
    "source_mode": "manual",
    "effect_mode": "partial",
    "leds_each_side": 1,
    "partial_leds_each_side": 1,
    "position_offset_percent": 0,
    "lit_count": 1,
    "position_percent": 0,
    "sources": default_sources_config(),
}


class SettingsStore:
    def __init__(self, path: str | Path = SETTINGS_FILE):
        self.path = Path(path)

    def load(self) -> Dict[str, Any]:
        data = deepcopy(DEFAULT_SETTINGS)
        if not self.path.exists():
            return data
        try:
            loaded = json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            return data
        migrated = _migrate_legacy_settings(loaded)
        return _deep_merge(data, migrated)

    def save(self, data: Dict[str, Any]) -> None:
        payload = _deep_merge(deepcopy(DEFAULT_SETTINGS), data)
        payload["sources"] = _normalize_sources(payload.get("sources", {}))
        self.path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )


def _normalize_sources(raw_sources: Dict[str, Any]) -> Dict[str, Any]:
    result = default_sources_config()
    for source_id in SOURCE_IDS:
        incoming = raw_sources.get(source_id)
        if isinstance(incoming, dict):
            result[source_id] = _deep_merge(result[source_id], incoming)
    return result


def _migrate_legacy_settings(loaded: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(loaded, dict):
        return {}

    migrated = dict(loaded)
    sources = loaded.get("sources")
    normalized_sources = _normalize_sources(sources if isinstance(sources, dict) else {})

    legacy_ha = loaded.get("ha")
    if isinstance(legacy_ha, dict):
        normalized_sources["home_assistant_ws"] = _deep_merge(
            normalized_sources["home_assistant_ws"],
            legacy_ha,
        )

    migrated["sources"] = normalized_sources
    migrated.pop("ha", None)
    return migrated


def _deep_merge(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            base[key] = _deep_merge(base[key], value)
        else:
            base[key] = value
    return base
