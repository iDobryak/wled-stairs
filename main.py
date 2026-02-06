#!/usr/bin/env python3
import json
import socket
import urllib.request
import tkinter as tk
from tkinter import ttk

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
WINDOW_WIDTH = 920
WINDOW_HEIGHT = 420
WINDOW_MIN_WIDTH = 820
WINDOW_MIN_HEIGHT = 380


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
        self.title("WLED Control")
        self.geometry(f"{WINDOW_WIDTH}x{WINDOW_HEIGHT}")
        self.minsize(WINDOW_MIN_WIDTH, WINDOW_MIN_HEIGHT)

        self.ip_var = tk.StringVar(value="")
        self.port_var = tk.IntVar(value=DEFAULT_PORT)
        self.timeout_var = tk.DoubleVar(value=DEFAULT_TIMEOUT)
        self.udp_port_var = tk.IntVar(value=DEFAULT_UDP_PORT)
        self.total_leds_var = tk.IntVar(value=0)
        self.lit_count_var = tk.IntVar(value=0)
        self.pos_var = tk.IntVar(value=0)
        self.status_var = tk.StringVar(value="Listening for WLED via mDNS...")
        self.discovery_var = tk.StringVar(value="Starting...")
        self._advanced_params_open = False
        self._advanced_params_btn_text = tk.StringVar(value="Additional parameters ▸")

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
        self._devices_sync_after_id = None
        self._zc = None
        self._browser = None
        self._listener = None

        self._build_ui()
        self._start_discovery()
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _build_ui(self):
        pad = {"padx": 10, "pady": 6}

        root = ttk.Frame(self)
        root.pack(fill="both", expand=True, **pad)

        left = ttk.LabelFrame(root, text="Devices")
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        right = ttk.Frame(root)
        right.grid(row=0, column=1, sticky="nsew")
        root.columnconfigure(0, weight=3, minsize=300)
        root.columnconfigure(1, weight=2, minsize=420)
        root.rowconfigure(0, weight=1)

        self.device_list = tk.Listbox(left, height=12, width=26)
        self.device_list.pack(fill="both", expand=True, padx=8, pady=8)
        self.device_list.bind("<ButtonRelease-1>", self._on_device_click)
        self.device_list.bind("<Return>", self._on_device_activate_selected)

        conn_frame = ttk.LabelFrame(right, text="Connection")
        conn_frame.pack(fill="x", **pad)
        conn_frame.columnconfigure(1, weight=1)
        conn_frame.columnconfigure(2, weight=0)

        ttk.Label(conn_frame, text="IP").grid(row=0, column=0, sticky="w", **pad)
        ttk.Entry(conn_frame, textvariable=self.ip_var, width=18).grid(
            row=0, column=1, sticky="ew", **pad
        )

        self.advanced_params_btn = ttk.Button(
            conn_frame, textvariable=self._advanced_params_btn_text, command=self._toggle_advanced_params
        )
        self.advanced_params_btn.grid(row=0, column=2, sticky="e", **pad)

        self.advanced_params_frame = ttk.Frame(conn_frame)
        self.advanced_params_frame.columnconfigure(1, weight=1)
        self.advanced_params_frame.columnconfigure(3, weight=1)
        ttk.Label(self.advanced_params_frame, text="Port").grid(row=0, column=0, sticky="w", **pad)
        self.port_entry = ttk.Entry(self.advanced_params_frame, textvariable=self.port_var, width=8)
        self.port_entry.grid(
            row=0, column=1, sticky="ew", **pad
        )
        ttk.Label(self.advanced_params_frame, text="Timeout (s)").grid(
            row=0, column=2, sticky="w", **pad
        )
        self.timeout_entry = ttk.Entry(
            self.advanced_params_frame, textvariable=self.timeout_var, width=8
        )
        self.timeout_entry.grid(
            row=0, column=3, sticky="ew", **pad
        )
        ttk.Label(self.advanced_params_frame, text="UDP Port").grid(
            row=1, column=0, sticky="w", **pad
        )
        self.udp_port_entry = ttk.Entry(
            self.advanced_params_frame, textvariable=self.udp_port_var, width=8
        )
        self.udp_port_entry.grid(
            row=1, column=1, sticky="ew", **pad
        )

        summary_frame = ttk.Frame(right)
        summary_frame.pack(fill="x", **pad)
        summary_frame.columnconfigure(1, weight=1)
        ttk.Label(summary_frame, text="Status:").grid(row=0, column=0, sticky="w")
        ttk.Label(
            summary_frame, textvariable=self.status_var, anchor="w", width=28
        ).grid(row=0, column=1, sticky="ew", padx=(4, 10))
        ttk.Label(summary_frame, text="LEDs:").grid(row=0, column=2, sticky="w")
        ttk.Label(summary_frame, textvariable=self.total_leds_var).grid(
            row=0, column=3, sticky="w", padx=(4, 10)
        )
        ttk.Label(summary_frame, text="Discovery:").grid(row=0, column=4, sticky="w")
        ttk.Label(summary_frame, textvariable=self.discovery_var).grid(
            row=0, column=5, sticky="w", padx=(4, 0)
        )

        control_frame = ttk.LabelFrame(right, text="Control")
        control_frame.pack(fill="x", **pad)

        ttk.Label(control_frame, text="Lit LEDs:").grid(row=0, column=0, sticky="w", **pad)
        self.lit_scale = ttk.Scale(
            control_frame, from_=0, to=1, orient="horizontal", command=self._on_lit_change
        )
        self.lit_scale.grid(row=0, column=1, sticky="ew", **pad)
        self.lit_value_label = ttk.Label(control_frame, textvariable=self.lit_count_var)
        self.lit_value_label.grid(row=0, column=2, sticky="w", **pad)

        ttk.Label(control_frame, text="Position (0-100%):").grid(
            row=1, column=0, sticky="w", **pad
        )
        self.pos_scale = ttk.Scale(
            control_frame, from_=0, to=100, orient="horizontal", command=self._on_pos_change
        )
        self.pos_scale.grid(row=1, column=1, sticky="ew", **pad)
        self.pos_value_label = ttk.Label(control_frame, textvariable=self.pos_var)
        self.pos_value_label.grid(row=1, column=2, sticky="w", **pad)

        control_frame.columnconfigure(1, weight=1)
        self._set_parameters_enabled(False)

    def _http_url(self, ip, path, port=None):
        if port is None:
            port = self.port_var.get()
        return f"http://{ip}:{port}{path}"

    def _set_status(self, text):
        self.after(0, lambda: self.status_var.set(text))

    def _toggle_advanced_params(self):
        if str(self.advanced_params_btn.cget("state")) == "disabled":
            return
        self._advanced_params_open = not self._advanced_params_open
        if self._advanced_params_open:
            self.advanced_params_frame.grid(row=1, column=0, columnspan=3, sticky="ew")
            self._advanced_params_btn_text.set("Additional parameters ▾")
            return
        self.advanced_params_frame.grid_remove()
        self._advanced_params_btn_text.set("Additional parameters ▸")

    def _set_parameters_enabled(self, enabled):
        state = "normal" if enabled else "disabled"
        if not enabled and self._advanced_params_open:
            self._advanced_params_open = False
            self.advanced_params_frame.grid_remove()
            self._advanced_params_btn_text.set("Additional parameters ▸")
        self.advanced_params_btn.configure(state=state)
        self.port_entry.configure(state=state)
        self.timeout_entry.configure(state=state)
        self.udp_port_entry.configure(state=state)
        self.lit_scale.configure(state=state)
        self.pos_scale.configure(state=state)

    def connect(self):
        ip = self.ip_var.get().strip()
        if not ip:
            self.status_var.set("Enter IP")
            return
        current_port = int(self.port_var.get())
        if self._connected_ip == ip and self._connected_port == current_port:
            self.status_var.set("Already connected")
            return
        if self._connected_ip:
            self.disconnect(show_status=False)
        self._save_current_mode(ip, current_port)
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._connected_ip = ip
        self._connected_port = current_port
        self.status_var.set("UDP ready (enable Receive UDP Realtime in WLED Sync settings)")
        self._set_parameters_enabled(True)
        self._update_devices(self._devices)
        self._load_led_count(ip, current_port)

    def disconnect(self, show_status=True):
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
                self.status_var.set("Disconnected: previous mode restored")
            else:
                self.status_var.set("Disconnected")

    def _start_discovery(self):
        if Zeroconf is None:
            self.discovery_var.set("Unavailable")
            self._set_status("mDNS not available. Install: pip install zeroconf")
            return
        try:
            self._zc = Zeroconf()
            self._listener = WledServiceListener(self)
            self._browser = ServiceBrowser(self._zc, "_wled._tcp.local.", self._listener)
            self.discovery_var.set("Listening")
            self._set_status("Listening for WLED via mDNS...")
        except Exception as e:
            self.discovery_var.set("Failed")
            self._set_status(f"Discovery start failed: {e}")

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
        self.discovery_var.set("Stopped")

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
        self.discovery_var.set(f"{len(devices)} device(s)")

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
            self.device_list.insert(tk.END, "No devices found")
            self._selected_device_key = None
            if self._connected_ip:
                self.disconnect(show_status=False)
                self.status_var.set("Connected device disappeared")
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
            self.status_var.set("Connected device disappeared")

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
                self.status_var.set(f"Disconnected: {name} ({ip}:{port})")
            return
        self.connect()

    def _load_led_count(self, ip, port):
        try:
            info = http_json(self._http_url(ip, "/json/info", port), self.timeout_var.get())
            leds = info.get("leds", {}) if isinstance(info, dict) else {}
            count = leds.get("count")
            if not isinstance(count, int) or count <= 0:
                raise ValueError(f"LED count not found (count={count})")
            self.total_leds_var.set(int(count))
            if self.lit_count_var.get() == 0:
                self.lit_count_var.set(max(1, int(count * 0.1)))
            self._configure_scales()
            self.status_var.set(f"Connected (total LEDs: {count})")
        except Exception as e:
            self.status_var.set(f"LED read failed: {e}")

    def _configure_scales(self):
        total = max(1, self.total_leds_var.get())
        self.lit_scale.configure(to=total)
        self.lit_scale.set(min(self.lit_count_var.get(), total))
        self.pos_scale.set(self.pos_var.get())

    def sync_state(self):
        return

    def _on_lit_change(self, _val):
        self.lit_count_var.set(int(float(self.lit_scale.get())))
        self._apply_segment()

    def _on_pos_change(self, _val):
        self.pos_var.set(int(float(self.pos_scale.get())))
        self._apply_segment()

    def _apply_segment(self):
        total = self.total_leds_var.get()
        if total <= 0:
            return
        self._ensure_led_levels_size(total)
        lit = max(0, min(self.lit_count_var.get(), total))
        pos = max(0, min(self.pos_var.get(), 100))
        start = 0
        if total > lit:
            start = int(round((total - lit) * (pos / 100.0)))
        stop = start + lit
        self._target_lit = set(range(start, stop))
        self._refresh_pending_arrays(total)
        self._animate_segment(total)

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

    def _send_drgb_frame(self, total, start, stop):
        if total > 490:
            self.status_var.set("DRGB limit is 490 LEDs (use DNRGB if needed)")
            return
        levels = [0.0] * total
        for i in range(start, stop):
            if 0 <= i < total:
                levels[i] = 1.0
        self._send_drgb_frame_levels(total, levels)

    def _send_drgb_frame_levels(self, total, levels):
        if total > 490:
            self.status_var.set("DRGB limit is 490 LEDs (use DNRGB if needed)")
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
            self.status_var.set("OK")
        except Exception as e:
            self.status_var.set(f"Send failed: {e}")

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
            self.status_var.set(f"Mode save failed: {e}")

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
            self.status_var.set(f"Mode restore failed: {e}")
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

    def _on_close(self):
        self._stop_discovery()
        self.disconnect(show_status=False)
        self.destroy()


if __name__ == "__main__":
    app = WledGui()
    app.mainloop()
