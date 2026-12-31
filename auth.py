"""Comptes, rôles, sessions. Mots de passe hachés (PBKDF2-SHA256 + sel), jamais stockés en clair."""
import hashlib
import hmac
import json
import os
import re
import secrets
import threading
import time
from pathlib import Path

from config import SENSORS

USERS_PATH = Path(__file__).parent / "data" / "users.json"
ITERATIONS = 200_000
SESSION_TTL_S = 8 * 3600
MAX_FAILS, FAIL_WINDOW_S, LOCK_S = 5, 300, 60
USERNAME_RE = re.compile(r"^[a-z0-9_.-]{3,20}$")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
STATUTS = ("accepté", "en attente", "refusé")

# (identifiant, nom, e-mail, rôle, mot de passe, capteurs dont il reçoit les alertes)
SEED_USERS = [
    ("admin", "Administrateur", "admin@example.com", "admin", "admin123", list(SENSORS)),
    ("ahmed", "Ahmed", "ahmed@example.com", "utilisateur", "ahmed123", ["TEMP-01", "HUM-01"]),
    ("salma", "Salma", "salma@example.com", "utilisateur", "salma123", ["PRES-01", "VIB-01", "CO2-01"]),
]


def _hash(password, salt_hex):
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), ITERATIONS).hex()


def _new_record(nom, email, role, password, statut, sensors):
    salt = secrets.token_hex(16)
    return {"nom": nom, "email": email, "role": role, "statut": statut, "salt": salt,
            "hash": _hash(password, salt), "alert_sensors": list(sensors)}


class UserStore:
    def __init__(self, path=USERS_PATH):
        self.path = Path(path)
        self._lock = threading.RLock()
        self._sessions = {}   # jeton -> (identifiant, expiration)
        self._fails = {}      # identifiant -> [horodatages d'échecs]
        self._users = self._load()

    # -- persistance
    def _load(self):
        if self.path.exists():
            return json.loads(self.path.read_text(encoding="utf-8"))["users"]
        users = {u: _new_record(nom, mail, role, pw, "accepté", sens)
                 for u, nom, mail, role, pw, sens in SEED_USERS}
        self._users = users
        self._save()
        return users

    def _save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"users": self._users}, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self.path)

    def _public(self, name):
        u = self._users[name]
        return {"username": name, "nom": u["nom"], "email": u["email"], "role": u["role"],
                "statut": u["statut"], "alert_sensors": list(u["alert_sensors"])}

    # -- connexion
    def authenticate(self, username, password):
        """-> (utilisateur | None, message d'erreur)."""
        name = (username or "").strip().lower()
        with self._lock:
            now = time.time()
            fails = [t for t in self._fails.get(name, []) if now - t < FAIL_WINDOW_S]
            self._fails[name] = fails
            if len(fails) >= MAX_FAILS and now - fails[-1] < LOCK_S:
                return None, "Trop de tentatives. Réessayez dans une minute."
            u = self._users.get(name)
            ok = u is not None and hmac.compare_digest(_hash(password or "", u["salt"]), u["hash"])
            if not ok:
                fails.append(now)
                return None, "Identifiant ou mot de passe incorrect."
            self._fails.pop(name, None)
            if u["statut"] == "en attente":
                return None, "Votre demande est en attente de validation par l'administrateur."
            if u["statut"] == "refusé":
                return None, "Votre accès a été refusé par l'administrateur."
            return self._public(name), ""

    def create_session(self, username):
        token = secrets.token_urlsafe(32)
        with self._lock:
            self._sessions[token] = (username, time.time() + SESSION_TTL_S)
        return token

    def get_session(self, token):
        if not token:
            return None
        with self._lock:
            s = self._sessions.get(token)
            if s is None:
                return None
            name, exp = s
            if exp < time.time() or name not in self._users or self._users[name]["statut"] != "accepté":
                self._sessions.pop(token, None)
                return None
            return self._public(name)

    def end_session(self, token):
        with self._lock:
            self._sessions.pop(token, None)

    # -- demande d'accès
    def register(self, username, email, password):
        name = (username or "").strip().lower()
        email = (email or "").strip()
        if not USERNAME_RE.match(name):
            return False, "Identifiant : 3 à 20 caractères (lettres minuscules, chiffres, . _ -)."
        if not EMAIL_RE.match(email):
            return False, "Adresse e-mail invalide."
        if len(password or "") < 6:
            return False, "Mot de passe : 6 caractères minimum."
        with self._lock:
            if name in self._users:
                return False, "Cet identifiant existe déjà."
            self._users[name] = _new_record(name.capitalize(), email, "utilisateur", password, "en attente", [])
            self._save()
        return True, "Demande envoyée : l'administrateur doit l'accepter avant votre première connexion."

    # -- administration
    def list_users(self):
        with self._lock:
            return [self._public(n) for n in sorted(self._users)]

    def get_user(self, username):
        with self._lock:
            return self._public(username) if username in self._users else None

    def set_status(self, username, statut):
        with self._lock:
            u = self._users.get(username)
            if u is None or statut not in STATUTS:
                return False, "Utilisateur introuvable."
            if u["role"] == "admin" and statut != "accepté":
                return False, "Le compte administrateur ne peut pas être refusé."
            u["statut"] = statut
            for tok in [t for t, (n, _) in self._sessions.items() if n == username and statut != "accepté"]:
                self._sessions.pop(tok)
            self._save()
        return True, f"{username} : {statut}."

    def delete_user(self, username):
        with self._lock:
            u = self._users.get(username)
            if u is None:
                return False, "Utilisateur introuvable."
            if u["role"] == "admin":
                return False, "Le compte administrateur ne peut pas être supprimé."
            del self._users[username]
            for tok in [t for t, (n, _) in self._sessions.items() if n == username]:
                self._sessions.pop(tok)
            self._save()
        return True, f"{username} supprimé."

    def update_user(self, username, email=None, alert_sensors=None, password=None):
        with self._lock:
            u = self._users.get(username)
            if u is None:
                return False, "Utilisateur introuvable."
            if email is not None:
                if not EMAIL_RE.match(email.strip()):
                    return False, "Adresse e-mail invalide."
                u["email"] = email.strip()
            if alert_sensors is not None:
                u["alert_sensors"] = [s for s in alert_sensors if s in SENSORS]
            if password:
                if len(password) < 6:
                    return False, "Mot de passe : 6 caractères minimum."
                u["salt"] = secrets.token_hex(16)
                u["hash"] = _hash(password, u["salt"])
            self._save()
        return True, f"{username} : modifications enregistrées."

    def recipients_for(self, sensor):
        """Utilisateurs acceptés abonnés aux alertes de ce capteur (avec e-mail valide)."""
        with self._lock:
            return [self._public(n) for n, u in sorted(self._users.items())
                    if u["statut"] == "accepté" and sensor in u["alert_sensors"] and EMAIL_RE.match(u["email"])]
