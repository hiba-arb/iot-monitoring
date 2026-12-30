"""Exigence 1 : contrôle des identifiants, unités, ordre temporel et doublons."""
import math

import pandas as pd

from config import SENSORS

ABSENT_TOKENS = {"", "null", "none", "nan"}   # champ vide = donnée ABSENTE (≠ 0)
LABELS = {
    "valide": "Valide",
    "hors_ordre": "Hors ordre temporel",
    "dupliquée": "Doublon exact",
    "conflit": "Doublon en conflit (même instant, valeur différente)",
    "id_inconnu": "Identifiant inconnu",
    "unité_invalide": "Unité incohérente",
    "horodatage_invalide": "Horodatage invalide",
    "valeur_invalide": "Valeur non numérique",
}
COLUMNS = ["seq", "sensor_id", "timestamp", "value", "absent", "unit", "status", "kept",
           "raw_sensor_id", "raw_timestamp", "raw_value", "raw_unit"]


def parse_value(raw):
    """-> (valeur, absente, valide). Une donnée absente est valide mais n'a pas de valeur (NaN)."""
    if raw is None or (isinstance(raw, float) and math.isnan(raw)):
        return float("nan"), True, True
    s = str(raw).strip()
    if s.lower() in ABSENT_TOKENS:
        return float("nan"), True, True
    try:
        v = float(s.replace(",", "."))
    except ValueError:
        return float("nan"), False, False
    if not math.isfinite(v):
        return float("nan"), False, False
    return v, False, True


def parse_ts(raw):
    ts = pd.to_datetime(str(raw).strip(), errors="coerce", format="ISO8601")
    if pd.isna(ts):
        return pd.NaT
    if ts.tzinfo is not None:
        ts = ts.tz_convert("UTC").tz_localize(None)
    return ts


def validate(raw, ordre="réordonner"):
    """Contrôle chaque ligne reçue, dans l'ordre de réception.

    ordre : "réordonner" (mesure hors ordre conservée puis triée) ou "rejeter".
    Retourne une ligne par mesure avec `status` et `kept` (True = utilisée pour l'analyse).
    """
    rows, seen, last_ts = [], {}, {}
    for r in raw.itertuples(index=False):
        sid, unit = str(r.sensor_id).strip(), str(r.unit).strip()
        ts, value, absent, status = parse_ts(r.timestamp), float("nan"), False, "valide"
        if sid not in SENSORS:
            status = "id_inconnu"
        elif unit != SENSORS[sid]["unite"]:
            status = "unité_invalide"
        elif pd.isna(ts):
            status = "horodatage_invalide"
        else:
            value, absent, ok = parse_value(r.value)
            if not ok:
                status = "valeur_invalide"
            elif (sid, ts) in seen:
                same = (math.isnan(value) and math.isnan(seen[(sid, ts)])) or value == seen[(sid, ts)]
                status = "dupliquée" if same else "conflit"
            else:
                seen[(sid, ts)] = value
                if sid in last_ts and ts < last_ts[sid]:
                    status = "hors_ordre"
        kept = status == "valide" or (status == "hors_ordre" and ordre != "rejeter")
        if kept and status == "valide":
            last_ts[sid] = max(last_ts.get(sid, ts), ts)
        rows.append({"seq": int(r.seq), "sensor_id": sid, "timestamp": ts, "value": value,
                     "absent": absent, "unit": unit, "status": status, "kept": kept,
                     "raw_sensor_id": str(r.sensor_id), "raw_timestamp": str(r.timestamp),
                     "raw_value": str(r.value), "raw_unit": str(r.unit)})
    df = pd.DataFrame(rows, columns=COLUMNS)
    df["timestamp"] = pd.to_datetime(df["timestamp"])
    df["value"] = df["value"].astype(float)
    df["absent"] = df["absent"].astype(bool)
    df["kept"] = df["kept"].astype(bool)
    return df


def quality_summary(validated, ordre="réordonner"):
    c = validated["status"].value_counts()

    def n(*keys):
        return int(sum(c.get(k, 0) for k in keys))

    rows = [
        ("Identifiants des capteurs", n("id_inconnu"), "Mesure rejetée"),
        ("Unités", n("unité_invalide"), "Mesure rejetée"),
        ("Horodatages et valeurs", n("horodatage_invalide", "valeur_invalide"), "Mesure rejetée"),
        ("Ordre temporel", n("hors_ordre"),
         "Rejetée" if ordre == "rejeter" else "Conservée et réordonnée"),
        ("Mesures dupliquées", n("dupliquée", "conflit"),
         "Doublon ignoré (en cas de conflit : 1re valeur conservée)"),
    ]
    out = pd.DataFrame(rows, columns=["controle", "anomalies", "traitement"])
    out["etat"] = out["anomalies"].map(lambda k: "Conforme" if k == 0 else f"{k} anomalie(s)")
    return out
