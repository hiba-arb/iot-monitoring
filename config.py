"""Capteurs connus et paramètres de détection par défaut (modifiables dans l'interface)."""

# Identifiant et unité attendus : toute mesure qui ne correspond pas est rejetée (Exigence 1).
SENSORS = {
    "TEMP-01": {"nom": "Température salle serveur", "unite": "°C",
                "seuil_min": None, "seuil_max": 30.0, "variation_max": 5.0, "silence_s": 300},
    "HUM-01": {"nom": "Humidité salle serveur", "unite": "%",
               "seuil_min": 20.0, "seuil_max": 70.0, "variation_max": 10.0, "silence_s": 300},
    "PRES-01": {"nom": "Pression atmosphérique", "unite": "hPa",
                "seuil_min": 990.0, "seuil_max": 1030.0, "variation_max": 8.0, "silence_s": 300},
    "VIB-01": {"nom": "Vibration moteur", "unite": "mm/s",
               "seuil_min": None, "seuil_max": 7.0, "variation_max": 4.0, "silence_s": 300},
    "CO2-01": {"nom": "Qualité de l'air (CO2)", "unite": "ppm",
               "seuil_min": None, "seuil_max": 1000.0, "variation_max": 150.0, "silence_s": 300},
}
PARAM_FIELDS = ("seuil_min", "seuil_max", "variation_max", "silence_s")
DEFAULT_WINDOW = 10  # taille de fenêtre (en mesures) pour min / max / moyenne


def default_params():
    """{capteur: {seuil_min, seuil_max, variation_max, silence_s}} ; None = pas de contrôle."""
    return {sid: {k: s[k] for k in PARAM_FIELDS} for sid, s in SENSORS.items()}
