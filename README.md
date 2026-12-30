# Outil de surveillance et d'analyse des données IoT (sujet 14)

## Lancement (Windows, terminal de VS Code ouvert dans ce dossier)
```
pip install dash plotly pandas numpy
python app.py
```
Puis ouvrir http://127.0.0.1:8050 — cliquer sur « Rejouer » pour rejouer les 300 mesures.

## Tests automatiques (sans Dash)
```
python -m unittest -v
```

## Exigences -> code
| Exigence | Où | Onglet |
|---|---|---|
| 1. Rejeu de 300 mesures, contrôle id / unités / ordre / doublons | `generator.py`, `quality.py`, rejeu dans `app.py` | Qualité |
| 2. Min / max / moyenne par fenêtre de 10, absent ≠ zéro | `analysis.py` | Fenêtres |
| 3. Seuil, variation brusque, silence (paramétrables) | `alerts.py` + tableau « Paramètres » | Surveillance / Alertes |
| 4. 1 alerte par épisode + retour normal, 2 graphiques, export | `alerts.py`, `charts.py`, bouton « Exporter le journal » | Alertes / Comparaison |
| Rapports e-mail automatisés | `report.py`, `rapport_auto.py` | Rapport e-mail |

## Règles de décision (à connaître pour la soutenance)
- Un champ vide = donnée **absente** (ignorée par les stats, ne déclenche ni ne ferme d'alerte).
  Un `0` est une vraie valeur. Un texte non numérique (« abc ») est rejeté.
- Fenêtre = 10 mesures consécutives d'un capteur (paramétrable) ; la dernière peut être incomplète.
- Doublon exact : ignoré. Même capteur + même instant mais valeur différente : 1re valeur conservée (« conflit »).
- Mesure hors ordre : conservée et réordonnée (ou rejetée, au choix).
- Silence : alerte à `dernier signal + délai` ; fin au prochain signal. L'horloge de surveillance est la dernière mesure reçue.
- Variation brusque : écart avec la dernière valeur valide ; l'épisode dure tant que les écarts restent brusques.

## Envoi automatique planifié
```
python rapport_auto.py --dry-run
python rapport_auto.py --to chef@entreprise.ma --only-if-alerts
```
(variables d'environnement : EMAIL_ADDRESS, EMAIL_PASSWORD, SMTP_SERVER, SMTP_PORT)
