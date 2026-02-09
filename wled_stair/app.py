#!/usr/bin/env python3
from __future__ import annotations

import json
import socket
import time
import urllib.request
import tkinter as tk
from copy import deepcopy
from tkinter import ttk

from .control_sources import SOURCE_IDS, build_source, default_sources_config
from .i18n import DEFAULT_LANGUAGE, SUPPORTED_LANGUAGE_IDS, TRANSLATIONS_BY_LANGUAGE
from .secret_store import SecretStore
from .settings import SettingsStore

try:
    from zeroconf import Zeroconf, ServiceBrowser, ServiceListener
except Exception:
    Zeroconf = None
    ServiceBrowser = None
    ServiceListener = object

DEFAULT_PORT = 80
DEFAULT_TIMEOUT = 3
DEFAULT_UDP_PORT = 21324
DEFAULT_COLOR = [255, 255, 255]
TURN_ON_INTERVAL_MS = 300
TURN_OFF_INTERVAL_MS = 2000
ANIMATION_TICK_MS = 50
DISCOVERY_DEBOUNCE_MS = 250
SOURCE_POLL_MS = 100
WINDOW_WIDTH = 1040
WINDOW_HEIGHT = 680
WINDOW_MIN_WIDTH = 920
WINDOW_MIN_HEIGHT = 620
SOURCE_MANUAL = "manual"
SOURCE_HA_WS = "home_assistant_ws"
SOURCE_MQTT = "mqtt"
EFFECT_PARTIAL = "partial"
EFFECT_FROM_SIDE = "from_side"
EFFECT_FROM_CENTER = "from_center"
EFFECT_TO_CENTER = "to_center"
EFFECT_RAMP_MS = 4000
PRESENCE_RELEASE_MS = 3000
OFFSET_MIN = -50
OFFSET_MAX = 50
LANGUAGE_IDS = SUPPORTED_LANGUAGE_IDS
I18N = TRANSLATIONS_BY_LANGUAGE
HA_TOKEN_SECRET_KEY_DEFAULT = "home_assistant_ws.token"
MQTT_PASSWORD_SECRET_KEY_DEFAULT = "mqtt.password"


def http_json(url, timeout):
    req = urllib.request.Request(url)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def http_post_json(url, payload, timeout):
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


class WledServiceListener(ServiceListener):
    def __init__(self, app):
        self.app = app

    def add_service(self, zc, service_type, name):
        self.app._on_service_add_or_update(zc, service_type, name)

    def update_service(self, zc, service_type, name):
        self.app._on_service_add_or_update(zc, service_type, name)

    def remove_service(self, _zc, _service_type, name):
        self.app._on_service_remove(name)


class WledGui(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(I18N[DEFAULT_LANGUAGE]["title"])
        self.geometry(f"{WINDOW_WIDTH}x{WINDOW_HEIGHT}")
        self.minsize(WINDOW_MIN_WIDTH, WINDOW_MIN_HEIGHT)

        self._settings_store = SettingsStore()
        self._secret_store = SecretStore()
        self._settings = self._settings_store.load()
        self._default_sources = default_sources_config()
        loaded_sources = self._settings.get("sources", {})
        self._sources_cfg = _merge_source_configs(self._default_sources, loaded_sources)

        source_mode = self._settings.get("source_mode", SOURCE_MANUAL)
        if source_mode not in SOURCE_IDS:
            source_mode = SOURCE_MANUAL
        language = str(self._settings.get("language", DEFAULT_LANGUAGE)).lower()
        if language not in LANGUAGE_IDS:
            language = DEFAULT_LANGUAGE

        self.ip_var = tk.StringVar(value="")
        self.port_var = tk.IntVar(value=DEFAULT_PORT)
        self.timeout_var = tk.DoubleVar(value=DEFAULT_TIMEOUT)
        self.udp_port_var = tk.IntVar(value=DEFAULT_UDP_PORT)
        self.total_leds_var = tk.IntVar(value=0)
        partial_leds_default = self._settings.get(
            "leds_each_side",
            self._settings.get("partial_leds_each_side", self._settings.get("lit_count", 1)),
        )
        self.lit_count_var = tk.IntVar(value=int(partial_leds_default))
        self.pos_var = tk.IntVar(value=int(self._settings.get("position_percent", 0)))
        self.language_var = tk.StringVar(value=language)
        self.language_display_var = tk.StringVar(value=self._language_label(language))
        self.status_var = tk.StringVar(value=self._tr("status.discovery_listening"))
        self.discovery_var = tk.StringVar(value=self._tr("status.discovery_starting"))
        self.source_mode_var = tk.StringVar(value=source_mode)
        self.source_display_var = tk.StringVar(value=self._source_label(source_mode))
        self.effect_mode_var = tk.StringVar(value=self._settings.get("effect_mode", EFFECT_PARTIAL))
        if self.effect_mode_var.get() not in (
            EFFECT_PARTIAL,
            EFFECT_FROM_SIDE,
            EFFECT_FROM_CENTER,
            EFFECT_TO_CENTER,
        ):
            self.effect_mode_var.set(EFFECT_PARTIAL)
        self.effect_display_var = tk.StringVar(value=self._effect_label(self.effect_mode_var.get()))
        self.position_offset_var = tk.IntVar(value=int(self._settings.get("position_offset_percent", 0)))
        self.lit_label_var = tk.StringVar(value=self._tr("label.leds_each_side"))
        self.counted_position_var = tk.StringVar(value="-")
        self.secret_storage_var = tk.StringVar(value="-")
        self.ha_source_status_var = tk.StringVar(value=self._tr("status.not_active"))
        self.mqtt_source_status_var = tk.StringVar(value=self._tr("status.not_active"))
        self.ha_raw_value_var = tk.StringVar(value="-")
        self.ha_numeric_value_var = tk.StringVar(value="-")
        self.ha_position_value_var = tk.StringVar(value="-")
        self.mqtt_raw_value_var = tk.StringVar(value="-")
        self.mqtt_numeric_value_var = tk.StringVar(value="-")
        self.mqtt_position_value_var = tk.StringVar(value="-")

        ha_cfg = self._sources_cfg.get(SOURCE_HA_WS, {})
        self._ha_token_secret_key = str(ha_cfg.get("token_secret_key", HA_TOKEN_SECRET_KEY_DEFAULT))
        self.ha_url_var = tk.StringVar(value=ha_cfg.get("url", "http://homeassistant.local:8123"))
        self.ha_token_var = tk.StringVar(
            value=self._load_secret(self._ha_token_secret_key, fallback=str(ha_cfg.get("token", "")))
        )
        self.ha_entity_var = tk.StringVar(value=ha_cfg.get("entity_id", "sensor.stair_distance"))
        self.ha_min_var = tk.DoubleVar(value=float(ha_cfg.get("min_value", 0)))
        self.ha_max_var = tk.DoubleVar(value=float(ha_cfg.get("max_value", 400)))
        self.ha_invert_var = tk.BooleanVar(value=bool(ha_cfg.get("invert", False)))

        mqtt_cfg = self._sources_cfg.get(SOURCE_MQTT, {})
        self._mqtt_password_secret_key = str(
            mqtt_cfg.get("password_secret_key", MQTT_PASSWORD_SECRET_KEY_DEFAULT)
        )
        self.mqtt_host_var = tk.StringVar(value=mqtt_cfg.get("host", "localhost"))
        self.mqtt_port_var = tk.IntVar(value=int(mqtt_cfg.get("port", 1883)))
        self.mqtt_topic_var = tk.StringVar(value=mqtt_cfg.get("topic", "stairs/distance"))
        self.mqtt_username_var = tk.StringVar(value=mqtt_cfg.get("username", ""))
        self.mqtt_password_var = tk.StringVar(
            value=self._load_secret(self._mqtt_password_secret_key, fallback=str(mqtt_cfg.get("password", "")))
        )
        self._secrets_in_settings = bool(str(ha_cfg.get("token", "")).strip()) or bool(
            str(mqtt_cfg.get("password", "")).strip()
        )
        self.mqtt_tls_var = tk.BooleanVar(value=bool(mqtt_cfg.get("use_tls", False)))
        self.mqtt_qos_var = tk.IntVar(value=int(mqtt_cfg.get("qos", 0)))
        self.mqtt_min_var = tk.DoubleVar(value=float(mqtt_cfg.get("min_value", 0)))
        self.mqtt_max_var = tk.DoubleVar(value=float(mqtt_cfg.get("max_value", 400)))
        self.mqtt_invert_var = tk.BooleanVar(value=bool(mqtt_cfg.get("invert", False)))

        self._advanced_params_open = False
        self._advanced_params_btn_text = tk.StringVar(value=self._tr("advanced.closed"))
        self._updating_from_source = False

        self._sock = None
        self._devices = []
        self._services_by_name = {}
        self._selected_device_key = None
        self._connected_ip = None
        self._connected_port = None
        self._saved_mode_ip = None
        self._saved_mode_port = None
        self._saved_mode_state = None
        self._led_levels = []
        self._target_lit = set()
        self._should_turn_on = []
        self._should_turn_off = []
        self._anim_after_id = None
        self._effect_progress_after_id = None
        self._devices_sync_after_id = None
        self._source_poll_after_id = None
        self._zc = None
        self._browser = None
        self._listener = None
        self._active_source = build_source(SOURCE_MANUAL, {})
        self._object_present = False
        self._object_position_percent = float(self.pos_var.get())
        self._effect_started_at = 0.0
        self._effect_side = "left"
        self._presence_lost_at = None
        self._source_position_percent = None

        self._build_ui()
        self._set_secret_storage_status(
            from_settings=(self._secrets_in_settings or (not self._secret_store.available))
        )
        self._set_all_source_status_idle()
        self._start_discovery()
        self._schedule_source_poll()
        self._update_source_controls()
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _build_ui(self):
        pad = {"padx": 10, "pady": 6}

        root = ttk.Frame(self)
        root.pack(fill="both", expand=True, **pad)

        self.left_frame = ttk.LabelFrame(root, text="")
        self.left_frame.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        right_container = ttk.Frame(root)
        right_container.grid(row=0, column=1, sticky="nsew")
        right_container.columnconfigure(0, weight=1)
        right_container.rowconfigure(0, weight=1)

        self.right_canvas = tk.Canvas(right_container, highlightthickness=0)
        self.right_canvas.grid(row=0, column=0, sticky="nsew")
        self.right_scrollbar = ttk.Scrollbar(
            right_container, orient="vertical", command=self.right_canvas.yview
        )
        self.right_scrollbar.grid(row=0, column=1, sticky="ns")
        self.right_canvas.configure(yscrollcommand=self.right_scrollbar.set)

        right = ttk.Frame(self.right_canvas)
        self._right_canvas_window = self.right_canvas.create_window((0, 0), window=right, anchor="nw")
        right.bind("<Configure>", self._on_right_frame_configure)
        self.right_canvas.bind("<Configure>", self._on_right_canvas_configure)
        self.right_canvas.bind("<Enter>", self._bind_right_mousewheel)
        self.right_canvas.bind("<Leave>", self._unbind_right_mousewheel)
        root.columnconfigure(0, weight=3, minsize=300)
        root.columnconfigure(1, weight=4, minsize=620)
        root.rowconfigure(0, weight=1)

        left_header = ttk.Frame(self.left_frame)
        left_header.pack(fill="x", padx=8, pady=(6, 2))
        left_header.columnconfigure(0, weight=1)
        self.left_title_label = ttk.Label(left_header, text=self._tr("frame.devices"))
        self.left_title_label.grid(row=0, column=0, sticky="w")
        self.language_label = ttk.Label(left_header, text=self._tr("language"))
        self.language_label.grid(row=0, column=1, sticky="e", padx=(8, 4))
        self.language_combo = ttk.Combobox(
            left_header,
            textvariable=self.language_display_var,
            values=[self._language_label(code) for code in LANGUAGE_IDS],
            state="readonly",
            width=10,
        )
        self.language_combo.grid(row=0, column=2, sticky="e")
        self.language_combo.bind("<<ComboboxSelected>>", self._on_language_change)

        self.device_list = tk.Listbox(self.left_frame, height=12, width=26)
        self.device_list.pack(fill="both", expand=True, padx=8, pady=(2, 8))
        self.device_list.bind("<ButtonRelease-1>", self._on_device_click)
        self.device_list.bind("<Return>", self._on_device_activate_selected)

        self.conn_frame = ttk.LabelFrame(right, text=self._tr("frame.connection"))
        self.conn_frame.pack(fill="x", **pad)
        self.conn_frame.columnconfigure(1, weight=1)
        self.conn_frame.columnconfigure(2, weight=0)

        self.ip_label = ttk.Label(self.conn_frame, text=self._tr("label.ip"))
        self.ip_label.grid(row=0, column=0, sticky="w", **pad)
        ttk.Entry(self.conn_frame, textvariable=self.ip_var, width=18).grid(
            row=0, column=1, sticky="ew", **pad
        )

        self.advanced_params_btn = ttk.Button(
            self.conn_frame, textvariable=self._advanced_params_btn_text, command=self._toggle_advanced_params
        )
        self.advanced_params_btn.grid(row=0, column=2, sticky="e", **pad)

        self.advanced_params_frame = ttk.Frame(self.conn_frame)
        self.advanced_params_frame.columnconfigure(1, weight=1)
        self.advanced_params_frame.columnconfigure(3, weight=1)
        self.port_label = ttk.Label(self.advanced_params_frame, text=self._tr("label.port"))
        self.port_label.grid(row=0, column=0, sticky="w", **pad)
        self.port_entry = ttk.Entry(self.advanced_params_frame, textvariable=self.port_var, width=8)
        self.port_entry.grid(row=0, column=1, sticky="ew", **pad)
        self.timeout_label = ttk.Label(self.advanced_params_frame, text=self._tr("label.timeout"))
        self.timeout_label.grid(row=0, column=2, sticky="w", **pad)
        self.timeout_entry = ttk.Entry(self.advanced_params_frame, textvariable=self.timeout_var, width=8)
        self.timeout_entry.grid(row=0, column=3, sticky="ew", **pad)
        self.udp_port_label = ttk.Label(self.advanced_params_frame, text=self._tr("label.udp_port"))
        self.udp_port_label.grid(row=1, column=0, sticky="w", **pad)
        self.udp_port_entry = ttk.Entry(self.advanced_params_frame, textvariable=self.udp_port_var, width=8)
        self.udp_port_entry.grid(row=1, column=1, sticky="ew", **pad)

        self.info_frame = ttk.LabelFrame(right, text=self._tr("frame.info"))
        self.info_frame.pack(fill="x", **pad)
        self.info_frame.columnconfigure(1, weight=1)
        self.status_label = ttk.Label(self.info_frame, text=self._tr("label.status"))
        self.status_label.grid(row=0, column=0, sticky="w")
        ttk.Label(
            self.info_frame, textvariable=self.status_var, anchor="w", width=36
        ).grid(row=0, column=1, sticky="ew", padx=(4, 10))
        self.leds_label = ttk.Label(self.info_frame, text=self._tr("label.leds"))
        self.leds_label.grid(row=1, column=0, sticky="w")
        ttk.Label(self.info_frame, textvariable=self.total_leds_var).grid(
            row=1, column=1, sticky="w", padx=(4, 10)
        )
        self.counted_position_label = ttk.Label(self.info_frame, text=self._tr("label.counted_position"))
        self.counted_position_label.grid(row=2, column=0, sticky="w")
        ttk.Label(self.info_frame, textvariable=self.counted_position_var).grid(
            row=2, column=1, sticky="w", padx=(4, 10)
        )
        self.discovery_label = ttk.Label(self.info_frame, text=self._tr("label.discovery"))
        self.discovery_label.grid(row=1, column=2, sticky="w")
        ttk.Label(self.info_frame, textvariable=self.discovery_var).grid(
            row=1, column=3, sticky="w", padx=(4, 0)
        )
        self.secrets_storage_label = ttk.Label(self.info_frame, text=self._tr("label.secrets_storage"))
        self.secrets_storage_label.grid(row=3, column=0, sticky="w")
        self.secret_storage_label = ttk.Label(self.info_frame, textvariable=self.secret_storage_var)
        self.secret_storage_label.grid(row=3, column=1, sticky="w", padx=(4, 10))

        self.general_frame = ttk.LabelFrame(right, text=self._tr("frame.general_settings"))
        self.general_frame.pack(fill="x", **pad)
        self.general_frame.columnconfigure(1, weight=1)
        self.offset_label = ttk.Label(self.general_frame, text=self._tr("label.offset"))
        self.offset_label.grid(row=0, column=0, sticky="w", **pad)
        self.offset_scale = ttk.Scale(
            self.general_frame, from_=OFFSET_MIN, to=OFFSET_MAX, orient="horizontal", command=self._on_offset_change
        )
        self.offset_scale.grid(row=0, column=1, sticky="ew", **pad)
        self.offset_value_label = ttk.Label(self.general_frame, textvariable=self.position_offset_var)
        self.offset_value_label.grid(row=0, column=2, sticky="w", **pad)

        self.effect_label = ttk.Label(self.general_frame, text=self._tr("label.effect"))
        self.effect_label.grid(row=1, column=0, sticky="w", **pad)
        self.effect_mode_combo = ttk.Combobox(
            self.general_frame,
            textvariable=self.effect_display_var,
            values=[self._effect_label(key) for key in self._effect_ids()],
            state="readonly",
            width=30,
        )
        self.effect_mode_combo.grid(row=1, column=1, sticky="ew", **pad)
        self.effect_mode_combo.bind("<<ComboboxSelected>>", self._on_effect_mode_change)

        self.additional_settings_label = ttk.Label(self.general_frame, text=self._tr("label.additional_settings"))
        self.additional_settings_label.grid(row=2, column=0, columnspan=3, sticky="w", padx=8, pady=(4, 0))
        self.partial_effect_frame = ttk.Frame(self.general_frame)
        self.partial_effect_frame.grid(row=3, column=0, columnspan=3, sticky="ew", padx=8, pady=(0, 6))
        self.partial_effect_frame.columnconfigure(1, weight=1)
        self.lit_label = ttk.Label(self.partial_effect_frame, textvariable=self.lit_label_var)
        self.lit_label.grid(row=0, column=0, sticky="w", **pad)
        self.lit_scale = ttk.Scale(
            self.partial_effect_frame, from_=0, to=1, orient="horizontal", command=self._on_lit_change
        )
        self.lit_scale.grid(row=0, column=1, sticky="ew", **pad)
        self.lit_value_label = ttk.Label(self.partial_effect_frame, textvariable=self.lit_count_var)
        self.lit_value_label.grid(row=0, column=2, sticky="w", **pad)

        self.source_frame = ttk.LabelFrame(right, text=self._tr("frame.data_source"))
        self.source_frame.pack(fill="x", **pad)
        self.source_frame.columnconfigure(1, weight=1)

        self.mode_label = ttk.Label(self.source_frame, text=self._tr("label.mode"))
        self.mode_label.grid(row=0, column=0, sticky="w", **pad)
        self.source_mode_combo = ttk.Combobox(
            self.source_frame,
            textvariable=self.source_display_var,
            values=[self._source_label(source_id) for source_id in SOURCE_IDS],
            state="readonly",
            width=24,
        )
        self.source_mode_combo.grid(row=0, column=1, sticky="ew", **pad)
        self.source_mode_combo.bind("<<ComboboxSelected>>", self._on_source_mode_change)

        self.manual_frame = ttk.LabelFrame(self.source_frame, text=self._tr("frame.manual"))
        self.manual_frame.grid(row=1, column=0, columnspan=2, sticky="ew", padx=8, pady=(0, 6))
        self.manual_frame.columnconfigure(1, weight=1)
        self.manual_position_label = ttk.Label(self.manual_frame, text=self._tr("label.manual_position"))
        self.manual_position_label.grid(row=0, column=0, sticky="w", **pad)
        self.pos_scale = ttk.Scale(
            self.manual_frame, from_=0, to=100, orient="horizontal", command=self._on_pos_change
        )
        self.pos_scale.grid(row=0, column=1, sticky="ew", **pad)
        self.pos_value_label = ttk.Label(self.manual_frame, textvariable=self.pos_var)
        self.pos_value_label.grid(row=0, column=2, sticky="w", **pad)

        self.ha_frame = ttk.LabelFrame(self.source_frame, text=self._tr("frame.home_assistant"))
        self.ha_frame.grid(row=2, column=0, columnspan=2, sticky="ew", padx=8, pady=(4, 6))
        self.ha_frame.columnconfigure(1, weight=1)

        self.ha_status_caption_label = ttk.Label(self.ha_frame, text=self._tr("label.source_status"))
        self.ha_status_caption_label.grid(row=0, column=0, sticky="w", **pad)
        self.ha_status_label = ttk.Label(self.ha_frame, textvariable=self.ha_source_status_var)
        self.ha_status_label.grid(row=0, column=1, sticky="w", **pad)

        ha_values_frame = ttk.Frame(self.ha_frame)
        ha_values_frame.grid(row=1, column=0, columnspan=2, sticky="ew")
        self.ha_last_raw_label = ttk.Label(ha_values_frame, text=self._tr("label.last_raw"))
        self.ha_last_raw_label.grid(row=0, column=0, sticky="w", **pad)
        ttk.Label(ha_values_frame, textvariable=self.ha_raw_value_var).grid(row=0, column=1, sticky="w", **pad)
        self.ha_last_numeric_label = ttk.Label(ha_values_frame, text=self._tr("label.last_numeric"))
        self.ha_last_numeric_label.grid(row=0, column=2, sticky="w", **pad)
        ttk.Label(ha_values_frame, textvariable=self.ha_numeric_value_var).grid(row=0, column=3, sticky="w", **pad)
        self.ha_last_position_label = ttk.Label(ha_values_frame, text=self._tr("label.last_position"))
        self.ha_last_position_label.grid(row=0, column=4, sticky="w", **pad)
        ttk.Label(ha_values_frame, textvariable=self.ha_position_value_var).grid(row=0, column=5, sticky="w", **pad)

        self.ha_url_label = ttk.Label(self.ha_frame, text=self._tr("label.ha_url"))
        self.ha_url_label.grid(row=2, column=0, sticky="w", **pad)
        self.ha_url_entry = ttk.Entry(self.ha_frame, textvariable=self.ha_url_var)
        self.ha_url_entry.grid(row=2, column=1, sticky="ew", **pad)

        self.ha_token_label = ttk.Label(self.ha_frame, text=self._tr("label.token"))
        self.ha_token_label.grid(row=3, column=0, sticky="w", **pad)
        self.ha_token_entry = ttk.Entry(self.ha_frame, textvariable=self.ha_token_var, show="*")
        self.ha_token_entry.grid(row=3, column=1, sticky="ew", **pad)

        self.ha_entity_label = ttk.Label(self.ha_frame, text=self._tr("label.entity_id"))
        self.ha_entity_label.grid(row=4, column=0, sticky="w", **pad)
        self.ha_entity_entry = ttk.Entry(self.ha_frame, textvariable=self.ha_entity_var)
        self.ha_entity_entry.grid(row=4, column=1, sticky="ew", **pad)

        ha_range_frame = ttk.Frame(self.ha_frame)
        ha_range_frame.grid(row=5, column=0, columnspan=2, sticky="ew")
        self.ha_min_label = ttk.Label(ha_range_frame, text=self._tr("label.min"))
        self.ha_min_label.grid(row=0, column=0, sticky="w", **pad)
        self.ha_min_entry = ttk.Entry(ha_range_frame, textvariable=self.ha_min_var, width=8)
        self.ha_min_entry.grid(row=0, column=1, sticky="w", **pad)
        self.ha_max_label = ttk.Label(ha_range_frame, text=self._tr("label.max"))
        self.ha_max_label.grid(row=0, column=2, sticky="w", **pad)
        self.ha_max_entry = ttk.Entry(ha_range_frame, textvariable=self.ha_max_var, width=8)
        self.ha_max_entry.grid(row=0, column=3, sticky="w", **pad)
        self.ha_invert_check = ttk.Checkbutton(ha_range_frame, text=self._tr("label.invert"), variable=self.ha_invert_var)
        self.ha_invert_check.grid(row=0, column=4, sticky="w", **pad)

        self.mqtt_frame = ttk.LabelFrame(self.source_frame, text=self._tr("frame.mqtt"))
        self.mqtt_frame.grid(row=3, column=0, columnspan=2, sticky="ew", padx=8, pady=(0, 6))
        self.mqtt_frame.columnconfigure(1, weight=1)

        self.mqtt_status_caption_label = ttk.Label(self.mqtt_frame, text=self._tr("label.source_status"))
        self.mqtt_status_caption_label.grid(row=0, column=0, sticky="w", **pad)
        self.mqtt_status_label = ttk.Label(self.mqtt_frame, textvariable=self.mqtt_source_status_var)
        self.mqtt_status_label.grid(row=0, column=1, sticky="w", **pad)

        mqtt_values_frame = ttk.Frame(self.mqtt_frame)
        mqtt_values_frame.grid(row=1, column=0, columnspan=2, sticky="ew")
        self.mqtt_last_raw_label = ttk.Label(mqtt_values_frame, text=self._tr("label.last_raw"))
        self.mqtt_last_raw_label.grid(row=0, column=0, sticky="w", **pad)
        ttk.Label(mqtt_values_frame, textvariable=self.mqtt_raw_value_var).grid(row=0, column=1, sticky="w", **pad)
        self.mqtt_last_numeric_label = ttk.Label(mqtt_values_frame, text=self._tr("label.last_numeric"))
        self.mqtt_last_numeric_label.grid(row=0, column=2, sticky="w", **pad)
        ttk.Label(mqtt_values_frame, textvariable=self.mqtt_numeric_value_var).grid(row=0, column=3, sticky="w", **pad)
        self.mqtt_last_position_label = ttk.Label(mqtt_values_frame, text=self._tr("label.last_position"))
        self.mqtt_last_position_label.grid(row=0, column=4, sticky="w", **pad)
        ttk.Label(mqtt_values_frame, textvariable=self.mqtt_position_value_var).grid(row=0, column=5, sticky="w", **pad)

        self.mqtt_host_label = ttk.Label(self.mqtt_frame, text=self._tr("label.host"))
        self.mqtt_host_label.grid(row=2, column=0, sticky="w", **pad)
        self.mqtt_host_entry = ttk.Entry(self.mqtt_frame, textvariable=self.mqtt_host_var)
        self.mqtt_host_entry.grid(row=2, column=1, sticky="ew", **pad)

        self.mqtt_port_label = ttk.Label(self.mqtt_frame, text=self._tr("label.port"))
        self.mqtt_port_label.grid(row=3, column=0, sticky="w", **pad)
        self.mqtt_port_entry = ttk.Entry(self.mqtt_frame, textvariable=self.mqtt_port_var, width=10)
        self.mqtt_port_entry.grid(row=3, column=1, sticky="w", **pad)

        self.mqtt_topic_label = ttk.Label(self.mqtt_frame, text=self._tr("label.topic"))
        self.mqtt_topic_label.grid(row=4, column=0, sticky="w", **pad)
        self.mqtt_topic_entry = ttk.Entry(self.mqtt_frame, textvariable=self.mqtt_topic_var)
        self.mqtt_topic_entry.grid(row=4, column=1, sticky="ew", **pad)

        self.mqtt_username_label = ttk.Label(self.mqtt_frame, text=self._tr("label.username"))
        self.mqtt_username_label.grid(row=5, column=0, sticky="w", **pad)
        self.mqtt_username_entry = ttk.Entry(self.mqtt_frame, textvariable=self.mqtt_username_var)
        self.mqtt_username_entry.grid(row=5, column=1, sticky="ew", **pad)

        self.mqtt_password_label = ttk.Label(self.mqtt_frame, text=self._tr("label.password"))
        self.mqtt_password_label.grid(row=6, column=0, sticky="w", **pad)
        self.mqtt_password_entry = ttk.Entry(self.mqtt_frame, textvariable=self.mqtt_password_var, show="*")
        self.mqtt_password_entry.grid(row=6, column=1, sticky="ew", **pad)

        mqtt_opts_frame = ttk.Frame(self.mqtt_frame)
        mqtt_opts_frame.grid(row=7, column=0, columnspan=2, sticky="ew")
        self.mqtt_tls_check = ttk.Checkbutton(mqtt_opts_frame, text=self._tr("label.use_tls"), variable=self.mqtt_tls_var)
        self.mqtt_tls_check.grid(row=0, column=0, sticky="w", **pad)
        self.mqtt_qos_label = ttk.Label(mqtt_opts_frame, text=self._tr("label.qos"))
        self.mqtt_qos_label.grid(row=0, column=1, sticky="w", **pad)
        self.mqtt_qos_entry = ttk.Entry(mqtt_opts_frame, textvariable=self.mqtt_qos_var, width=5)
        self.mqtt_qos_entry.grid(row=0, column=2, sticky="w", **pad)

        mqtt_range_frame = ttk.Frame(self.mqtt_frame)
        mqtt_range_frame.grid(row=8, column=0, columnspan=2, sticky="ew")
        self.mqtt_min_label = ttk.Label(mqtt_range_frame, text=self._tr("label.min"))
        self.mqtt_min_label.grid(row=0, column=0, sticky="w", **pad)
        self.mqtt_min_entry = ttk.Entry(mqtt_range_frame, textvariable=self.mqtt_min_var, width=8)
        self.mqtt_min_entry.grid(row=0, column=1, sticky="w", **pad)
        self.mqtt_max_label = ttk.Label(mqtt_range_frame, text=self._tr("label.max"))
        self.mqtt_max_label.grid(row=0, column=2, sticky="w", **pad)
        self.mqtt_max_entry = ttk.Entry(mqtt_range_frame, textvariable=self.mqtt_max_var, width=8)
        self.mqtt_max_entry.grid(row=0, column=3, sticky="w", **pad)
        self.mqtt_invert_check = ttk.Checkbutton(
            mqtt_range_frame, text=self._tr("label.invert"), variable=self.mqtt_invert_var
        )
        self.mqtt_invert_check.grid(row=0, column=4, sticky="w", **pad)

        actions_frame = ttk.Frame(right)
        actions_frame.pack(fill="x", **pad)
        self.save_settings_btn = ttk.Button(actions_frame, text=self._tr("button.save_settings"), command=self._persist_settings)
        self.save_settings_btn.pack(side="right")

        self._configure_scales()
        self.offset_scale.set(self.position_offset_var.get())
        self._set_parameters_enabled(False)

    def _tr(self, key: str, **kwargs) -> str:
        lang = self.language_var.get() if hasattr(self, "language_var") else DEFAULT_LANGUAGE
        bundle = I18N.get(lang, I18N[DEFAULT_LANGUAGE])
        fallback = I18N[DEFAULT_LANGUAGE]
        template = bundle.get(key, fallback.get(key, key))
        try:
            return template.format(**kwargs)
        except Exception:
            return template

    def _language_label(self, lang: str) -> str:
        return self._tr(f"language.{lang}")

    def _language_id_from_label(self, label: str) -> str:
        for lang in LANGUAGE_IDS:
            if self._language_label(lang) == label:
                return lang
        return DEFAULT_LANGUAGE

    def _source_label(self, source_id: str) -> str:
        return self._tr(f"source.{source_id}")

    def _source_id_from_label(self, label: str) -> str:
        for source_id in SOURCE_IDS:
            if self._source_label(source_id) == label:
                return source_id
        return SOURCE_MANUAL

    def _effect_ids(self) -> tuple[str, ...]:
        return (EFFECT_PARTIAL, EFFECT_FROM_SIDE, EFFECT_FROM_CENTER, EFFECT_TO_CENTER)

    def _effect_label(self, effect_id: str) -> str:
        return self._tr(f"effect.{effect_id}")

    def _effect_id_from_label(self, label: str) -> str:
        for effect_id in self._effect_ids():
            if self._effect_label(effect_id) == label:
                return effect_id
        return EFFECT_PARTIAL

    def _localize_source_message(self, source_id: str, message: str) -> str:
        text = (message or "").strip()
        if not text:
            return text
        if text == "Connecting...":
            return self._tr("source.connecting")
        if text == "Config is incomplete":
            return self._tr("source.config_incomplete")
        if text == "WS connected, authorizing":
            return self._tr("source.ws_auth")
        if text == "Subscribed to state changes":
            return self._tr("source.ws_subscribed")
        if text == "WS disconnected":
            return self._tr("source.ws_disconnected")
        if text == "Invalid min/max range":
            return self._tr("source.invalid_min_max")
        if text == "Connected and subscribed":
            return self._tr("source.connected_subscribed")
        if text == "Payload value is unknown":
            return self._tr("source.payload_unknown")
        if text.startswith("WS error: "):
            return self._tr("source.ws_error", error=text[len("WS error: ") :])
        if text.startswith("WS failed: "):
            return self._tr("source.ws_failed", error=text[len("WS failed: ") :])
        if text.startswith("Sensor value is unknown: "):
            return self._tr("source.sensor_unknown", value=text[len("Sensor value is unknown: ") :])
        if text.startswith("Out of range: "):
            return self._tr("source.out_of_range", value=text[len("Out of range: ") :])
        if text.startswith("Connect failed: "):
            return self._tr("source.connect_failed", error=text[len("Connect failed: ") :])
        if text.startswith("Connect rejected: "):
            return self._tr("source.connect_rejected", code=text[len("Connect rejected: ") :])
        if text.startswith("Disconnected: "):
            return self._tr("source.disconnected", code=text[len("Disconnected: ") :])
        return text

    def _refresh_localized_ui(self):
        self.title(self._tr("title"))
        self.left_title_label.configure(text=self._tr("frame.devices"))
        self.conn_frame.configure(text=self._tr("frame.connection"))
        self.info_frame.configure(text=self._tr("frame.info"))
        self.general_frame.configure(text=self._tr("frame.general_settings"))
        self.source_frame.configure(text=self._tr("frame.data_source"))
        self.manual_frame.configure(text=self._tr("frame.manual"))
        self.ha_frame.configure(text=self._tr("frame.home_assistant"))
        self.mqtt_frame.configure(text=self._tr("frame.mqtt"))
        self.language_label.configure(text=self._tr("language"))
        self.ip_label.configure(text=self._tr("label.ip"))
        self.port_label.configure(text=self._tr("label.port"))
        self.timeout_label.configure(text=self._tr("label.timeout"))
        self.udp_port_label.configure(text=self._tr("label.udp_port"))
        self.status_label.configure(text=self._tr("label.status"))
        self.leds_label.configure(text=self._tr("label.leds"))
        self.counted_position_label.configure(text=self._tr("label.counted_position"))
        self.discovery_label.configure(text=self._tr("label.discovery"))
        self.secrets_storage_label.configure(text=self._tr("label.secrets_storage"))
        self.offset_label.configure(text=self._tr("label.offset"))
        self.effect_label.configure(text=self._tr("label.effect"))
        self.additional_settings_label.configure(text=self._tr("label.additional_settings"))
        self.mode_label.configure(text=self._tr("label.mode"))
        self.manual_position_label.configure(text=self._tr("label.manual_position"))
        self.ha_status_caption_label.configure(text=self._tr("label.source_status"))
        self.mqtt_status_caption_label.configure(text=self._tr("label.source_status"))
        self.ha_last_raw_label.configure(text=self._tr("label.last_raw"))
        self.ha_last_numeric_label.configure(text=self._tr("label.last_numeric"))
        self.ha_last_position_label.configure(text=self._tr("label.last_position"))
        self.ha_url_label.configure(text=self._tr("label.ha_url"))
        self.ha_token_label.configure(text=self._tr("label.token"))
        self.ha_entity_label.configure(text=self._tr("label.entity_id"))
        self.ha_min_label.configure(text=self._tr("label.min"))
        self.ha_max_label.configure(text=self._tr("label.max"))
        self.ha_invert_check.configure(text=self._tr("label.invert"))
        self.mqtt_last_raw_label.configure(text=self._tr("label.last_raw"))
        self.mqtt_last_numeric_label.configure(text=self._tr("label.last_numeric"))
        self.mqtt_last_position_label.configure(text=self._tr("label.last_position"))
        self.mqtt_host_label.configure(text=self._tr("label.host"))
        self.mqtt_port_label.configure(text=self._tr("label.port"))
        self.mqtt_topic_label.configure(text=self._tr("label.topic"))
        self.mqtt_username_label.configure(text=self._tr("label.username"))
        self.mqtt_password_label.configure(text=self._tr("label.password"))
        self.mqtt_tls_check.configure(text=self._tr("label.use_tls"))
        self.mqtt_qos_label.configure(text=self._tr("label.qos"))
        self.mqtt_min_label.configure(text=self._tr("label.min"))
        self.mqtt_max_label.configure(text=self._tr("label.max"))
        self.mqtt_invert_check.configure(text=self._tr("label.invert"))
        self.save_settings_btn.configure(text=self._tr("button.save_settings"))
        self.lit_label_var.set(self._tr("label.leds_each_side"))
        self._advanced_params_btn_text.set(
            self._tr("advanced.open") if self._advanced_params_open else self._tr("advanced.closed")
        )
        self.language_combo.configure(values=[self._language_label(code) for code in LANGUAGE_IDS])
        self.language_display_var.set(self._language_label(self.language_var.get()))
        self.source_mode_combo.configure(values=[self._source_label(source_id) for source_id in SOURCE_IDS])
        self.source_display_var.set(self._source_label(self.source_mode_var.get()))
        self.effect_mode_combo.configure(values=[self._effect_label(effect_id) for effect_id in self._effect_ids()])
        self.effect_display_var.set(self._effect_label(self.effect_mode_var.get()))
        self._set_secret_storage_status(from_settings=bool(self._secrets_in_settings or (not self._secret_store.available)))
        self._update_counted_position()

    def _on_language_change(self, _event=None):
        lang = self._language_id_from_label(self.language_display_var.get())
        if lang == self.language_var.get():
            return
        self.language_var.set(lang)
        self._refresh_localized_ui()
        self._persist_settings(silent=True)

    def _http_url(self, ip, path, port=None):
        if port is None:
            port = self.port_var.get()
        return f"http://{ip}:{port}{path}"

    def _on_right_frame_configure(self, _event):
        self.right_canvas.configure(scrollregion=self.right_canvas.bbox("all"))

    def _on_right_canvas_configure(self, event):
        self.right_canvas.itemconfigure(self._right_canvas_window, width=event.width)

    def _bind_right_mousewheel(self, _event):
        self.bind_all("<MouseWheel>", self._on_right_mousewheel)
        self.bind_all("<Button-4>", self._on_right_mousewheel)
        self.bind_all("<Button-5>", self._on_right_mousewheel)

    def _unbind_right_mousewheel(self, _event):
        self.unbind_all("<MouseWheel>")
        self.unbind_all("<Button-4>")
        self.unbind_all("<Button-5>")

    def _on_right_mousewheel(self, event):
        delta = 0
        if hasattr(event, "num") and event.num in (4, 5):
            delta = -1 if event.num == 4 else 1
        elif getattr(event, "delta", 0):
            if abs(event.delta) >= 120:
                delta = int(-event.delta / 120)
            else:
                delta = -1 if event.delta > 0 else 1
        if delta != 0:
            self.right_canvas.yview_scroll(delta, "units")

    def _set_status(self, text):
        self.after(0, lambda: self.status_var.set(text))

    def _load_secret(self, key: str, fallback: str = "") -> str:
        secret = self._secret_store.get(key)
        if secret is not None:
            return secret
        return fallback or ""

    def _persist_secrets(self) -> bool:
        if not self._secret_store.available:
            return False
        ha_ok = self._secret_store.set(self._ha_token_secret_key, self.ha_token_var.get())
        mqtt_ok = self._secret_store.set(self._mqtt_password_secret_key, self.mqtt_password_var.get())
        return ha_ok and mqtt_ok

    def _set_secret_storage_status(self, from_settings: bool):
        if from_settings:
            self.secret_storage_var.set(self._tr("status.secrets_fallback"))
            self.secret_storage_label.configure(foreground="#a12121")
            return
        self.secret_storage_var.set(self._tr("status.secrets_keychain"))
        self.secret_storage_label.configure(foreground="#1f7a1f")

    def _toggle_advanced_params(self):
        if str(self.advanced_params_btn.cget("state")) == "disabled":
            return
        self._advanced_params_open = not self._advanced_params_open
        if self._advanced_params_open:
            self.advanced_params_frame.grid(row=1, column=0, columnspan=3, sticky="ew")
            self._advanced_params_btn_text.set(self._tr("advanced.open"))
            return
        self.advanced_params_frame.grid_remove()
        self._advanced_params_btn_text.set(self._tr("advanced.closed"))

    def _set_parameters_enabled(self, enabled):
        state = "normal" if enabled else "disabled"
        if not enabled and self._advanced_params_open:
            self._advanced_params_open = False
            self.advanced_params_frame.grid_remove()
            self._advanced_params_btn_text.set(self._tr("advanced.closed"))
        self.advanced_params_btn.configure(state=state)
        self.port_entry.configure(state=state)
        self.timeout_entry.configure(state=state)
        self.udp_port_entry.configure(state=state)
        self.effect_mode_combo.configure(state="readonly" if enabled else "disabled")
        self.offset_scale.configure(state=state)
        self._update_source_controls()

    def _update_source_controls(self):
        _connected = self._connected_ip is not None
        source_mode = self.source_mode_var.get()
        effect_mode = self.effect_mode_var.get()

        self.source_display_var.set(self._source_label(source_mode))
        self.effect_display_var.set(self._effect_label(effect_mode))
        self.source_mode_combo.configure(state="readonly")
        self.effect_mode_combo.configure(state="readonly")
        if effect_mode == EFFECT_PARTIAL:
            self.additional_settings_label.grid()
            self.partial_effect_frame.grid()
            self.lit_scale.configure(state="normal")
        else:
            self.additional_settings_label.grid_remove()
            self.partial_effect_frame.grid_remove()
            self.lit_scale.configure(state="disabled")
        self.lit_label_var.set(self._tr("label.leds_each_side"))
        if source_mode == SOURCE_MANUAL:
            self.manual_frame.grid()
        else:
            self.manual_frame.grid_remove()
        self.pos_scale.configure(state="normal" if source_mode == SOURCE_MANUAL else "disabled")

        if source_mode == SOURCE_HA_WS:
            self.ha_frame.grid()
            self.mqtt_frame.grid_remove()
        elif source_mode == SOURCE_MQTT:
            self.ha_frame.grid_remove()
            self.mqtt_frame.grid()
        else:
            self.ha_frame.grid_remove()
            self.mqtt_frame.grid_remove()

        ha_state = "normal" if source_mode == SOURCE_HA_WS else "disabled"
        for widget in [
            self.ha_url_entry,
            self.ha_token_entry,
            self.ha_entity_entry,
            self.ha_min_entry,
            self.ha_max_entry,
            self.ha_invert_check,
        ]:
            widget.configure(state=ha_state)

        mqtt_state = "normal" if source_mode == SOURCE_MQTT else "disabled"
        for widget in [
            self.mqtt_host_entry,
            self.mqtt_port_entry,
            self.mqtt_topic_entry,
            self.mqtt_username_entry,
            self.mqtt_password_entry,
            self.mqtt_tls_check,
            self.mqtt_qos_entry,
            self.mqtt_min_entry,
            self.mqtt_max_entry,
            self.mqtt_invert_check,
        ]:
            widget.configure(state=mqtt_state)

    def _set_source_status(self, source_id: str, text: str, level: str = "info"):
        prefix = _status_prefix(level)
        rendered = f"{prefix} {text}".strip()
        if source_id == SOURCE_HA_WS:
            self.ha_source_status_var.set(rendered)
            self.ha_status_label.configure(foreground=_status_color(level))
            return
        if source_id == SOURCE_MQTT:
            self.mqtt_source_status_var.set(rendered)
            self.mqtt_status_label.configure(foreground=_status_color(level))

    def _set_all_source_status_idle(self):
        self._set_source_status(SOURCE_HA_WS, self._tr("status.not_active"), "info")
        self._set_source_status(SOURCE_MQTT, self._tr("status.not_active"), "info")
        self._clear_source_values(SOURCE_HA_WS)
        self._clear_source_values(SOURCE_MQTT)

    def _set_source_values(self, source_id: str, raw_value=None, numeric_value=None, position_percent=None):
        raw_text = "-" if raw_value is None else str(raw_value)
        numeric_text = "-" if numeric_value is None else f"{numeric_value:.2f}"
        pos_text = "-" if position_percent is None else f"{position_percent:.1f}%"
        if source_id == SOURCE_HA_WS:
            self.ha_raw_value_var.set(raw_text)
            self.ha_numeric_value_var.set(numeric_text)
            self.ha_position_value_var.set(pos_text)
            return
        if source_id == SOURCE_MQTT:
            self.mqtt_raw_value_var.set(raw_text)
            self.mqtt_numeric_value_var.set(numeric_text)
            self.mqtt_position_value_var.set(pos_text)

    def _clear_source_values(self, source_id: str):
        self._set_source_values(source_id, None, None, None)

    def connect(self):
        ip = self.ip_var.get().strip()
        if not ip:
            self.status_var.set(self._tr("status.enter_ip"))
            return
        current_port = int(self.port_var.get())
        if self._connected_ip == ip and self._connected_port == current_port:
            self.status_var.set(self._tr("status.already_connected"))
            return
        if self._connected_ip:
            self.disconnect(show_status=False)
        self._save_current_mode(ip, current_port)
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._connected_ip = ip
        self._connected_port = current_port
        self.status_var.set(self._tr("status.udp_ready"))
        self._set_parameters_enabled(True)
        self._update_devices(self._devices)
        self._load_led_count(ip, current_port)
        self._restart_source()

    def disconnect(self, show_status=True):
        self._stop_source()
        self._object_present = False
        self._presence_lost_at = None
        restored = self._restore_previous_mode()
        self._cancel_animation_jobs()
        self._led_levels = []
        self._target_lit = set()
        self._should_turn_on = []
        self._should_turn_off = []
        self._teardown_connection()
        self._set_parameters_enabled(False)
        self._update_devices(self._devices)
        if show_status:
            if restored:
                self.status_var.set(self._tr("status.disconnected_restored"))
            else:
                self.status_var.set(self._tr("status.disconnected"))

    def _start_discovery(self):
        if Zeroconf is None:
            self.discovery_var.set(self._tr("status.discovery_unavailable"))
            self._set_status(self._tr("status.mdns_unavailable"))
            return
        try:
            self._zc = Zeroconf()
            self._listener = WledServiceListener(self)
            self._browser = ServiceBrowser(self._zc, "_wled._tcp.local.", self._listener)
            self.discovery_var.set(self._tr("status.discovery_listening_short"))
            self._set_status(self._tr("status.discovery_listening"))
        except Exception as e:
            self.discovery_var.set(self._tr("status.discovery_failed_short"))
            self._set_status(self._tr("status.discovery_failed", error=e))

    def _stop_discovery(self):
        if self._devices_sync_after_id is not None:
            try:
                self.after_cancel(self._devices_sync_after_id)
            except Exception:
                pass
            self._devices_sync_after_id = None
        self._browser = None
        self._listener = None
        if self._zc is not None:
            try:
                self._zc.close()
            except Exception:
                pass
        self._zc = None
        self.discovery_var.set(self._tr("status.discovery_stopped"))

    def _on_service_add_or_update(self, zc, service_type, name):
        info = zc.get_service_info(service_type, name, timeout=1500)
        if not info or not info.addresses:
            return
        ip = socket.inet_ntoa(info.addresses[0])
        port = info.port or DEFAULT_PORT
        disp = name.split("._")[0] if "._" in name else name
        self.after(0, lambda: self._upsert_service(name, (disp, ip, port)))

    def _on_service_remove(self, name):
        self.after(0, lambda: self._remove_service(name))

    def _upsert_service(self, name, entry):
        self._services_by_name[name] = entry
        self._schedule_devices_sync()

    def _remove_service(self, name):
        if name in self._services_by_name:
            del self._services_by_name[name]
        self._schedule_devices_sync()

    def _schedule_devices_sync(self):
        if self._devices_sync_after_id is not None:
            try:
                self.after_cancel(self._devices_sync_after_id)
            except Exception:
                pass
        self._devices_sync_after_id = self.after(
            DISCOVERY_DEBOUNCE_MS, self._sync_devices_from_services
        )

    def _sync_devices_from_services(self):
        self._devices_sync_after_id = None
        dedup = {}
        for disp, ip, port in self._services_by_name.values():
            key = (ip, port)
            if key not in dedup:
                dedup[key] = (disp, ip, port)
        devices = sorted(dedup.values(), key=lambda item: (item[0].lower(), item[1], item[2]))
        self._update_devices(devices)
        self.discovery_var.set(self._tr("status.discovery_devices_count", count=len(devices)))

    def _update_devices(self, devices):
        prev_key = self._selected_device_key
        self._devices = devices
        self.device_list.delete(0, tk.END)
        for name, ip, port in self._devices:
            is_connected = self._connected_ip == ip and self._connected_port == port
            prefix = "● " if is_connected else "  "
            idx = self.device_list.size()
            self.device_list.insert(tk.END, f"{prefix}{name} ({ip}:{port})")
            if is_connected:
                self.device_list.itemconfig(idx, foreground="#1aa34a")
        if not self._devices:
            self.device_list.insert(tk.END, self._tr("status.no_devices_found"))
            self._selected_device_key = None
            if self._connected_ip:
                self.disconnect(show_status=False)
                self.status_var.set(self._tr("status.connected_device_disappeared"))
            return

        selected_idx = None
        if prev_key:
            for idx, (_, ip, port) in enumerate(self._devices):
                if (ip, port) == prev_key:
                    selected_idx = idx
                    break
        if selected_idx is None:
            for idx, (_, ip, port) in enumerate(self._devices):
                if self._connected_ip == ip and self._connected_port == port:
                    selected_idx = idx
                    break
        if selected_idx is None:
            selected_idx = 0

        self.device_list.selection_clear(0, tk.END)
        self.device_list.selection_set(selected_idx)
        self.device_list.activate(selected_idx)
        self._selected_device_key = (self._devices[selected_idx][1], self._devices[selected_idx][2])
        if self._connected_ip and not any(
            ip == self._connected_ip and port == self._connected_port for _, ip, port in self._devices
        ):
            self.disconnect(show_status=False)
            self.status_var.set(self._tr("status.connected_device_disappeared"))

    def _on_device_click(self, evt):
        if not self._devices:
            return
        idx = self.device_list.nearest(evt.y)
        bbox = self.device_list.bbox(idx)
        if not bbox:
            return
        _x, y, _w, h = bbox
        if evt.y < y or evt.y > (y + h):
            return
        self._activate_device_by_index(idx)

    def _on_device_activate_selected(self, _evt):
        sel = self.device_list.curselection()
        if not sel:
            return
        self._activate_device_by_index(sel[0])

    def _activate_device_by_index(self, idx):
        if idx < 0 or idx >= len(self._devices):
            return
        name, ip, port = self._devices[idx]
        self.ip_var.set(ip)
        self.port_var.set(port)
        self._selected_device_key = (ip, port)
        if self._connected_ip:
            was_same_device = self._connected_ip == ip and self._connected_port == port
            self.disconnect()
            if was_same_device:
                self.status_var.set(self._tr("status.disconnected_device", name=name, ip=ip, port=port))
            return
        self.connect()

    def _load_led_count(self, ip, port):
        try:
            info = http_json(self._http_url(ip, "/json/info", port), self.timeout_var.get())
            leds = info.get("leds", {}) if isinstance(info, dict) else {}
            count = leds.get("count")
            if not isinstance(count, int) or count <= 0:
                raise ValueError(self._tr("status.led_count_not_found", count=count))
            self.total_leds_var.set(int(count))
            if self.lit_count_var.get() == 0:
                self.lit_count_var.set(max(1, int(count * 0.1)))
            self._configure_scales()
            self.status_var.set(self._tr("status.connected_total_leds", count=count))
        except Exception as e:
            self.status_var.set(self._tr("status.led_read_failed", error=e))

    def _configure_scales(self):
        actual_total = self.total_leds_var.get()
        if actual_total > 0:
            total = actual_total
            lit = max(0, min(self.lit_count_var.get(), total))
        else:
            # Before device info is loaded keep the configured value instead of clamping to 1.
            lit = max(1, int(self.lit_count_var.get()))
            total = max(1, lit)
        pos = max(0, min(self.pos_var.get(), 100))
        self.lit_count_var.set(lit)
        self.pos_var.set(pos)
        self.lit_scale.configure(to=total)
        self.lit_scale.set(lit)
        self.pos_scale.set(pos)

    def _on_lit_change(self, _val):
        if self.total_leds_var.get() <= 0:
            return
        self.lit_count_var.set(int(float(self.lit_scale.get())))
        if self.effect_mode_var.get() == EFFECT_PARTIAL:
            self._apply_effect()

    def _on_pos_change(self, _val):
        self.pos_var.set(int(float(self.pos_scale.get())))
        if self._updating_from_source:
            return
        if self.source_mode_var.get() != SOURCE_MANUAL:
            return
        manual_position = float(self.pos_var.get())
        if self._is_manual_position_absent(manual_position):
            self._source_position_percent = None
            self._update_counted_position()
            if self._presence_lost_at is None:
                self._presence_lost_at = time.monotonic()
            return
        self._handle_new_position(manual_position)

    def _apply_position_percent(self, percent):
        self._handle_new_position(percent)

    def _on_offset_change(self, _val):
        offset = int(round(float(self.offset_scale.get())))
        offset = max(OFFSET_MIN, min(OFFSET_MAX, offset))
        self.position_offset_var.set(offset)
        self._persist_settings(silent=True)
        if self._source_position_percent is not None:
            self._handle_new_position(self._source_position_percent)

    def _handle_new_position(self, source_position_percent: float):
        source_clamped = max(0.0, min(100.0, float(source_position_percent)))
        adjusted = source_clamped + float(self.position_offset_var.get())
        adjusted_clamped = max(0.0, min(100.0, adjusted))
        self._source_position_percent = source_clamped
        self._object_position_percent = adjusted_clamped
        self._presence_lost_at = None
        self._update_counted_position()
        if self.source_mode_var.get() == SOURCE_MANUAL:
            manual_pos = int(round(source_clamped))
            self._updating_from_source = True
            self.pos_var.set(manual_pos)
            self.pos_scale.set(manual_pos)
            self._updating_from_source = False
        self._start_object_presence()
        self._apply_effect()
        self._schedule_effect_progress_if_needed()

    def _update_counted_position(self):
        if self._source_position_percent is None:
            self.counted_position_var.set(self._tr("status.counted_unavailable"))
            return
        src = self._source_position_percent
        out = self._object_position_percent
        offset = self.position_offset_var.get()
        self.counted_position_var.set(self._tr("status.counted_position", out=out, src=src, offset=offset))

    def _clear_segment_with_fade(self):
        self._object_present = False
        self._presence_lost_at = None
        self._stop_effect_progress()
        total = self.total_leds_var.get()
        if total <= 0:
            return
        self._ensure_led_levels_size(total)
        self._target_lit = set()
        self._refresh_pending_arrays(total)
        self._animate_segment(total)

    def _start_object_presence(self):
        self._presence_lost_at = None
        if self._object_present:
            return
        self._object_present = True
        self._effect_started_at = time.monotonic()
        self._effect_side = "left" if self._object_position_percent <= 50.0 else "right"

    def _apply_effect(self):
        total = self.total_leds_var.get()
        if total <= 0:
            return
        if not self._object_present:
            self._clear_segment_with_fade()
            return
        self._ensure_led_levels_size(total)
        effect_mode = self.effect_mode_var.get()
        elapsed = max(0.0, time.monotonic() - self._effect_started_at)
        self._target_lit = self._build_effect_target(total, effect_mode, elapsed)
        self._refresh_pending_arrays(total)
        self._animate_segment(total)

    def _schedule_effect_progress_if_needed(self):
        self._stop_effect_progress()
        if not self._object_present:
            return
        if self.effect_mode_var.get() == EFFECT_PARTIAL:
            return
        if self._effect_progress_complete():
            return
        self._effect_progress_after_id = self.after(ANIMATION_TICK_MS, self._effect_progress_tick)

    def _effect_progress_tick(self):
        self._effect_progress_after_id = None
        if not self._object_present:
            return
        self._apply_effect()
        if not self._effect_progress_complete():
            self._effect_progress_after_id = self.after(ANIMATION_TICK_MS, self._effect_progress_tick)

    def _stop_effect_progress(self):
        if self._effect_progress_after_id is None:
            return
        try:
            self.after_cancel(self._effect_progress_after_id)
        except Exception:
            pass
        self._effect_progress_after_id = None

    def _effect_progress_complete(self) -> bool:
        elapsed = max(0.0, time.monotonic() - self._effect_started_at)
        return elapsed >= (EFFECT_RAMP_MS / 1000.0)

    def _build_effect_target(self, total: int, effect_mode: str, elapsed_sec: float) -> set[int]:
        if total <= 0:
            return set()

        center_idx = self._position_to_led_index(total, self._object_position_percent)
        if effect_mode == EFFECT_PARTIAL:
            each_side = max(0, min(self.lit_count_var.get(), total))
            start = max(0, center_idx - each_side)
            stop = min(total - 1, center_idx + each_side)
            return set(range(start, stop + 1))

        progress = min(1.0, elapsed_sec / (EFFECT_RAMP_MS / 1000.0))
        lit_count = max(1, min(total, int(round(total * progress))))
        if lit_count >= total:
            return set(range(total))

        if effect_mode == EFFECT_FROM_SIDE:
            if self._effect_side == "left":
                start = total - lit_count
                return set(range(start, total))
            return set(range(0, lit_count))

        if effect_mode == EFFECT_FROM_CENTER:
            return set(_ordered_from_center(total)[:lit_count])

        if effect_mode == EFFECT_TO_CENTER:
            return set(_ordered_to_center(total)[:lit_count])

        return set()

    def _position_to_led_index(self, total: int, percent: float) -> int:
        if total <= 1:
            return 0
        clamped = max(0.0, min(100.0, percent))
        return int(round((total - 1) * (clamped / 100.0)))

    def _cancel_animation_jobs(self):
        if self._anim_after_id is not None:
            self.after_cancel(self._anim_after_id)
            self._anim_after_id = None

    def _ensure_led_levels_size(self, total):
        if len(self._led_levels) < total:
            self._led_levels.extend([0.0] * (total - len(self._led_levels)))
        elif len(self._led_levels) > total:
            self._led_levels = self._led_levels[:total]

    def _refresh_pending_arrays(self, total):
        on_pending = []
        off_pending = []
        for idx in range(total):
            level = self._led_levels[idx]
            if idx in self._target_lit:
                if level < 1.0:
                    on_pending.append(idx)
            else:
                if level > 0.0:
                    off_pending.append(idx)
        self._should_turn_on = on_pending
        self._should_turn_off = off_pending

    def _animate_segment(self, total):
        self._cancel_animation_jobs()
        self._animate_step(total)

    def _animate_step(self, total):
        self._ensure_led_levels_size(total)
        if total <= 0:
            self._anim_after_id = None
            return
        on_step = ANIMATION_TICK_MS / float(TURN_ON_INTERVAL_MS)
        off_step = ANIMATION_TICK_MS / float(TURN_OFF_INTERVAL_MS)

        changed = False
        for idx in self._should_turn_on:
            new_level = min(1.0, self._led_levels[idx] + on_step)
            if new_level != self._led_levels[idx]:
                self._led_levels[idx] = new_level
                changed = True
        for idx in self._should_turn_off:
            new_level = max(0.0, self._led_levels[idx] - off_step)
            if new_level != self._led_levels[idx]:
                self._led_levels[idx] = new_level
                changed = True

        if changed:
            self._send_drgb_frame_levels(total, self._led_levels[:total])

        self._refresh_pending_arrays(total)
        if self._should_turn_on or self._should_turn_off:
            self._anim_after_id = self.after(ANIMATION_TICK_MS, lambda: self._animate_step(total))
        else:
            self._anim_after_id = None

    def _send_drgb_frame_levels(self, total, levels):
        if total > 490:
            self.status_var.set(self._tr("status.drgb_limit"))
            return

        try:
            if self._sock is None:
                self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            ip = self._connected_ip or self.ip_var.get().strip()
            port = int(self.udp_port_var.get())
            pkt = bytearray([2, 2])
            for i in range(total):
                level = levels[i] if i < len(levels) else 0.0
                level = max(0.0, min(1.0, level))
                pkt.extend(
                    [
                        int(DEFAULT_COLOR[0] * level),
                        int(DEFAULT_COLOR[1] * level),
                        int(DEFAULT_COLOR[2] * level),
                    ]
                )
            self._sock.sendto(pkt, (ip, port))
            self.status_var.set(self._tr("status.ok"))
        except Exception as e:
            self.status_var.set(self._tr("status.send_failed", error=e))

    def _save_current_mode(self, ip, port):
        self._saved_mode_ip = None
        self._saved_mode_port = None
        self._saved_mode_state = None
        try:
            state = http_json(self._http_url(ip, "/json/state", port), self.timeout_var.get())
            payload = self._build_restore_payload(state)
            if payload:
                self._saved_mode_ip = ip
                self._saved_mode_port = port
                self._saved_mode_state = payload
        except Exception as e:
            self.status_var.set(self._tr("status.mode_save_failed", error=e))

    def _build_restore_payload(self, state):
        if not isinstance(state, dict):
            return None
        payload = {}
        for key in ("on", "bri", "transition", "ps", "pl", "mainseg", "seg", "nl", "lor", "live"):
            if key in state:
                payload[key] = state[key]
        return payload if payload else None

    def _restore_previous_mode(self):
        ip = self._saved_mode_ip
        port = self._saved_mode_port
        state = self._saved_mode_state
        self._saved_mode_ip = None
        self._saved_mode_port = None
        self._saved_mode_state = None
        if not ip or not port or not state:
            return False
        try:
            http_post_json(self._http_url(ip, "/json/state", port), state, self.timeout_var.get())
            return True
        except Exception as e:
            self.status_var.set(self._tr("status.mode_restore_failed", error=e))
            return False

    def _teardown_connection(self):
        if self._sock is not None:
            try:
                self._sock.close()
            except Exception:
                pass
        self._sock = None
        self._connected_ip = None
        self._connected_port = None

    def _on_source_mode_change(self, _event=None):
        self.source_mode_var.set(self._source_id_from_label(self.source_display_var.get()))
        self._update_source_controls()
        self._persist_settings(silent=True)
        if self._connected_ip:
            self._restart_source()

    def _on_effect_mode_change(self, _event=None):
        self.effect_mode_var.set(self._effect_id_from_label(self.effect_display_var.get()))
        self._update_source_controls()
        self._persist_settings(silent=True)
        if not self._connected_ip:
            return
        if self.source_mode_var.get() == SOURCE_MANUAL and self._is_manual_position_absent(float(self.pos_var.get())):
            self._source_position_percent = None
            self._update_counted_position()
            if self._presence_lost_at is None:
                self._presence_lost_at = time.monotonic()
            return
        self._effect_started_at = time.monotonic()
        if self._source_position_percent is None and self.source_mode_var.get() == SOURCE_MANUAL:
            self._source_position_percent = float(self.pos_var.get())
        if self._source_position_percent is not None:
            self._handle_new_position(self._source_position_percent)
        else:
            self._apply_effect()
            self._schedule_effect_progress_if_needed()

    def _restart_source(self):
        self._stop_source()
        self._object_present = False
        self._presence_lost_at = None
        self._source_position_percent = None
        source_mode = self.source_mode_var.get()
        self._set_all_source_status_idle()
        if source_mode in (SOURCE_HA_WS, SOURCE_MQTT):
            self._set_source_status(source_mode, self._tr("status.source_starting"), "info")
        self._active_source = build_source(source_mode, self._source_config_by_id(source_mode))
        self._active_source.start()
        if source_mode == SOURCE_MANUAL:
            manual_position = float(self.pos_var.get())
            if self._is_manual_position_absent(manual_position):
                self._source_position_percent = None
                self._update_counted_position()
                self._presence_lost_at = time.monotonic()
            else:
                self._handle_new_position(manual_position)
        else:
            self._update_counted_position()

    def _stop_source(self):
        active_mode = self.source_mode_var.get()
        self._stop_effect_progress()
        if self._active_source is not None:
            try:
                self._active_source.stop()
            except Exception:
                pass
        if active_mode in (SOURCE_HA_WS, SOURCE_MQTT):
            self._set_source_status(active_mode, self._tr("status.source_stopped"), "info")
            self._object_present = False
            self._presence_lost_at = None
            self._source_position_percent = None
        self._active_source = build_source(SOURCE_MANUAL, {})

    def _schedule_source_poll(self):
        if self._source_poll_after_id is not None:
            try:
                self.after_cancel(self._source_poll_after_id)
            except Exception:
                pass
        self._source_poll_after_id = self.after(SOURCE_POLL_MS, self._poll_source)

    def _poll_source(self):
        if self._connected_ip and self._active_source is not None:
            update = self._active_source.poll()
            now = time.monotonic()
            if update is not None:
                mode = self.source_mode_var.get()
                if mode in (SOURCE_HA_WS, SOURCE_MQTT):
                    self._set_source_values(mode, update.raw_value, update.numeric_value, update.position_percent)
                if update.position_percent is not None:
                    self._apply_position_percent(update.position_percent)
                elif mode in (SOURCE_HA_WS, SOURCE_MQTT) and not update.known:
                    self._source_position_percent = None
                    self._update_counted_position()
                    if self._presence_lost_at is None:
                        self._presence_lost_at = now
                if update.deactivate_output:
                    if mode in (SOURCE_HA_WS, SOURCE_MQTT) and self._presence_lost_at is None:
                        self._presence_lost_at = now
                if update.message:
                    localized_msg = self._localize_source_message(mode, update.message)
                    if mode in (SOURCE_HA_WS, SOURCE_MQTT):
                        self._set_source_status(mode, localized_msg, update.status_level)
                    if update.status_level == "error":
                        self.status_var.set(localized_msg)
            mode = self.source_mode_var.get()
            if mode in (SOURCE_HA_WS, SOURCE_MQTT) and self._presence_lost_at is not None:
                if (now - self._presence_lost_at) * 1000.0 >= PRESENCE_RELEASE_MS:
                    self._clear_segment_with_fade()
        self._source_poll_after_id = self.after(SOURCE_POLL_MS, self._poll_source)

    def _source_config_by_id(self, source_id: str) -> dict:
        if source_id == SOURCE_HA_WS:
            return {
                "url": self.ha_url_var.get(),
                "token": self.ha_token_var.get(),
                "entity_id": self.ha_entity_var.get(),
                "min_value": float(self.ha_min_var.get()),
                "max_value": float(self.ha_max_var.get()),
                "invert": bool(self.ha_invert_var.get()),
            }
        if source_id == SOURCE_MQTT:
            return {
                "host": self.mqtt_host_var.get(),
                "port": int(self.mqtt_port_var.get()),
                "topic": self.mqtt_topic_var.get(),
                "username": self.mqtt_username_var.get(),
                "password": self.mqtt_password_var.get(),
                "use_tls": bool(self.mqtt_tls_var.get()),
                "qos": int(self.mqtt_qos_var.get()),
                "min_value": float(self.mqtt_min_var.get()),
                "max_value": float(self.mqtt_max_var.get()),
                "invert": bool(self.mqtt_invert_var.get()),
            }
        return {}

    def _collect_settings(self, store_plain_secrets: bool):
        all_sources = deepcopy(self._default_sources)
        for source_id in SOURCE_IDS:
            all_sources[source_id] = _deep_merge_dict(
                all_sources.get(source_id, {}),
                self._source_config_by_id(source_id),
            )
        ha_cfg = all_sources.get(SOURCE_HA_WS, {})
        mqtt_cfg = all_sources.get(SOURCE_MQTT, {})
        ha_cfg["token_secret_key"] = self._ha_token_secret_key
        mqtt_cfg["password_secret_key"] = self._mqtt_password_secret_key
        if not store_plain_secrets:
            ha_cfg["token"] = ""
            mqtt_cfg["password"] = ""
        return {
            "language": self.language_var.get(),
            "source_mode": self.source_mode_var.get(),
            "leds_each_side": int(self.lit_count_var.get()),
            "lit_count": int(self.lit_count_var.get()),
            "partial_leds_each_side": int(self.lit_count_var.get()),
            "effect_mode": self.effect_mode_var.get(),
            "position_offset_percent": int(self.position_offset_var.get()),
            "position_percent": int(self.pos_var.get()),
            "sources": all_sources,
        }

    def _is_manual_position_absent(self, position: float) -> bool:
        return position <= 0.0 or position >= 100.0

    def _persist_settings(self, silent=False):
        try:
            secrets_saved = self._persist_secrets()
            store_plain_secrets = not secrets_saved
            self._settings_store.save(self._collect_settings(store_plain_secrets=store_plain_secrets))
            self._set_secret_storage_status(from_settings=store_plain_secrets)
            if not silent:
                if store_plain_secrets:
                    self.status_var.set(self._tr("status.settings_saved_plain"))
                else:
                    self.status_var.set(self._tr("status.settings_saved"))
        except Exception as exc:
            self.status_var.set(self._tr("status.settings_save_failed", error=exc))

    def _on_close(self):
        self.unbind_all("<MouseWheel>")
        self.unbind_all("<Button-4>")
        self.unbind_all("<Button-5>")
        if self._source_poll_after_id is not None:
            try:
                self.after_cancel(self._source_poll_after_id)
            except Exception:
                pass
            self._source_poll_after_id = None
        self._persist_settings(silent=True)
        self._stop_source()
        self._stop_discovery()
        self.disconnect(show_status=False)
        self.destroy()


def _deep_merge_dict(base: dict, override: dict) -> dict:
    out = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _deep_merge_dict(out[key], value)
        else:
            out[key] = value
    return out


def _merge_source_configs(defaults: dict, loaded: dict) -> dict:
    merged = deepcopy(defaults)
    if not isinstance(loaded, dict):
        return merged
    for source_id, cfg in loaded.items():
        if source_id not in merged or not isinstance(cfg, dict):
            continue
        merged[source_id] = _deep_merge_dict(merged[source_id], cfg)
    return merged


def _ordered_from_center(total: int) -> list[int]:
    order = []
    left = (total - 1) // 2
    right = total // 2
    step = 0
    while len(order) < total:
        l_idx = left - step
        r_idx = right + step
        if 0 <= l_idx < total:
            order.append(l_idx)
        if 0 <= r_idx < total and r_idx != l_idx:
            order.append(r_idx)
        step += 1
    return order


def _ordered_to_center(total: int) -> list[int]:
    order = []
    left = 0
    right = total - 1
    while left <= right:
        order.append(left)
        if right != left:
            order.append(right)
        left += 1
        right -= 1
    return order


def _status_prefix(level: str) -> str:
    if level == "ok":
        return "[OK]"
    if level == "warn":
        return "[WARN]"
    if level == "error":
        return "[ERROR]"
    return "[INFO]"


def _status_color(level: str) -> str:
    if level == "ok":
        return "#1f7a1f"
    if level == "warn":
        return "#946200"
    if level == "error":
        return "#a12121"
    return "#555555"
