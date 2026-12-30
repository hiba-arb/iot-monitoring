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
from report import build_report, make_message  # noqa: E402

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


class Rapport(unittest.TestCase):
    def test_rapport_et_message(self):
        rep = build_report(pl.run(RAW))
        self.assertIn("Mesures reçues : 300", rep["text"])
        self.assertIn("CO2-01", rep["text"])
        self.assertIn("1 alerte(s) en cours", rep["subject"])
        msg = make_message("a@b.com", "c@d.com", rep)
        self.assertEqual([p.get_filename() for p in msg.iter_attachments()], ["journal_alertes.csv"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
