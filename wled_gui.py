#!/usr/bin/env python3
import json
import threading
import time
import urllib.error
import urllib.request
import tkinter as tk
from tkinter import ttk

DEFAULT_PORT = 80
DEFAULT_TIMEOUT = 3
DEFAULT_COLOR = [255, 255, 255]


def http_json(url, timeout, payload=None):
    data = None
    headers = {"Content-Type": "application/json"}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


class WledGui(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("WLED Control")
        self.geometry("520x360")

        self.ip_var = tk.StringVar(value="")
        self.port_var = tk.IntVar(value=DEFAULT_PORT)
        self.timeout_var = tk.DoubleVar(value=DEFAULT_TIMEOUT)
        self.total_leds_var = tk.IntVar(value=0)
        self.lit_count_var = tk.IntVar(value=0)
        self.pos_var = tk.IntVar(value=0)
        self.on_var = tk.BooleanVar(value=False)
        self.status_var = tk.StringVar(value="Not connected")

        self._update_lock = threading.Lock()
        self._pending_update = None

        self._build_ui()

    def _build_ui(self):
        pad = {"padx": 10, "pady": 6}

        conn_frame = ttk.LabelFrame(self, text="Connection")
        conn_frame.pack(fill="x", **pad)

        ttk.Label(conn_frame, text="IP").grid(row=0, column=0, sticky="w", **pad)
        ttk.Entry(conn_frame, textvariable=self.ip_var, width=18).grid(
            row=0, column=1, sticky="w", **pad
        )

        ttk.Label(conn_frame, text="Port").grid(row=0, column=2, sticky="w", **pad)
        ttk.Entry(conn_frame, textvariable=self.port_var, width=6).grid(
            row=0, column=3, sticky="w", **pad
        )

        ttk.Label(conn_frame, text="Timeout (s)").grid(row=0, column=4, sticky="w", **pad)
        ttk.Entry(conn_frame, textvariable=self.timeout_var, width=6).grid(
            row=0, column=5, sticky="w", **pad
        )

        ttk.Button(conn_frame, text="Connect", command=self.connect).grid(
            row=0, column=6, sticky="e", **pad
        )

        status_frame = ttk.Frame(self)
        status_frame.pack(fill="x", **pad)
        ttk.Label(status_frame, text="Status:").pack(side="left")
        ttk.Label(status_frame, textvariable=self.status_var).pack(side="left", padx=8)

        info_frame = ttk.LabelFrame(self, text="LED Info")
        info_frame.pack(fill="x", **pad)
        ttk.Label(info_frame, text="Total LEDs:").grid(row=0, column=0, sticky="w", **pad)
        ttk.Label(info_frame, textvariable=self.total_leds_var).grid(
            row=0, column=1, sticky="w", **pad
        )

        control_frame = ttk.LabelFrame(self, text="Control")
        control_frame.pack(fill="x", **pad)

        self.on_btn = ttk.Checkbutton(
            control_frame, text="Power", variable=self.on_var, command=self.toggle_power
        )
        self.on_btn.grid(row=0, column=0, sticky="w", **pad)

        ttk.Label(control_frame, text="Lit LEDs:").grid(row=1, column=0, sticky="w", **pad)
        self.lit_scale = ttk.Scale(
            control_frame, from_=0, to=1, orient="horizontal", command=self._on_lit_change
        )
        self.lit_scale.grid(row=1, column=1, sticky="ew", **pad)
        self.lit_value_label = ttk.Label(control_frame, textvariable=self.lit_count_var)
        self.lit_value_label.grid(row=1, column=2, sticky="w", **pad)

        ttk.Label(control_frame, text="Position (0-100%):").grid(
            row=2, column=0, sticky="w", **pad
        )
        self.pos_scale = ttk.Scale(
            control_frame, from_=0, to=100, orient="horizontal", command=self._on_pos_change
        )
        self.pos_scale.grid(row=2, column=1, sticky="ew", **pad)
        self.pos_value_label = ttk.Label(control_frame, textvariable=self.pos_var)
        self.pos_value_label.grid(row=2, column=2, sticky="w", **pad)

        control_frame.columnconfigure(1, weight=1)

    def base_url(self):
        ip = self.ip_var.get().strip()
        port = self.port_var.get()
        return f"http://{ip}:{port}"

    def connect(self):
        ip = self.ip_var.get().strip()
        if not ip:
            self.status_var.set("Enter IP")
            return
        try:
            root = http_json(f"{self.base_url()}/json", self.timeout_var.get())
            info = root.get("info") if isinstance(root, dict) else None
            if not info:
                info = http_json(f"{self.base_url()}/json/info", self.timeout_var.get())

            leds = info.get("leds", {}) if isinstance(info, dict) else {}
            count = leds.get("count")
            count_t = leds.get("countT")

            total = None
            if isinstance(count_t, int) and count_t > 0:
                total = count_t
            elif isinstance(count, int) and count > 0:
                total = count

            if total is None:
                raise ValueError(f"LED count not found (count={count}, countT={count_t})")

            self.total_leds_var.set(int(total))
            if self.lit_count_var.get() == 0:
                self.lit_count_var.set(max(1, int(total * 0.1)))
            self._configure_scales()
            self.status_var.set(f"Connected (total LEDs: {total})")
            self.sync_state()
        except Exception as e:
            self.status_var.set(f"Connect failed: {e}")

    def _configure_scales(self):
        total = max(1, self.total_leds_var.get())
        self.lit_scale.configure(to=total)
        self.lit_scale.set(min(self.lit_count_var.get(), total))
        self.pos_scale.set(self.pos_var.get())

    def sync_state(self):
        try:
            state = http_json(f"{self.base_url()}/json/state", self.timeout_var.get())
            self.on_var.set(bool(state.get("on", False)))
        except Exception:
            pass

    def toggle_power(self):
        payload = {"on": bool(self.on_var.get())}
        self._send_state(payload)

    def _on_lit_change(self, _val):
        self.lit_count_var.set(int(float(self.lit_scale.get())))
        self._schedule_update()

    def _on_pos_change(self, _val):
        self.pos_var.set(int(float(self.pos_scale.get())))
        self._schedule_update()

    def _schedule_update(self):
        with self._update_lock:
            if self._pending_update is not None:
                self.after_cancel(self._pending_update)
            self._pending_update = self.after(120, self._apply_segment)

    def _apply_segment(self):
        with self._update_lock:
            self._pending_update = None
        total = self.total_leds_var.get()
        if total <= 0:
            return
        lit = max(0, min(self.lit_count_var.get(), total))
        pos = max(0, min(self.pos_var.get(), 100))
        start = 0
        if total > lit:
            start = int(round((total - lit) * (pos / 100.0)))
        stop = start + lit
        payload = {
            "on": True if lit > 0 else False,
            "seg": [
                {
                    "id": 0,
                    "start": start,
                    "stop": stop,
                    "col": [DEFAULT_COLOR],
                }
            ],
        }
        self._send_state(payload)

    def _send_state(self, payload):
        def worker():
            try:
                http_json(f"{self.base_url()}/json/state", self.timeout_var.get(), payload)
                self.status_var.set("OK")
            except urllib.error.URLError as e:
                self.status_var.set(f"Send failed: {e}")
            except Exception as e:
                self.status_var.set(f"Send failed: {e}")

        threading.Thread(target=worker, daemon=True).start()


if __name__ == "__main__":
    app = WledGui()
    app.mainloop()
