"""Flux de mesures en direct, côté serveur : une seule horloge partagée par tous les utilisateurs.

Les mesures « arrivent » par paquets à intervalle régulier ; à chaque arrivée on recalcule
l'analyse et on déclenche les e-mails pour les nouveaux épisodes d'alerte (une seule fois).
"""
import threading
import time
from dataclasses import dataclass

import pipeline as pl


@dataclass(frozen=True)
class Snapshot:
    res: pl.Result
    settings: dict
    pos: int
    running: bool
    speed: int
    version: int


class LiveStream:
    def __init__(self, raw, settings, notifier=None, speed=3, tick_s=1.0, running=True):
        self.raw, self.N = raw, len(raw)
        self.settings, self.notifier = settings, notifier
        self.pos, self.running, self.speed, self.tick_s = 0, running, speed, tick_s
        self._lock = threading.RLock()
        self._rev, self._key, self._res, self._cfg = 0, None, None, None
        self._thread = None

    def _refresh(self):
        key = (self.pos, self.settings.version)
        if key != self._key:
            cfg = self.settings.get()
            self._res = pl.run(self.raw, self.pos, cfg["params"], cfg["window"], cfg["ordre"], cfg["abs_sig"])
            self._cfg, self._key = cfg, key
            self._rev += 1
            if self.notifier is not None:
                self.notifier.handle(self._res, cfg["notify_recovery"])

    def snapshot(self):
        with self._lock:
            self._refresh()
            return Snapshot(self._res, self._cfg, self.pos, self.running, self.speed, self._rev)

    def step(self):
        with self._lock:
            if not self.running:
                return
            self.pos = min(self.pos + self.speed, self.N)
            if self.pos >= self.N:
                self.running = False
            self._rev += 1
            self._refresh()

    def toggle(self):
        with self._lock:
            if self.pos < self.N:
                self.running = not self.running
                self._rev += 1

    def reset(self):
        with self._lock:
            self.pos, self.running = 0, True
            if self.notifier is not None:
                self.notifier.reset()
            self._key = None
            self._rev += 1
            self._refresh()

    def set_speed(self, speed):
        with self._lock:
            self.speed = max(1, int(speed))
            self._rev += 1

    def start(self):
        """Lance l'arrivée automatique des mesures (une seule fois)."""
        if self._thread is None:
            def loop():
                while True:
                    time.sleep(self.tick_s)
                    self.step()
            self._thread = threading.Thread(target=loop, daemon=True)
            self._thread.start()
