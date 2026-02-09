from __future__ import annotations

import json
import queue
from typing import Optional

import paho.mqtt.client as mqtt

from .base import ControlSource, SourceUpdate

SOURCE_ID = "mqtt"
SOURCE_LABEL = "MQTT"
DEFAULT_CONFIG = {
    "host": "localhost",
    "port": 1883,
    "topic": "stairs/distance",
    "username": "",
    "password": "",
    "password_secret_key": "mqtt.password",
    "use_tls": False,
    "qos": 0,
    "min_value": 0.0,
    "max_value": 400.0,
    "invert": False,
}
UNKNOWN_STATES = {"", "unknown", "unavailable", "none", "null"}


class MqttSource(ControlSource):
    def __init__(
        self,
        host: str,
        port: int,
        topic: str,
        username: str = "",
        password: str = "",
        use_tls: bool = False,
        qos: int = 0,
        min_value: float = 0.0,
        max_value: float = 400.0,
        invert: bool = False,
    ):
        self.host = host.strip()
        self.port = int(port)
        self.topic = topic.strip()
        self.username = username.strip()
        self.password = password
        self.use_tls = bool(use_tls)
        self.qos = max(0, min(2, int(qos)))
        self.min_value = float(min_value)
        self.max_value = float(max_value)
        self.invert = bool(invert)

        self._updates: queue.Queue[SourceUpdate] = queue.Queue(maxsize=16)
        self._client: Optional[mqtt.Client] = None

    def start(self) -> None:
        if not self.host or not self.topic:
            self._push(SourceUpdate(known=False, message="Config is incomplete", status_level="error"))
            return

        client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
        if self.username:
            client.username_pw_set(self.username, self.password)
        if self.use_tls:
            client.tls_set()

        client.on_connect = self._on_connect
        client.on_disconnect = self._on_disconnect
        client.on_message = self._on_message

        try:
            client.connect(self.host, self.port, keepalive=30)
            client.loop_start()
            self._client = client
            self._push(SourceUpdate(known=True, message="Connecting...", status_level="info"))
        except Exception as exc:
            self._push(SourceUpdate(known=False, message=f"Connect failed: {exc}", status_level="error"))

    def stop(self) -> None:
        client = self._client
        self._client = None
        if client is None:
            return
        try:
            client.loop_stop()
        except Exception:
            pass
        try:
            client.disconnect()
        except Exception:
            pass

    def poll(self) -> Optional[SourceUpdate]:
        latest = None
        while True:
            try:
                latest = self._updates.get_nowait()
            except queue.Empty:
                return latest

    def _on_connect(self, client, _userdata, _flags, reason_code, _properties):
        if reason_code == 0:
            client.subscribe(self.topic, qos=self.qos)
            self._push(SourceUpdate(known=True, message="Connected and subscribed", status_level="ok"))
            return
        self._push(SourceUpdate(known=False, message=f"Connect rejected: {reason_code}", status_level="error"))

    def _on_disconnect(self, _client, _userdata, _disconnect_flags, reason_code, _properties):
        self._push(SourceUpdate(known=False, message=f"Disconnected: {reason_code}", status_level="warn"))

    def _on_message(self, _client, _userdata, msg):
        raw_text = msg.payload.decode("utf-8", errors="ignore").strip()
        numeric = _extract_value(msg.payload)
        if numeric is None:
            self._push(
                SourceUpdate(
                    known=False,
                    message="Payload value is unknown",
                    status_level="warn",
                    raw_value=raw_text or "unknown",
                )
            )
            return

        if self.max_value <= self.min_value:
            self._push(
                SourceUpdate(
                    known=False,
                    message="Invalid min/max range",
                    status_level="error",
                    raw_value=raw_text,
                    numeric_value=numeric,
                    deactivate_output=True,
                )
            )
            return

        mapped = self._map_to_percent(numeric)
        if mapped is None:
            self._push(
                SourceUpdate(
                    known=False,
                    message=f"Out of range: {numeric}",
                    status_level="warn",
                    raw_value=raw_text,
                    numeric_value=numeric,
                    deactivate_output=True,
                )
            )
            return

        self._push(
            SourceUpdate(
                position_percent=mapped,
                known=True,
                raw_value=raw_text,
                numeric_value=numeric,
            )
        )

    def _map_to_percent(self, value: float) -> Optional[float]:
        span = self.max_value - self.min_value
        if span <= 0:
            return None
        if value < self.min_value or value > self.max_value:
            return None
        normalized = (value - self.min_value) / span
        if self.invert:
            normalized = 1.0 - normalized
        return normalized * 100.0

    def _push(self, update: SourceUpdate):
        while self._updates.full():
            try:
                self._updates.get_nowait()
            except queue.Empty:
                break
        self._updates.put_nowait(update)


def _extract_value(payload: bytes) -> Optional[float]:
    text = payload.decode("utf-8", errors="ignore").strip()
    if not text:
        return None

    parsed = _extract_possible_json_value(text)
    if parsed is not None:
        text = parsed

    normalized = str(text).strip().lower()
    if normalized in UNKNOWN_STATES:
        return None

    try:
        return float(text)
    except Exception:
        return None


def _extract_possible_json_value(text: str):
    if not text.startswith("{"):
        return None
    try:
        value = json.loads(text)
    except Exception:
        return None
    if not isinstance(value, dict):
        return None
    if "value" in value:
        return value.get("value")
    if "state" in value:
        return value.get("state")
    return None
