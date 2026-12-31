"""Envoi AUTOMATIQUE des e-mails d'alerte aux utilisateurs abonnés au capteur concerné."""
import json
import os
import queue
import smtplib
import threading
from collections import deque
from datetime import datetime
from email.message import EmailMessage
from email.utils import formatdate
from pathlib import Path

import pandas as pd

from config import SENSORS

TYPE_LABEL = {"seuil": "Seuil dépassé", "variation": "Variation brusque", "silence": "Capteur silencieux"}
SMTP_FILE = Path(__file__).parent / "data" / "smtp.json"


def file_smtp():
    """Configuration SMTP persistante dans data/smtp.json (champs vides = inactif)."""
    try:
        cfg = json.loads(SMTP_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    email = str(cfg.get("email") or "").strip()
    password = str(cfg.get("password") or "").strip()
    server = str(cfg.get("smtp") or "").strip()
    if email and password and server:
        return {"email": email, "password": password, "smtp": server,
                "smtp_port": int(cfg.get("smtp_port") or 587)}
    return None


def env_smtp():
    """Configuration SMTP depuis les variables d'environnement (None si incomplète)."""
    mail, pwd, host = os.getenv("EMAIL_ADDRESS"), os.getenv("EMAIL_PASSWORD"), os.getenv("SMTP_SERVER")
    if mail and pwd and host:
        return {"email": mail, "password": pwd, "smtp": host, "smtp_port": int(os.getenv("SMTP_PORT", "587"))}
    return None


def smtp_send(cfg, msg):
    port = int(cfg.get("smtp_port") or 587)
    server = (smtplib.SMTP_SSL(cfg["smtp"], port, timeout=30) if port == 465
              else smtplib.SMTP(cfg["smtp"], port, timeout=30))
    with server:
        if port != 465:
            server.starttls()
        server.login(cfg["email"], cfg["password"])
        server.send_message(msg)


def _ts(x):
    return "—" if pd.isna(x) else f"{x:%d/%m/%Y %H:%M:%S}"


def events_from_journal(journal, notify_recovery=True):
    """Une alerte = 1 événement « ouverture » ; son retour à la normale = 1 événement « fin »."""
    for e in journal.itertuples():
        meta = SENSORS[e.capteur]
        base = {"capteur": e.capteur, "nom": meta["nom"], "unite": meta["unite"], "type": e.type,
                "debut": e.debut, "fin": e.fin, "detail": e.detail}
        yield f"{e.capteur}|{e.type}|{e.debut.isoformat()}|ouverture", {**base, "kind": "ouverture"}
        if pd.notna(e.fin) and notify_recovery:
            yield f"{e.capteur}|{e.type}|{e.debut.isoformat()}|fin", {**base, "kind": "fin"}


def build_message(sender, user, ev):
    msg = EmailMessage()
    label = TYPE_LABEL[ev["type"]]
    prefix = "[ALERTE]" if ev["kind"] == "ouverture" else "[Retour à la normale]"
    msg["From"], msg["To"] = sender, user["email"]
    msg["Subject"], msg["Date"] = f"{prefix} {ev['capteur']} · {label}", formatdate(localtime=True)
    if ev["kind"] == "ouverture":
        lines = [f"Bonjour {user['nom']},", "",
                 f"Une alerte vient de s'ouvrir sur le capteur {ev['capteur']} ({ev['nom']}).", "",
                 f"Type : {label}", f"Début : {_ts(ev['debut'])}", f"Détail : {ev['detail']}"]
    else:
        lines = [f"Bonjour {user['nom']},", "",
                 f"Le capteur {ev['capteur']} ({ev['nom']}) est revenu à la normale.", "",
                 f"Type d'alerte : {label}", f"Début : {_ts(ev['debut'])}", f"Retour à la normale : {_ts(ev['fin'])}",
                 f"Détail : {ev['detail']}"]
    lines += ["", "Horodatages = date des mesures du capteur.", "— Surveillance IoT"]
    msg.set_content("\n".join(lines))
    return msg


class Notifier:
    def __init__(self, users, sender=smtp_send, async_send=True):
        self.users, self.sender, self.async_send = users, sender, async_send
        self.notified = set()
        self.log = deque(maxlen=200)
        self.version = 0
        self._cfg = None
        self._lock = threading.Lock()
        self._q = queue.Queue()
        self._worker = None

    # -- configuration SMTP : interface (mémoire) > data/smtp.json > variables d'environnement
    def smtp(self):
        return self._cfg or file_smtp() or env_smtp()

    def set_smtp(self, email, password, server, port):
        old = self.smtp() or {}
        self._cfg = {"email": email.strip(), "password": password or old.get("password", ""),
                     "smtp": server.strip(), "smtp_port": int(port or 587)}

    def configured(self):
        cfg = self.smtp()
        return bool(cfg and cfg["email"] and cfg["password"] and cfg["smtp"])

    # -- journal des envois
    def _log(self, dest, capteur, evenement, statut):
        with self._lock:
            self.log.appendleft({"heure": datetime.now().strftime("%H:%M:%S"), "destinataire": dest,
                                 "capteur": capteur, "evenement": evenement, "statut": statut})
            self.version += 1

    def log_rows(self):
        with self._lock:
            return list(self.log)

    def reset(self):
        with self._lock:
            self.notified.clear()

    # -- détection des nouveaux événements -> envoi
    def handle(self, res, notify_recovery=True):
        new = []
        for key, ev in events_from_journal(res.journal, notify_recovery):
            with self._lock:
                if key in self.notified:
                    continue
                self.notified.add(key)
            new.append(ev)
        for ev in new:
            recipients = self.users.recipients_for(ev["capteur"])
            name = "Alerte" if ev["kind"] == "ouverture" else "Retour à la normale"
            if not recipients:
                self._log("—", ev["capteur"], f"{name} ({ev['type']})", "Aucun utilisateur abonné à ce capteur")
            for u in recipients:
                if self.async_send:
                    self._ensure_worker()
                    self._q.put((u, ev))
                else:
                    self._deliver(u, ev)

    def _ensure_worker(self):
        if self._worker is None:
            self._worker = threading.Thread(target=self._run, daemon=True)
            self._worker.start()

    def _run(self):
        while True:
            u, ev = self._q.get()
            self._deliver(u, ev)

    def _deliver(self, user, ev):
        name = ("Alerte" if ev["kind"] == "ouverture" else "Retour à la normale") + f" ({ev['type']})"
        cfg = self.smtp()
        if not cfg or not cfg.get("password"):
            self._log(user["email"], ev["capteur"], name, "Non envoyé : SMTP non configuré")
            return
        try:
            self.sender(cfg, build_message(cfg["email"], user, ev))
            self._log(user["email"], ev["capteur"], name, "Envoyé")
        except Exception as e:  # noqa: BLE001 - on trace l'échec, le flux continue
            self._log(user["email"], ev["capteur"], name, f"Échec : {e}")
