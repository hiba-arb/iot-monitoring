"""Exigences 3 et 4 : détection (seuil, variation brusque, silence) et journal d'épisodes.

Un ÉPISODE = une seule ligne de journal, avec un début (l'alerte) et une fin (le retour à la normale).
  - seuil     : valeur > seuil_max ou < seuil_min. Fin : première valeur de nouveau dans la plage.
  - variation : |valeur - valeur valide précédente| > variation_max. L'épisode dure tant que
                les mesures successives varient brusquement ; fin : première variation normale.
  - silence   : aucun signal depuis silence_s secondes. Début = dernier signal + silence_s
                (le délai prévu). Fin : prochain signal.
Une donnée absente ne déclenche rien et ne ferme rien (elle n'apporte aucune information).
"""
import pandas as pd

JOURNAL_COLUMNS = ["id", "capteur", "type", "debut", "fin", "statut", "duree_s",
                   "valeur_debut", "valeur_pic", "detail"]


def _num(x):
    if x is None or (isinstance(x, float) and pd.isna(x)) or x == "":
        return None
    return float(x)


def _episode(sid, kind, debut, **extra):
    return {"capteur": sid, "type": kind, "debut": debut, "fin": None, **extra}


def _scan(sid, g, p):
    """Seuil et variation brusque, mesure par mesure."""
    smax, smin, vmax = _num(p.get("seuil_max")), _num(p.get("seuil_min")), _num(p.get("variation_max"))
    out, ep_s, ep_v, prev = [], None, None, None
    for row in g.itertuples(index=False):
        if row.absent:
            continue
        v, ts = row.value, row.timestamp
        side = "haut" if (smax is not None and v > smax) else ("bas" if (smin is not None and v < smin) else None)
        if ep_s is not None and side != ep_s["side"]:
            ep_s["fin"] = ts                         # retour à la normale (ou changement de côté)
            out.append(ep_s)
            ep_s = None
        if side and ep_s is None:
            ep_s = _episode(sid, "seuil", ts, valeur_debut=v, valeur_pic=v, side=side,
                            limite=smax if side == "haut" else smin)
        elif side:
            ep_s["valeur_pic"] = max(ep_s["valeur_pic"], v) if side == "haut" else min(ep_s["valeur_pic"], v)

        if prev is not None and vmax is not None:
            delta = v - prev
            if abs(delta) > vmax:
                if ep_v is None:
                    ep_v = _episode(sid, "variation", ts, valeur_debut=v, valeur_pic=v,
                                    delta=delta, limite=vmax)
                elif abs(delta) > abs(ep_v["delta"]):
                    ep_v["delta"], ep_v["valeur_pic"] = delta, v
            elif ep_v is not None:
                ep_v["fin"] = ts
                out.append(ep_v)
                ep_v = None
        prev = v
    out += [e for e in (ep_s, ep_v) if e is not None]  # épisodes encore en cours
    return out


def _silence(sid, g, p, start, now, count_absent):
    s = _num(p.get("silence_s"))
    if s is None:
        return []
    sig = g if count_absent else g[~g["absent"]]
    times = sig["timestamp"].drop_duplicates().sort_values().tolist()
    delay, out, last, had = pd.Timedelta(seconds=s), [], start, False
    for t in times:
        if t - last >= delay:
            out.append(_episode(sid, "silence", last + delay, fin=t, valeur_debut=None, valeur_pic=None,
                                dernier_signal=last if had else None, limite=s))
        last, had = t, True
    if now - last >= delay:
        out.append(_episode(sid, "silence", last + delay, valeur_debut=None, valeur_pic=None,
                            dernier_signal=last if had else None, limite=s))
    return out


def _detail(e):
    g = lambda x: f"{x:g}"  # noqa: E731
    if e["type"] == "seuil":
        if e["side"] == "haut":
            return f"Seuil max {g(e['limite'])} dépassé : {g(e['valeur_debut'])} (pic {g(e['valeur_pic'])})"
        return f"Sous le seuil min {g(e['limite'])} : {g(e['valeur_debut'])} (creux {g(e['valeur_pic'])})"
    if e["type"] == "variation":
        return f"Variation brusque de {e['delta']:+g} (maximum autorisé {g(e['limite'])})"
    since = (f"dernier signal à {e['dernier_signal']:%H:%M:%S}" if e.get("dernier_signal") is not None
             else "aucun signal depuis le début de la surveillance")
    return f"Aucune donnée depuis {g(e['limite'])} s ({since})"


def detect_alerts(clean, params, now=None, absente_compte_signal=False):
    """Journal des épisodes. `now` = horloge de surveillance (par défaut : dernière mesure reçue)."""
    if clean.empty:
        return pd.DataFrame(columns=JOURNAL_COLUMNS)
    clean = clean.sort_values(["timestamp", "seq"])
    start = clean["timestamp"].min()
    now = clean["timestamp"].max() if now is None else now
    episodes = []
    for sid, p in params.items():
        g = clean[clean["sensor_id"] == sid]
        episodes += _scan(sid, g, p)
        episodes += _silence(sid, g, p, start, now, absente_compte_signal)
    if not episodes:
        return pd.DataFrame(columns=JOURNAL_COLUMNS)
    df = pd.DataFrame([{**e, "detail": _detail(e)} for e in episodes])
    for col in ("valeur_debut", "valeur_pic"):
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df["debut"], df["fin"] = pd.to_datetime(df["debut"]), pd.to_datetime(df["fin"])
    df["statut"] = df["fin"].map(lambda x: "en cours" if pd.isna(x) else "résolue")
    df["duree_s"] = (df["fin"].fillna(now) - df["debut"]).dt.total_seconds()
    df = df.sort_values(["debut", "capteur"]).reset_index(drop=True)
    df["id"] = [f"A-{i:03d}" for i in range(1, len(df) + 1)]
    return df[JOURNAL_COLUMNS]


def journal_csv(journal):
    """Journal exportable (UTF-8 avec BOM pour qu'Excel lise bien les accents)."""
    out = journal.copy()
    for col in ("debut", "fin"):
        out[col] = out[col].dt.strftime("%Y-%m-%d %H:%M:%S")
    return "\ufeff" + out.to_csv(index=False)
