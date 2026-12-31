"""Mise en forme des données pour les tableaux de l'interface (pandas uniquement, testable sans Dash)."""
import pandas as pd

from config import SENSORS
from quality import LABELS, quality_summary

JOURNAL_COLS = ["ID", "Capteur", "Type", "Début (alerte)", "Fin (retour normal)", "Statut", "Durée", "Valeur", "Détail"]
WINDOW_COLS = ["Fenêtre", "Début", "Fin", "Mesures", "Valides", "Absentes", "Zéros", "Min", "Max", "Moyenne", "Complète"]
CONTROL_COLS = ["Contrôle", "Anomalies", "Traitement", "État"]
ANOMALY_COLS = ["N° reçu", "Horodatage (brut)", "Valeur (brute)", "Unité (brute)", "Anomalie", "Décision"]
ANOMALY_COLS_UNKNOWN = ["N° reçu", "Capteur (brut)", "Horodatage (brut)", "Valeur (brute)", "Unité (brute)", "Anomalie", "Décision"]
ANOMALY_KEYS = list(SENSORS) + ["inconnu"]
PARAM_RO_COLS = ["Capteur", "Nom", "Unité", "Seuil min", "Seuil max", "Variation max", "Silence (s)"]
USER_COLS = ["Utilisateur", "E-mail", "Rôle", "Statut", "Alertes e-mail pour"]
NOTIF_COLS = ["Heure", "Destinataire", "Capteur", "Événement", "Statut"]


def fmt_ts(x):
    return "—" if pd.isna(x) else f"{x:%d/%m %H:%M:%S}"


def fmt_num(x, unit=""):
    return "—" if pd.isna(x) else f"{x:g}" + (f" {unit}" if unit else "")


def fmt_dur(s):
    if pd.isna(s):
        return "—"
    s = int(s)
    return f"{s // 60} min {s % 60:02d} s"


def journal_rows(j):
    if j.empty:
        return []
    return pd.DataFrame({
        "ID": j["id"], "Capteur": j["capteur"], "Type": j["type"], "Début (alerte)": j["debut"].map(fmt_ts),
        "Fin (retour normal)": j["fin"].map(fmt_ts), "Statut": j["statut"], "Durée": j["duree_s"].map(fmt_dur),
        "Valeur": j["valeur_debut"].map(fmt_num), "Détail": j["detail"]}).to_dict("records")


def window_rows(w):
    if w.empty:
        return []
    return pd.DataFrame({
        "Fenêtre": w["fenetre"], "Début": w["debut"].map(fmt_ts), "Fin": w["fin"].map(fmt_ts),
        "Mesures": w["n_mesures"], "Valides": w["n_valides"], "Absentes": w["n_absentes"], "Zéros": w["n_zeros"],
        "Min": w["minimum"].map(fmt_num), "Max": w["maximum"].map(fmt_num),
        "Moyenne": w["moyenne"].map(lambda x: "—" if pd.isna(x) else f"{x:.3f}"),
        "Complète": w["complete"].map({True: "oui", False: "non"})}).to_dict("records")


def control_rows(validated, ordre="réordonner"):
    s = quality_summary(validated, ordre)
    return pd.DataFrame({"Contrôle": s["controle"], "Anomalies": s["anomalies"],
                         "Traitement": s["traitement"], "État": s["etat"]}).to_dict("records")


def anomaly_groups(validated):
    """Lignes en anomalie, séparées par capteur (+ un groupe « inconnu » pour les identifiants invalides)."""
    a = validated[validated["status"] != "valide"]
    out = {}
    for key in ANOMALY_KEYS:
        g = a[a["sensor_id"] == key] if key != "inconnu" else a[~a["sensor_id"].isin(SENSORS)]
        if g.empty:
            out[key] = []
            continue
        d = {"N° reçu": g["seq"], "Horodatage (brut)": g["raw_timestamp"], "Valeur (brute)": g["raw_value"],
             "Unité (brute)": g["raw_unit"], "Anomalie": g["status"].map(LABELS),
             "Décision": g["kept"].map({True: "Conservée", False: "Rejetée"})}
        if key == "inconnu":
            d = {"N° reçu": g["seq"], "Capteur (brut)": g["raw_sensor_id"].map(lambda x: x if x.strip() else "(vide)"),
                 **{k: v for k, v in d.items() if k != "N° reçu"}}
        out[key] = pd.DataFrame(d).to_dict("records")
    return out


def params_ro_rows(params):
    return [{"Capteur": sid, "Nom": m["nom"], "Unité": m["unite"],
             "Seuil min": fmt_num(params[sid]["seuil_min"]), "Seuil max": fmt_num(params[sid]["seuil_max"]),
             "Variation max": fmt_num(params[sid]["variation_max"]), "Silence (s)": fmt_num(params[sid]["silence_s"])}
            for sid, m in SENSORS.items()]


def params_edit_rows(params):
    return [{"capteur": sid, "nom": m["nom"], "unite": m["unite"], **params[sid]} for sid, m in SENSORS.items()]


def users_rows(users):
    return [{"Utilisateur": u["username"], "E-mail": u["email"], "Rôle": u["role"], "Statut": u["statut"],
             "Alertes e-mail pour": ", ".join(u["alert_sensors"]) or "—"} for u in users]


def notif_rows(log):
    return [{"Heure": r["heure"], "Destinataire": r["destinataire"], "Capteur": r["capteur"],
             "Événement": r["evenement"], "Statut": r["statut"]} for r in log]
