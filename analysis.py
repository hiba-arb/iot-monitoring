"""Exigence 2 : min / max / moyenne par fenêtre de N mesures (absent ≠ zéro)."""
import pandas as pd

WINDOW_COLUMNS = ["capteur", "fenetre", "debut", "fin", "n_mesures", "n_valides", "n_absentes",
                  "n_zeros", "minimum", "maximum", "moyenne", "complete"]


def window_stats(clean, size=10):
    """Fenêtres consécutives de `size` mesures par capteur (ordre chronologique).

    - une donnée ABSENTE occupe une place dans la fenêtre mais est ignorée par min/max/moyenne ;
    - une valeur ZÉRO est une vraie valeur : elle compte dans min/max/moyenne ;
    - fenêtre sans aucune valeur : min/max/moyenne = NaN (jamais 0) ;
    - la dernière fenêtre peut être incomplète (complete = False).
    """
    if clean.empty:
        return pd.DataFrame(columns=WINDOW_COLUMNS)
    size = max(int(size), 1)
    df = clean.sort_values(["sensor_id", "timestamp", "seq"]).copy()
    df["fenetre"] = df.groupby("sensor_id").cumcount() // size + 1
    df["zero"] = df["value"] == 0  # NaN == 0 -> False : une donnée absente n'est pas un zéro
    out = (df.groupby(["sensor_id", "fenetre"])
             .agg(debut=("timestamp", "min"), fin=("timestamp", "max"),
                  n_mesures=("seq", "size"), n_valides=("value", "count"),
                  n_zeros=("zero", "sum"), minimum=("value", "min"),
                  maximum=("value", "max"), moyenne=("value", "mean"))
             .reset_index().rename(columns={"sensor_id": "capteur"}))
    out["n_absentes"] = out["n_mesures"] - out["n_valides"]
    out["n_zeros"] = out["n_zeros"].astype(int)
    out["complete"] = out["n_mesures"] >= size
    return out[WINDOW_COLUMNS]
