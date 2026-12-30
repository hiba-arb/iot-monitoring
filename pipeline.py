"""Chaîne complète : mesures brutes -> contrôle -> fenêtres -> alertes (rejouable mesure par mesure)."""
from dataclasses import dataclass

import pandas as pd

from alerts import detect_alerts
from analysis import window_stats
from config import DEFAULT_WINDOW, SENSORS, default_params
from quality import validate


@dataclass(frozen=True)
class Result:
    n: int                      # nombre de mesures reçues (position du rejeu)
    validated: pd.DataFrame
    clean: pd.DataFrame         # mesures retenues, triées par temps
    windows: pd.DataFrame
    journal: pd.DataFrame
    now: pd.Timestamp           # horloge de surveillance = dernière mesure retenue


def load_raw(path):
    raw = pd.read_csv(path, dtype=str, keep_default_na=False)  # tout en texte : rien n'est « deviné »
    raw["seq"] = raw["seq"].astype(int)
    return raw.sort_values("seq").reset_index(drop=True)


def run(raw, n=None, params=None, window=DEFAULT_WINDOW, ordre="réordonner",
        absente_compte_signal=False):
    """Analyse les `n` premières mesures reçues (rejeu). Fonction pure."""
    n = len(raw) if n is None else int(n)
    validated = validate(raw.iloc[:n], ordre)
    clean = (validated[validated["kept"]].sort_values(["timestamp", "seq"]).reset_index(drop=True))
    now = clean["timestamp"].max() if len(clean) else pd.NaT
    journal = detect_alerts(clean, params or default_params(), absente_compte_signal=absente_compte_signal)
    return Result(n, validated, clean, window_stats(clean, window), journal, now)


def sensor_states(res):
    """État courant de chaque capteur : dernière valeur, dernier signal, alertes en cours."""
    rows = []
    for sid, meta in SENSORS.items():
        g = res.clean[(res.clean["sensor_id"] == sid) & (~res.clean["absent"])]
        open_ = res.journal[(res.journal["capteur"] == sid) & (res.journal["statut"] == "en cours")]
        rows.append({
            "capteur": sid, "nom": meta["nom"], "unite": meta["unite"],
            "derniere_valeur": float(g["value"].iloc[-1]) if len(g) else float("nan"),
            "dernier_signal": g["timestamp"].iloc[-1] if len(g) else pd.NaT,
            "alertes": sorted(open_["type"].unique()),
        })
    return pd.DataFrame(rows)
