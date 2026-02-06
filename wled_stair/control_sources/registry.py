from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from typing import Callable

from .base import ControlSource
from .home_assistant_ws import (
    DEFAULT_CONFIG as HA_DEFAULT_CONFIG,
    SOURCE_ID as HA_SOURCE_ID,
    SOURCE_LABEL as HA_SOURCE_LABEL,
    HomeAssistantWsSource,
)
from .manual import (
    DEFAULT_CONFIG as MANUAL_DEFAULT_CONFIG,
    SOURCE_ID as MANUAL_SOURCE_ID,
    SOURCE_LABEL as MANUAL_SOURCE_LABEL,
    ManualSource,
)
from .mqtt import (
    DEFAULT_CONFIG as MQTT_DEFAULT_CONFIG,
    SOURCE_ID as MQTT_SOURCE_ID,
    SOURCE_LABEL as MQTT_SOURCE_LABEL,
    MqttSource,
)


@dataclass(frozen=True)
class SourceDefinition:
    source_id: str
    label: str
    default_config: dict
    factory: Callable[[dict], ControlSource]


SOURCE_DEFINITIONS: tuple[SourceDefinition, ...] = (
    SourceDefinition(
        source_id=MANUAL_SOURCE_ID,
        label=MANUAL_SOURCE_LABEL,
        default_config=MANUAL_DEFAULT_CONFIG,
        factory=lambda _cfg: ManualSource(),
    ),
    SourceDefinition(
        source_id=HA_SOURCE_ID,
        label=HA_SOURCE_LABEL,
        default_config=HA_DEFAULT_CONFIG,
        factory=lambda cfg: HomeAssistantWsSource(
            ha_url=cfg.get("url", HA_DEFAULT_CONFIG["url"]),
            token=cfg.get("token", HA_DEFAULT_CONFIG["token"]),
            entity_id=cfg.get("entity_id", HA_DEFAULT_CONFIG["entity_id"]),
            min_value=cfg.get("min_value", HA_DEFAULT_CONFIG["min_value"]),
            max_value=cfg.get("max_value", HA_DEFAULT_CONFIG["max_value"]),
            invert=cfg.get("invert", HA_DEFAULT_CONFIG["invert"]),
        ),
    ),
    SourceDefinition(
        source_id=MQTT_SOURCE_ID,
        label=MQTT_SOURCE_LABEL,
        default_config=MQTT_DEFAULT_CONFIG,
        factory=lambda cfg: MqttSource(
            host=cfg.get("host", MQTT_DEFAULT_CONFIG["host"]),
            port=cfg.get("port", MQTT_DEFAULT_CONFIG["port"]),
            topic=cfg.get("topic", MQTT_DEFAULT_CONFIG["topic"]),
            username=cfg.get("username", MQTT_DEFAULT_CONFIG["username"]),
            password=cfg.get("password", MQTT_DEFAULT_CONFIG["password"]),
            use_tls=cfg.get("use_tls", MQTT_DEFAULT_CONFIG["use_tls"]),
            qos=cfg.get("qos", MQTT_DEFAULT_CONFIG["qos"]),
            min_value=cfg.get("min_value", MQTT_DEFAULT_CONFIG["min_value"]),
            max_value=cfg.get("max_value", MQTT_DEFAULT_CONFIG["max_value"]),
            invert=cfg.get("invert", MQTT_DEFAULT_CONFIG["invert"]),
        ),
    ),
)

SOURCE_DEFINITION_BY_ID = {entry.source_id: entry for entry in SOURCE_DEFINITIONS}
SOURCE_IDS = [entry.source_id for entry in SOURCE_DEFINITIONS]
SOURCE_LABELS = {entry.source_id: entry.label for entry in SOURCE_DEFINITIONS}


def build_source(source_id: str, config: dict) -> ControlSource:
    entry = SOURCE_DEFINITION_BY_ID.get(source_id)
    if entry is None:
        return ManualSource()
    return entry.factory(config or {})


def default_sources_config() -> dict:
    return {entry.source_id: deepcopy(entry.default_config) for entry in SOURCE_DEFINITIONS}
