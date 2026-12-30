"""Génère data/mesures.csv : 300 lignes brutes de 5 capteurs, avec défauts et anomalies injectés.

Contenu (déterministe) :
  - 286 mesures plausibles + 14 lignes défectueuses = 300 lignes reçues
  - défauts : 6 doublons exacts, 1 doublon en conflit, 3 identifiants inconnus, 2 unités
    incohérentes, 1 horodatage invalide, 1 valeur non numérique, 3 mesures hors ordre
  - 6 données absentes (champ vide) et 8 vraies valeurs zéro (capteur de vibration à l'arrêt)
  - anomalies : dépassement de seuil (TEMP-01), variation brusque (PRES-01),
    silence temporaire (HUM-01) et silence jusqu'à la fin (CO2-01)
"""
import csv
import random
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path

from config import SENSORS

OUT = Path(__file__).parent / "data" / "mesures.csv"
T0 = datetime(2026, 3, 2, 8, 0, 0)
STEP_S, N_SLOTS = 60, 60  # une mesure par minute et par capteur


def _fmt(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%S")


def build_lines():
    rng = random.Random(7)
    absent = {("TEMP-01", 5), ("VIB-01", 12), ("VIB-01", 13), ("HUM-01", 40),
              ("CO2-01", 8), ("PRES-01", 50)}
    removed = {("HUM-01", k) for k in range(20, 25)} | {("CO2-01", k) for k in range(51, 60)}
    temp_ramp = {34: 25.5, 35: 28.5, 36: 31.2, 37: 32.0, 38: 31.0, 39: 29.0, 40: 26.0, 41: 23.5}

    lines = []
    for k in range(N_SLOTS):
        ts = T0 + timedelta(seconds=STEP_S * k)
        for sid in SENSORS:
            if (sid, k) in removed:
                continue
            if sid == "TEMP-01":
                v = temp_ramp.get(k, 22.0 + rng.uniform(-0.4, 0.4))
            elif sid == "HUM-01":
                v = 45.0 + rng.uniform(-1.5, 1.5)
            elif sid == "PRES-01":
                v = 1028.5 if k == 30 else 1013.0 + rng.uniform(-0.5, 0.5)
            elif sid == "VIB-01":
                v = 0.0 if 40 <= k <= 47 else 2.5 + rng.uniform(-0.3, 0.3)
            else:
                v = 600.0 + 2 * k + rng.uniform(-20, 20)
            lines.append({"sensor_id": sid, "timestamp": _fmt(ts),
                          "value": "" if (sid, k) in absent else f"{v:.2f}",
                          "unit": SENSORS[sid]["unite"]})

    for i in (30, 95, 160):  # 3 mesures qui arrivent en retard (hors ordre temporel)
        lines.insert(i + 8, lines.pop(i))

    ins = defaultdict(list)  # index -> lignes à insérer juste après
    for p, delta in zip((20, 55, 90, 130, 170, 215), (0, 0, 0, 0, 3, 3)):  # doublons exacts
        ins[p + delta].append(dict(lines[p]))
    j = 100
    while not lines[j]["value"]:
        j += 1
    conflict = dict(lines[j]); conflict["value"] = f"{float(conflict['value']) + 1.0:.2f}"
    ins[j + 1].append(conflict)  # même capteur, même instant, valeur différente
    ins[40].append({"sensor_id": "TEMP-99", "timestamp": lines[40]["timestamp"], "value": "21.50", "unit": "°C"})
    ins[120].append({"sensor_id": "", "timestamp": lines[120]["timestamp"], "value": "50.00", "unit": "%"})
    ins[200].append({"sensor_id": "HUM-7", "timestamp": lines[200]["timestamp"], "value": "44.00", "unit": "%"})
    ins[60].append({"sensor_id": "TEMP-01", "timestamp": lines[60]["timestamp"], "value": "72.10", "unit": "°F"})
    ins[150].append({"sensor_id": "PRES-01", "timestamp": lines[150]["timestamp"], "value": "101.30", "unit": "kPa"})
    ins[80].append({"sensor_id": "VIB-01", "timestamp": "2026-13-45T99:00:00", "value": "2.40", "unit": "mm/s"})
    ins[180].append({"sensor_id": "CO2-01", "timestamp": lines[180]["timestamp"], "value": "abc", "unit": "ppm"})

    out = []
    for i, line in enumerate(lines):
        out.append(line)
        out.extend(ins.get(i, []))
    assert len(out) == 300, len(out)
    return out


def main(out=OUT):
    lines = build_lines()
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["seq", "sensor_id", "timestamp", "value", "unit"])
        for n, line in enumerate(lines, 1):
            w.writerow([n, line["sensor_id"], line["timestamp"], line["value"], line["unit"]])
    print(f"{len(lines)} mesures écrites dans {out}")


if __name__ == "__main__":
    main()
