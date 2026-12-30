"""
Envoi AUTOMATIQUE du rapport (à planifier : Planificateur de tâches Windows ou cron).

  python rapport_auto.py --dry-run                      # aperçu : écrit rapport_apercu.txt / .html
  python rapport_auto.py --to chef@entreprise.ma        # envoi réel
  python rapport_auto.py --to chef@entreprise.ma --only-if-alerts   # n'envoie que s'il y a une alerte

Identifiants via variables d'environnement : EMAIL_ADDRESS, EMAIL_PASSWORD, SMTP_SERVER, SMTP_PORT.
"""
import argparse
import os
from pathlib import Path

import pipeline as pl
from report import build_report, send_report

HERE = Path(__file__).parent


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", default=str(HERE / "data" / "mesures.csv"))
    ap.add_argument("--to", default="")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--only-if-alerts", action="store_true")
    a = ap.parse_args()

    res = pl.run(pl.load_raw(a.csv))
    rep = build_report(res)
    active = int((res.journal["statut"] == "en cours").sum())
    print(rep["text"])
    if a.only_if_alerts and active == 0:
        print("\nAucune alerte en cours : aucun e-mail envoyé.")
        return
    if a.dry_run or not a.to:
        (HERE / "rapport_apercu.txt").write_text(rep["text"], encoding="utf-8")
        (HERE / "rapport_apercu.html").write_text(rep["html"], encoding="utf-8")
        (HERE / rep["csv_name"]).write_text(rep["csv_text"], encoding="utf-8")
        print("\nAperçu écrit : rapport_apercu.txt, rapport_apercu.html, journal_alertes.csv")
        return
    cfg = {"email": os.environ["EMAIL_ADDRESS"], "password": os.environ["EMAIL_PASSWORD"],
           "smtp": os.environ["SMTP_SERVER"], "smtp_port": os.getenv("SMTP_PORT", "587")}
    send_report(cfg, a.to, rep)
    print(f"\nRapport envoyé à {a.to}")


if __name__ == "__main__":
    main()
