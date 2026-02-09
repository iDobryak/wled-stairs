from __future__ import annotations

import json
import queue
import threading
from typing import Optional
from urllib.parse import urlparse

from websocket import WebSocketApp

from .base import ControlSource, SourceUpdate

SOURCE_ID = "home_assistant_ws"
SOURCE_LABEL = "Home Assistant (WS)"
DEFAULT_CONFIG = {
    "url": "http://homeassistant.local:8123",
    "token": "",
    "token_secret_key": "home_assistant_ws.token",
    "entity_id": "sensor.stair_distance",
    "min_value": 0.0,
    "max_value": 400.0,
    "invert": False,
}
UNKNOWN_STATES = {"", "unknown", "unavailable", "none", "null"}


class HomeAssistantWsSource(ControlSource):
    def __init__(
        self,
        ha_url: str,
        token: str,
        entity_id: str,
        min_value: float = 0.0,
        max_value: float = 400.0,
        invert: bool = False,
    ):
        self.ha_url = ha_url.strip()
        self.token = token.strip()
        self.entity_id = entity_id.strip()
        self.min_value = float(min_value)
        self.max_value = float(max_value)
        self.invert = bool(invert)

        self._updates: queue.Queue[SourceUpdate] = queue.Queue(maxsize=16)
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._ws: Optional[WebSocketApp] = None
        self._msg_id = 1

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._push(SourceUpdate(known=True, message="Connecting...", status_level="info"))
        self._thread = threading.Thread(target=self._run, name="ha-ws-source", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        ws = self._ws
        if ws is not None:
            try:
                ws.close()
            except Exception:
                pass
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.5)
        self._thread = None
        self._ws = None

    def poll(self) -> Optional[SourceUpdate]:
        latest = None
        while True:
            try:
                latest = self._updates.get_nowait()
            except queue.Empty:
                return latest

    def _run(self) -> None:
        ws_url = _make_ws_url(self.ha_url)
        if not ws_url or not self.token or not self.entity_id:
            self._push(SourceUpdate(known=False, message="Config is incomplete", status_level="error"))
            return

        try:
            self._ws = WebSocketApp(
                ws_url,
                on_open=self._on_open,
                on_message=self._on_message,
                on_error=self._on_error,
                on_close=self._on_close,
            )
            self._ws.run_forever(ping_interval=30, ping_timeout=10)
        except Exception as exc:
            self._push(SourceUpdate(known=False, message=f"WS failed: {exc}", status_level="error"))

    def _on_open(self, _ws):
        self._push(SourceUpdate(known=True, message="WS connected, authorizing", status_level="ok"))

    def _on_close(self, _ws, _code, _msg):
        if not self._stop_event.is_set():
            self._push(SourceUpdate(known=False, message="WS disconnected", status_level="warn"))

    def _on_error(self, _ws, error):
        self._push(SourceUpdate(known=False, message=f"WS error: {error}", status_level="error"))

    def _on_message(self, ws, raw_message):
        if self._stop_event.is_set():
            return
        try:
            message = json.loads(raw_message)
        except Exception:
            return

        msg_type = message.get("type")
        if msg_type == "auth_required":
            self._send(ws, {"type": "auth", "access_token": self.token})
            return

        if msg_type == "auth_ok":
            self._send(
                ws,
                {
                    "id": self._next_id(),
                    "type": "subscribe_events",
                    "event_type": "state_changed",
                },
            )
            self._send(ws, {"id": self._next_id(), "type": "get_states"})
            self._push(SourceUpdate(known=True, message="Subscribed to state changes", status_level="ok"))
            return

        if msg_type == "result" and message.get("success") and isinstance(message.get("result"), list):
            self._parse_initial_states(message.get("result", []))
            return

        if msg_type != "event":
            return

        event = message.get("event", {})
        data = event.get("data", {})
        if data.get("entity_id") != self.entity_id:
            return
        new_state = data.get("new_state", {})
        self._handle_state_value(new_state.get("state"))

    def _parse_initial_states(self, states):
        for item in states:
            if not isinstance(item, dict):
                continue
            if item.get("entity_id") != self.entity_id:
                continue
            self._handle_state_value(item.get("state"))
            return

    def _handle_state_value(self, value):
        raw_text = "" if value is None else str(value)
        numeric = _value_to_float(value)
        if numeric is None:
            self._push(
                SourceUpdate(
                    known=False,
                    message=f"Sensor value is unknown: {raw_text or 'unknown'}",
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

    def _send(self, ws, payload):
        try:
            ws.send(json.dumps(payload))
        except Exception:
            pass

    def _next_id(self):
        current = self._msg_id
        self._msg_id += 1
        return current

    def _push(self, update: SourceUpdate):
        while self._updates.full():
            try:
                self._updates.get_nowait()
            except queue.Empty:
                break
        self._updates.put_nowait(update)


def _make_ws_url(ha_url: str) -> str:
    raw = ha_url.strip()
    if not raw:
        return ""
    if "://" not in raw:
        raw = f"http://{raw}"

    parsed = urlparse(raw)
    if not parsed.hostname:
        return ""

    scheme = "wss" if parsed.scheme == "https" else "ws"
    host = parsed.hostname
    port = f":{parsed.port}" if parsed.port else ""
    return f"{scheme}://{host}{port}/api/websocket"


def _value_to_float(value) -> Optional[float]:
    if value is None:
        return None
    text = str(value).strip().lower()
    if text in UNKNOWN_STATES:
        return None
    try:
        return float(value)
    except Exception:
        return None
