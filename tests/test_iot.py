"""Tests des exigences 1 à 4 et du scénario de validation.  Lancer :  python -m unittest -v"""
import sys
import unittest
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import generator  # noqa: E402
import pipeline as pl  # noqa: E402
from alerts import detect_alerts, journal_csv  # noqa: E402
from analysis import window_stats  # noqa: E402
from config import default_params  # noqa: E402
from quality import validate  # noqa: E402

T0 = pd.Timestamp("2026-03-02 08:00:00")
RAW = pl.load_raw(Path(__file__).resolve().parent.parent / "data" / "mesures.csv")


def clean_frame(rows):
    """rows = [(capteur, secondes, valeur|None)] -> DataFrame 'clean' (mesures retenues)."""
    df = pd.DataFrame([{"seq": i, "sensor_id": s, "timestamp": T0 + pd.Timedelta(seconds=t),
                        "value": float("nan") if v is None else float(v), "absent": v is None}
                       for i, (s, t, v) in enumerate(rows)])
    return df.sort_values(["timestamp", "seq"]).reset_index(drop=True)


def params(**over):
    p = {"seuil_min": None, "seuil_max": 30.0, "variation_max": 5.0, "silence_s": 300}
    p.update(over)
    return {"A": p}


class Exigence1Qualite(unittest.TestCase):
    def test_jeu_de_donnees_300_mesures_5_capteurs(self):
        self.assertEqual(len(RAW), 300)
        valid_ids = set(RAW["sensor_id"]) & set(default_params())
        self.assertEqual(len(valid_ids), 5)
        self.assertEqual(generator.build_lines(), generator.build_lines())  # déterministe

    def test_controles(self):
        v = validate(RAW)
        c = v["status"].value_counts().to_dict()
        self.assertEqual(c["id_inconnu"], 3)
        self.assertEqual(c["unité_invalide"], 2)
        self.assertEqual(c["horodatage_invalide"], 1)
        self.assertEqual(c["valeur_invalide"], 1)
        self.assertEqual(c["dupliquée"], 6)
        self.assertEqual(c["conflit"], 1)
        self.assertEqual(c["hors_ordre"], 3)
        self.assertEqual(int(v["kept"].sum()), 286)

    def test_hors_ordre_reordonne_ou_rejete(self):
        self.assertEqual(int(validate(RAW, "réordonner")["kept"].sum()), 286)
        self.assertEqual(int(validate(RAW, "rejeter")["kept"].sum()), 283)
        clean = pl.run(RAW).clean
        for _, g in clean.groupby("sensor_id"):
            self.assertTrue(g["timestamp"].is_monotonic_increasing)


class Exigence2Fenetres(unittest.TestCase):
    def test_absent_n_est_pas_zero(self):
        rows = [("A", i * 60, None if i in (1, 2) else (0 if i in (3, 4, 5) else 10)) for i in range(10)]
        w = window_stats(clean_frame(rows), 10).iloc[0]
        self.assertEqual((w.n_valides, w.n_absentes, w.n_zeros), (8, 2, 3))
        self.assertEqual((w.minimum, w.maximum), (0.0, 10.0))
        self.assertAlmostEqual(w.moyenne, 50 / 8)        # 5 x 10 / 8 valeurs ; ni 5.0 ni 0

    def test_fenetre_entierement_absente_donne_nan_pas_zero(self):
        w = window_stats(clean_frame([("A", i * 60, None) for i in range(10)]), 10).iloc[0]
        self.assertTrue(pd.isna(w.moyenne) and pd.isna(w.minimum) and pd.isna(w.maximum))

    def test_fenetres_de_dix_et_derniere_incomplete(self):
        w = window_stats(clean_frame([("A", i * 60, i) for i in range(25)]), 10)
        self.assertEqual(w["n_mesures"].tolist(), [10, 10, 5])
        self.assertEqual(w["complete"].tolist(), [True, True, False])
        self.assertEqual(w["moyenne"].tolist(), [4.5, 14.5, 22.0])


class Exigence3Detection(unittest.TestCase):
    def test_seuil_depasse(self):
        j = detect_alerts(clean_frame([("A", 0, 20), ("A", 60, 31), ("A", 120, 20)]), params(variation_max=None))
        self.assertEqual(j["type"].tolist(), ["seuil"])
        self.assertEqual(j.loc[0, "valeur_debut"], 31)

    def test_variation_brusque(self):
        j = detect_alerts(clean_frame([("A", 0, 20), ("A", 60, 27), ("A", 120, 27.5)]), params())
        self.assertEqual(j["type"].tolist(), ["variation"])
        self.assertEqual(j.loc[0, "debut"], T0 + pd.Timedelta(seconds=60))

    def test_parametres_configurables(self):
        rows = [("A", 0, 20), ("A", 60, 31), ("A", 120, 20)]
        self.assertEqual(len(detect_alerts(clean_frame(rows), params(seuil_max=35, variation_max=50))), 0)
        self.assertEqual(len(detect_alerts(clean_frame(rows), params(seuil_max=25, variation_max=50))), 1)
        self.assertEqual(len(detect_alerts(clean_frame(rows), params(seuil_max=None, variation_max=50))), 0)

    def test_zero_declenche_seuil_min_mais_pas_une_donnee_absente(self):
        p = params(seuil_min=10.0, seuil_max=None, variation_max=None)
        self.assertEqual(len(detect_alerts(clean_frame([("A", 0, 20), ("A", 60, 0), ("A", 120, 20)]), p)), 1)
        self.assertEqual(len(detect_alerts(clean_frame([("A", 0, 20), ("A", 60, None), ("A", 120, 20)]), p)), 0)

    def test_silence_au_delai_prevu(self):
        # A s'arrête à t=600 ; B continue chaque minute. Délai de silence = 300 s.
        base = [("A", t, 20) for t in range(0, 601, 60)] + [("B", t, 5) for t in range(0, 1200, 60)]
        p = {**params(), "B": {"seuil_min": None, "seuil_max": None, "variation_max": None, "silence_s": 300}}
        j = detect_alerts(clean_frame(base), p)
        s = j[j["type"] == "silence"].iloc[0]
        self.assertEqual(s["capteur"], "A")
        self.assertEqual(s["debut"], T0 + pd.Timedelta(seconds=900))   # 600 + 300 : exactement le délai prévu
        self.assertEqual(s["statut"], "en cours")
        # horloge à 899 s : le délai n'est pas atteint -> pas d'alerte
        avant = clean_frame([r for r in base if r[1] <= 899])
        self.assertEqual(len(detect_alerts(avant, p)[lambda d: d["type"] == "silence"]), 0)


class Exigence4Episodes(unittest.TestCase):
    def test_une_seule_alerte_par_episode_avec_retour_a_la_normale(self):
        rows = [("A", 0, 20)] + [("A", 60 * k, 31 + k * 0.1) for k in range(1, 6)] + [("A", 400, 22)]
        j = detect_alerts(clean_frame(rows), params(variation_max=50))
        self.assertEqual(len(j), 1)                                    # 5 mesures hors seuil = 1 alerte
        self.assertEqual(j.loc[0, "fin"], T0 + pd.Timedelta(seconds=400))
        self.assertEqual(j.loc[0, "statut"], "résolue")
        self.assertAlmostEqual(j.loc[0, "valeur_pic"], 31.5)

    def test_donnee_absente_ne_ferme_ni_n_ouvre_un_episode(self):
        p = params(variation_max=None)
        j = detect_alerts(clean_frame([("A", 0, 31), ("A", 60, None), ("A", 120, 32), ("A", 180, 20)]), p)
        self.assertEqual(len(j), 1)
        self.assertEqual(j.loc[0, "fin"], T0 + pd.Timedelta(seconds=180))

    def test_deux_episodes_distincts(self):
        rows = [("A", 0, 20), ("A", 60, 31), ("A", 120, 20), ("A", 180, 31), ("A", 240, 20)]
        self.assertEqual(len(detect_alerts(clean_frame(rows), params(variation_max=50))), 2)

    def test_export_du_journal(self):
        j = pl.run(RAW).journal
        out = pd.read_csv(pd.io.common.StringIO(journal_csv(j).lstrip("\ufeff")))
        self.assertEqual(len(out), len(j))
        self.assertEqual(list(out.columns), list(j.columns))


class ScenarioDeValidation(unittest.TestCase):
    def test_mesure_repetee_ne_modifie_pas_la_moyenne(self):
        sans_raw = RAW.iloc[:60].reset_index(drop=True)
        sans = pl.run(sans_raw)
        # la 1re mesure (TEMP-01, valide) est retransmise à l'identique à la fin du flux
        avec_raw = pd.concat([sans_raw, sans_raw.iloc[[0]]], ignore_index=True)
        avec_raw["seq"] = range(1, len(avec_raw) + 1)
        avec = pl.run(avec_raw)
        dup = lambda r: int((r.validated["status"] == "dupliquée").sum())  # noqa: E731
        self.assertEqual(dup(avec), dup(sans) + 1)                 # la répétition est détectée et ignorée
        pd.testing.assert_frame_equal(sans.windows, avec.windows)  # moyennes, min, max inchangés

    def test_rejeu_complet_alertes_attendues(self):
        j = pl.run(RAW).journal
        self.assertEqual(sorted(zip(j["capteur"], j["type"], j["statut"])),
                         [("CO2-01", "silence", "en cours"), ("HUM-01", "silence", "résolue"),
                          ("PRES-01", "variation", "résolue"), ("TEMP-01", "seuil", "résolue")])
        co2 = j[j["capteur"] == "CO2-01"].iloc[0]       # dernier signal 08:50 + 300 s = 08:55
        self.assertEqual(co2["debut"], pd.Timestamp("2026-03-02 08:55:00"))

    def test_rejeu_progressif(self):
        n_alertes = [len(pl.run(RAW, n).journal) for n in (0, 100, 200, 300)]
        self.assertEqual(n_alertes[0], 0)
        self.assertEqual(n_alertes[-1], 4)
        self.assertEqual(n_alertes, sorted(n_alertes))   # jamais de disparition d'épisode au fil du rejeu


import json  # noqa: E402
import tempfile  # noqa: E402
import time  # noqa: E402
from unittest.mock import patch  # noqa: E402

import auth  # noqa: E402
import views as vw  # noqa: E402
from notifier import Notifier, build_message  # noqa: E402
from settings import SettingsStore, params_from_rows  # noqa: E402
from stream import LiveStream  # noqa: E402


def tmp(name):
    return Path(tempfile.mkdtemp()) / name


class Comptes(unittest.TestCase):
    def setUp(self):
        self.u = auth.UserStore(tmp("users.json"))

    def test_roles_et_connexion(self):
        admin, _ = self.u.authenticate("admin", "admin123")
        simple, _ = self.u.authenticate("ahmed", "ahmed123")
        self.assertEqual((admin["role"], simple["role"]), ("admin", "utilisateur"))
        self.assertIsNone(self.u.authenticate("ahmed", "faux")[0])
        self.assertEqual(sum(1 for x in self.u.list_users() if x["role"] == "utilisateur"), 2)

    def test_mots_de_passe_jamais_en_clair(self):
        raw = self.u.path.read_text(encoding="utf-8")
        self.assertNotIn("admin123", raw)
        self.assertNotIn("ahmed123", raw)

    def test_demande_d_acces_doit_etre_acceptee(self):
        ok, _ = self.u.register("nadia", "nadia@example.com", "secret1")
        self.assertTrue(ok)
        user, err = self.u.authenticate("nadia", "secret1")
        self.assertIsNone(user)
        self.assertIn("attente", err)
        self.u.set_status("nadia", "accepté")
        self.assertIsNotNone(self.u.authenticate("nadia", "secret1")[0])
        self.u.set_status("nadia", "refusé")
        self.assertIn("refusé", self.u.authenticate("nadia", "secret1")[1])

    def test_inscription_validee(self):
        self.assertFalse(self.u.register("ab", "a@b.com", "secret1")[0])          # identifiant trop court
        self.assertFalse(self.u.register("nadia", "pas-un-mail", "secret1")[0])   # e-mail invalide
        self.assertFalse(self.u.register("nadia", "n@b.com", "123")[0])           # mot de passe trop court
        self.assertFalse(self.u.register("ahmed", "n@b.com", "secret1")[0])       # déjà pris

    def test_session_et_revocation(self):
        tok = self.u.create_session("ahmed")
        self.assertEqual(self.u.get_session(tok)["username"], "ahmed")
        self.u.set_status("ahmed", "refusé")                                       # accès retiré -> session coupée
        self.assertIsNone(self.u.get_session(tok))
        self.assertIsNone(self.u.get_session("jeton-invente"))
        self.assertIsNone(self.u.get_session(None))

    def test_session_expiree(self):
        tok = self.u.create_session("ahmed")
        with patch.object(auth.time, "time", return_value=time.time() + auth.SESSION_TTL_S + 5):
            self.assertIsNone(self.u.get_session(tok))

    def test_blocage_apres_echecs_repetes(self):
        for _ in range(auth.MAX_FAILS):
            self.u.authenticate("ahmed", "faux")
        self.assertIn("Trop de tentatives", self.u.authenticate("ahmed", "ahmed123")[1])

    def test_admin_protege(self):
        self.assertFalse(self.u.delete_user("admin")[0])
        self.assertFalse(self.u.set_status("admin", "refusé")[0])

    def test_destinataires_par_capteur(self):
        names = lambda s: [x["username"] for x in self.u.recipients_for(s)]  # noqa: E731
        self.assertEqual(names("TEMP-01"), ["admin", "ahmed"])
        self.assertEqual(names("CO2-01"), ["admin", "salma"])
        self.u.update_user("ahmed", alert_sensors=["CO2-01"])
        self.assertEqual(names("TEMP-01"), ["admin"])
        self.assertEqual(names("CO2-01"), ["admin", "ahmed", "salma"])
        self.u.set_status("salma", "refusé")                                       # refusé : plus d'e-mail
        self.assertEqual(names("CO2-01"), ["admin", "ahmed"])

    def test_persistance(self):
        self.u.update_user("ahmed", email="nouveau@example.com")
        again = auth.UserStore(self.u.path)
        self.assertEqual(again.get_user("ahmed")["email"], "nouveau@example.com")


class Parametres(unittest.TestCase):
    def test_modification_persistee_et_version(self):
        path = tmp("settings.json")
        st = SettingsStore(path)
        v0 = st.version
        p = params_from_rows([{"capteur": "TEMP-01", "seuil_max": "35", "silence_s": ""}], st.get()["params"])
        st.update(params=p, window=5, ordre="rejeter")
        self.assertEqual(st.version, v0 + 1)
        again = SettingsStore(path).get()
        self.assertEqual(again["params"]["TEMP-01"]["seuil_max"], 35.0)
        self.assertIsNone(again["params"]["TEMP-01"]["silence_s"])                 # cellule vide = contrôle désactivé
        self.assertEqual((again["window"], again["ordre"]), (5, "rejeter"))
        st.update(window=1000)
        self.assertEqual(st.get()["window"], 100)

    def test_saisie_invalide_ignoree(self):
        p = params_from_rows([{"capteur": "TEMP-01", "seuil_max": "abc"}])
        self.assertEqual(p["TEMP-01"]["seuil_max"], 30.0)


class EmailsAutomatiques(unittest.TestCase):
    def setUp(self):
        self.users = auth.UserStore(tmp("users.json"))
        self.sent = []
        self.n = Notifier(self.users, sender=lambda cfg, msg: self.sent.append(msg), async_send=False)
        self.n.set_smtp("alertes@example.com", "pw", "smtp.example.com", 587)
        self.res = pl.run(RAW)

    def dest(self):
        return sorted((str(m["Subject"]), str(m["To"])) for m in self.sent)

    def test_chaque_personne_recoit_les_alertes_de_ses_capteurs(self):
        self.n.handle(self.res, notify_recovery=False)
        self.assertEqual(self.dest(), sorted([
            ("[ALERTE] TEMP-01 · Seuil dépassé", "admin@example.com"), ("[ALERTE] TEMP-01 · Seuil dépassé", "ahmed@example.com"),
            ("[ALERTE] HUM-01 · Capteur silencieux", "admin@example.com"), ("[ALERTE] HUM-01 · Capteur silencieux", "ahmed@example.com"),
            ("[ALERTE] PRES-01 · Variation brusque", "admin@example.com"), ("[ALERTE] PRES-01 · Variation brusque", "salma@example.com"),
            ("[ALERTE] CO2-01 · Capteur silencieux", "admin@example.com"), ("[ALERTE] CO2-01 · Capteur silencieux", "salma@example.com")]))

    def test_aucun_doublon_d_envoi(self):
        self.n.handle(self.res)
        n = len(self.sent)
        self.n.handle(self.res)
        self.n.handle(self.res)
        self.assertEqual(len(self.sent), n)

    def test_retour_a_la_normale_optionnel(self):
        self.n.handle(self.res, notify_recovery=True)
        retours = [m for m in self.sent if str(m["Subject"]).startswith("[Retour")]
        self.assertEqual(len(retours), 6)                                          # 3 épisodes résolus x 2 destinataires

    def test_sans_smtp_rien_n_est_envoye_mais_c_est_trace(self):
        n = Notifier(self.users, sender=lambda *a: self.fail("ne doit rien envoyer"), async_send=False)
        with patch("notifier.file_smtp", return_value=None), patch("notifier.env_smtp", return_value=None):
            n.handle(self.res, notify_recovery=False)
        self.assertEqual(len(n.log_rows()), 8)
        self.assertTrue(all("SMTP non configuré" in r["statut"] for r in n.log_rows()))

    def test_capteur_sans_abonne(self):
        for u in ("admin", "ahmed", "salma"):
            self.users.update_user(u, alert_sensors=[])
        self.n.handle(self.res, notify_recovery=False)
        self.assertEqual(self.sent, [])
        self.assertTrue(any("Aucun utilisateur" in r["statut"] for r in self.n.log_rows()))

    def test_echec_d_envoi_n_arrete_pas_le_flux(self):
        def boom(cfg, msg):
            raise OSError("serveur injoignable")
        n = Notifier(self.users, sender=boom, async_send=False)
        n.set_smtp("a@example.com", "pw", "smtp.example.com", 587)
        n.handle(self.res, notify_recovery=False)
        self.assertTrue(all(r["statut"].startswith("Échec") for r in n.log_rows()))

    def test_contenu_du_message(self):
        ev = next(e for _, e in __import__("notifier").events_from_journal(self.res.journal) if e["capteur"] == "TEMP-01")
        m = build_message("a@b.com", {"nom": "Ahmed", "email": "ahmed@example.com"}, ev)
        self.assertIn("Seuil max 30 dépassé", m.get_content())
        self.assertIn("Bonjour Ahmed", m.get_content())


class FluxEnDirect(unittest.TestCase):
    def make(self, **kw):
        users = auth.UserStore(tmp("users.json"))
        self.sent = []
        notif = Notifier(users, sender=lambda cfg, msg: self.sent.append(str(msg["To"]) + "|" + str(msg["Subject"])),
                         async_send=False)
        notif.set_smtp("a@example.com", "pw", "smtp.example.com", 587)
        self.settings = SettingsStore(tmp("settings.json"))
        return LiveStream(RAW, self.settings, notif, **kw), notif

    def test_arrivee_progressive_et_arret_a_la_fin(self):
        s, _ = self.make(speed=100)
        self.assertEqual(s.snapshot().pos, 0)
        s.step(); self.assertEqual(s.snapshot().pos, 100)
        s.step(); s.step(); s.step()
        snap = s.snapshot()
        self.assertEqual((snap.pos, snap.running), (300, False))
        self.assertEqual(len(snap.res.journal), 4)

    def test_chaque_alerte_est_envoyee_une_seule_fois_pendant_le_direct(self):
        s, _ = self.make(speed=3)
        versions = []
        while s.snapshot().running:
            s.step(); versions.append(s.snapshot().version)
            s.snapshot()
        self.assertEqual(len(self.sent), len(set(self.sent)))                      # aucun doublon
        self.assertEqual(sum(1 for m in self.sent if "[ALERTE]" in m), 8)
        self.assertEqual(versions, sorted(versions))

    def test_pause_et_vitesse(self):
        s, _ = self.make(speed=3)
        s.toggle(); s.step()
        self.assertEqual(s.snapshot().pos, 0)                                      # en pause : rien n'arrive
        s.toggle(); s.set_speed(10); s.step()
        self.assertEqual(s.snapshot().pos, 10)

    def test_rejouer_reinitialise_et_renvoie(self):
        s, notif = self.make(speed=300)
        s.step(); s.snapshot()
        n1 = len(self.sent)
        self.assertGreater(n1, 0)
        s.reset()
        self.assertEqual(s.snapshot().pos, 0)
        s.step(); s.snapshot()
        self.assertEqual(len(self.sent), 2 * n1)

    def test_changement_de_seuil_par_l_admin_se_repercute_pour_tous(self):
        s, _ = self.make(speed=300)
        s.step()
        self.assertIn("seuil", s.snapshot().res.journal["type"].tolist())
        p = params_from_rows([{"capteur": "TEMP-01", "seuil_max": 40}], self.settings.get()["params"])
        self.settings.update(params=p)
        self.assertNotIn("seuil", s.snapshot().res.journal["type"].tolist())


class Affichage(unittest.TestCase):
    def test_anomalies_separees_par_capteur(self):
        g = vw.anomaly_groups(pl.run(RAW).validated)
        self.assertEqual(set(g), set(default_params()) | {"inconnu"})
        self.assertEqual(len(g["inconnu"]), 3)
        self.assertEqual(sum(len(v) for v in g.values()), 3 + 2 + 1 + 1 + 6 + 1 + 3)  # toutes les anomalies, une seule fois
        self.assertTrue(all("Capteur (brut)" in r for r in g["inconnu"]))
        self.assertTrue(all(set(r) == set(vw.ANOMALY_COLS) for r in g["TEMP-01"]))

    def test_tableaux_vides_au_demarrage(self):
        res = pl.run(RAW, 0)
        self.assertEqual(vw.journal_rows(res.journal), [])
        self.assertEqual(vw.window_rows(res.windows), [])
        self.assertTrue(all(v == [] for v in vw.anomaly_groups(res.validated).values()))


if __name__ == "__main__":
    unittest.main(verbosity=2)
