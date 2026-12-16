"""GPU thermal guard.

Reads the GPU temperature with nvidia-smi every few seconds and moves between
three modes:

* normal   - below cooldown_at_c
* cooldown - cooldown_at_c .. pause_at_c: short pauses between model calls,
             thinking switched off, smaller context
* paused   - at or above pause_at_c: no new model calls until the GPU is
             back below resume_below_c (the current step finishes first)

If the temperature cannot be read the guard assumes the GPU is warm.
"""
from __future__ import annotations

import logging
import shutil
import subprocess
import threading
import time
from typing import Callable

from ..config import settings

log = logging.getLogger("toolsbot.thermal")

NORMAL, COOLDOWN, PAUSED = "normal", "cooldown", "paused"


def read_gpu() -> dict | None:
    exe = shutil.which("nvidia-smi")
    if not exe:
        return None
    try:
        out = subprocess.run(
            [exe, "--query-gpu=temperature.gpu,utilization.gpu,memory.used,memory.total,power.draw",
             "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=5,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ).stdout.strip().splitlines()[0]
        parts = [p.strip() for p in out.split(",")]

        def num(x: str) -> float | None:
            try:
                return float(x)
            except ValueError:
                return None

        return {"temp_c": num(parts[0]), "util_pct": num(parts[1]),
                "mem_used_mb": num(parts[2]), "mem_total_mb": num(parts[3]),
                "power_w": num(parts[4]) if len(parts) > 4 else None}
    except Exception:  # noqa: BLE001
        return None


class ThermalGuard:
    def __init__(self) -> None:
        self.cfg = settings()["thermal"]
        self.mode = NORMAL
        self.last: dict | None = None
        self.peak_c: float = 0.0
        self._cond = threading.Condition()
        self._listeners: list[Callable[[str, str, dict | None], None]] = []
        self._thread: threading.Thread | None = None

    # -- state machine ------------------------------------------------------
    def classify(self, temp: float | None, current: str) -> str:
        c = self.cfg
        if temp is None:
            return COOLDOWN if c["if_unreadable"] == "cooldown" else NORMAL
        if temp >= c["pause_at_c"]:
            return PAUSED
        if current == PAUSED and temp >= c["resume_below_c"]:
            return PAUSED                      # hysteresis: stay paused until cool
        if temp >= c["cooldown_at_c"]:
            return COOLDOWN
        return NORMAL

    def sample(self) -> str:
        self.last = read_gpu()
        temp = self.last["temp_c"] if self.last else None
        if temp is not None:
            self.peak_c = max(self.peak_c, temp)
        new = self.classify(temp, self.mode)
        if new != self.mode:
            old, self.mode = self.mode, new
            log.warning("thermal mode %s -> %s (temp=%s)", old, new, temp)
            for fn in self._listeners:
                try:
                    fn(old, new, self.last)
                except Exception:  # noqa: BLE001
                    log.exception("thermal listener failed")
            with self._cond:
                self._cond.notify_all()
        return self.mode

    def on_change(self, fn: Callable[[str, str, dict | None], None]) -> None:
        self._listeners.append(fn)

    def start(self) -> None:
        if not self.cfg.get("enabled", True) or self._thread:
            return
        self.sample()

        def loop() -> None:
            while True:
                time.sleep(self.cfg["check_every_seconds"])
                self.sample()

        self._thread = threading.Thread(target=loop, name="thermal-guard", daemon=True)
        self._thread.start()

    # -- used by the LLM layer ---------------------------------------------
    def before_model_call(self, progress: Callable[[str], None] | None = None) -> str:
        """Block while paused; add a short rest in cooldown. Returns the mode."""
        if not self.cfg.get("enabled", True):
            return NORMAL
        if not self._thread:
            self.sample()
        if self.mode == PAUSED:
            if progress:
                t = self.last["temp_c"] if self.last else "?"
                progress(f":thermometer: GPU at {t}°C. Pausing until it cools below "
                         f"{self.cfg['resume_below_c']}°C.")
            with self._cond:
                while self.mode == PAUSED:
                    self._cond.wait(timeout=self.cfg["check_every_seconds"])
                    if not self._thread:
                        self.sample()
            if progress:
                progress(":white_check_mark: GPU cooled down, resuming.")
        if self.mode == COOLDOWN:
            time.sleep(self.cfg["cooldown_delay_seconds"])
        return self.mode

    def status(self) -> dict:
        if self.last is None or not self._thread:
            self.sample()
        return {"mode": self.mode, "gpu": self.last, "peak_c": self.peak_c,
                "limits": {k: self.cfg[k] for k in ("cooldown_at_c", "pause_at_c", "resume_below_c")}}


_guard: ThermalGuard | None = None


def guard() -> ThermalGuard:
    global _guard
    if _guard is None:
        _guard = ThermalGuard()
    return _guard
