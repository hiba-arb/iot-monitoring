"""Paramètres de détection partagés par tous les utilisateurs (modifiables par l'administrateur)."""
import copy
import json
import os
import threading
from pathlib import Path

from config import DEFAULT_WINDOW, PARAM_FIELDS, default_params

SETTINGS_PATH = Path(__file__).parent / "data" / "settings.json"
ORDRES = ("réordonner", "rejeter")


def defaults():
    return {"params": default_params(), "window": DEFAULT_WINDOW, "ordre": "réordonner",
            "abs_sig": False, "notify_recovery": True}


def params_from_rows(rows, base=None):
    """Lignes du tableau d'administration -> paramètres. Cellule vide = contrôle désactivé."""
    params = copy.deepcopy(base or default_params())
    for r in rows or []:
        sid = r.get("capteur")
        if sid not in params:
            continue
        for f in PARAM_FIELDS:
            v = r.get(f)
            try:
                params[sid][f] = None if v in (None, "") else float(v)
            except (TypeError, ValueError):
                pass  # saisie invalide : on garde la valeur précédente
    return params


class SettingsStore:
    def __init__(self, path=SETTINGS_PATH):
        self.path = Path(path)
        self._lock = threading.RLock()
        self.version = 0
        self._data = defaults()
        if self.path.exists():
            saved = json.loads(self.path.read_text(encoding="utf-8"))
            self._data.update({k: v for k, v in saved.items() if k in self._data and k != "params"})
            self._data["params"] = params_from_rows(
                [{"capteur": s, **p} for s, p in saved.get("params", {}).items()])

    def get(self):
        with self._lock:
            return copy.deepcopy(self._data)

    def update(self, params=None, window=None, ordre=None, abs_sig=None, notify_recovery=None):
        with self._lock:
            if params is not None:
                self._data["params"] = params
            if window is not None:
                self._data["window"] = max(1, min(int(window), 100))
            if ordre in ORDRES:
                self._data["ordre"] = ordre
            if abs_sig is not None:
                self._data["abs_sig"] = bool(abs_sig)
            if notify_recovery is not None:
                self._data["notify_recovery"] = bool(notify_recovery)
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self._data, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(tmp, self.path)
            self.version += 1
