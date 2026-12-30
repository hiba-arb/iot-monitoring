"""Rapport automatisé par e-mail : résumé, état des capteurs, alertes + journal CSV en pièce jointe."""
import html as _html
import smtplib
from email.message import EmailMessage
from email.utils import formatdate

import pandas as pd

from alerts import journal_csv
from pipeline import sensor_states
from quality import LABELS


def _ts(x):
    return "—" if pd.isna(x) else f"{x:%d/%m/%Y %H:%M:%S}"


def build_report(res):
    """-> dict(subject, text, html, csv_text, csv_name)."""
    v, j = res.validated, res.journal
    kept = int(v["kept"].sum())
    active = j[j["statut"] == "en cours"]
    counts = v.loc[v["status"] != "valide", "status"].value_counts()
    states = sensor_states(res)

    subject = (f"[IoT] {len(active)} alerte(s) en cours" if len(active)
               else "[IoT] Rapport de surveillance : aucune alerte en cours")
    lines = ["RAPPORT DE SURVEILLANCE IoT", "=" * 27,
             f"Horloge de surveillance : {_ts(res.now)}",
             f"Mesures reçues : {res.n} | retenues : {kept} | rejetées : {res.n - kept}"]
    if len(counts):
        lines.append("Anomalies de données : " + ", ".join(f"{LABELS[k]} = {c}" for k, c in counts.items()))
    lines += ["", f"ALERTES : {len(j)} enregistrée(s), {len(active)} en cours"]
    for e in active.itertuples():
        lines.append(f"  - [{e.capteur}] {e.type} depuis {_ts(e.debut)} : {e.detail}")
    lines += ["", "ÉTAT DES CAPTEURS"]
    for s in states.itertuples():
        etat = ", ".join(s.alertes) if s.alertes else "OK"
        val = "—" if pd.isna(s.derniere_valeur) else f"{s.derniere_valeur:g} {s.unite}"
        lines.append(f"  - {s.capteur:8} {val:>12} | dernier signal {_ts(s.dernier_signal)} | {etat}")
    lines += ["", "Le journal complet des alertes est joint (journal_alertes.csv)."]
    text = "\n".join(lines)

    rows = "".join(
        f"<tr><td>{_html.escape(s.capteur)}</td><td>{_html.escape(s.nom)}</td>"
        f"<td>{'—' if pd.isna(s.derniere_valeur) else f'{s.derniere_valeur:g} {_html.escape(s.unite)}'}</td>"
        f"<td>{_ts(s.dernier_signal)}</td><td>{_html.escape(', '.join(s.alertes) if s.alertes else 'OK')}</td></tr>"
        for s in states.itertuples())
    alert_rows = "".join(f"<li><b>{_html.escape(e.capteur)}</b> · {e.type} · depuis {_ts(e.debut)} : "
                         f"{_html.escape(e.detail)}</li>" for e in active.itertuples()) or "<li>Aucune</li>"
    body = (f"<h2>Rapport de surveillance IoT</h2><p>Horloge : {_ts(res.now)}<br>"
            f"Mesures reçues : {res.n} · retenues : {kept} · rejetées : {res.n - kept}</p>"
            f"<h3>Alertes en cours ({len(active)})</h3><ul>{alert_rows}</ul>"
            "<h3>État des capteurs</h3><table border='1' cellpadding='4' cellspacing='0'>"
            "<tr><th>Capteur</th><th>Nom</th><th>Dernière valeur</th><th>Dernier signal</th><th>État</th></tr>"
            f"{rows}</table><p>Journal complet en pièce jointe.</p>")
    return {"subject": subject, "text": text, "html": body,
            "csv_text": journal_csv(j) if len(j) else "\ufeff", "csv_name": "journal_alertes.csv"}


def make_message(sender, to, report):
    msg = EmailMessage()
    msg["From"], msg["To"] = sender, to
    msg["Subject"], msg["Date"] = report["subject"], formatdate(localtime=True)
    msg.set_content(report["text"])
    msg.add_alternative(report["html"], subtype="html")
    msg.add_attachment(report["csv_text"].encode("utf-8"), maintype="text", subtype="csv",
                       filename=report["csv_name"])
    return msg


def send_report(cfg, to, report):
    """cfg = {email, password, smtp, smtp_port}. `to` : un ou plusieurs destinataires (virgules)."""
    recipients = ", ".join(a.strip() for a in to.replace(";", ",").split(",") if a.strip())
    if not recipients:
        raise ValueError("Indiquez au moins un destinataire.")
    msg = make_message(cfg["email"], recipients, report)
    port = int(cfg.get("smtp_port") or 587)
    server = (smtplib.SMTP_SSL(cfg["smtp"], port, timeout=30) if port == 465
              else smtplib.SMTP(cfg["smtp"], port, timeout=30))
    with server:
        if port != 465:
            server.starttls()
        server.login(cfg["email"], cfg["password"])
        server.send_message(msg)
