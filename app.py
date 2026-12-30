"""
Outil de surveillance et d'analyse des données IoT (Dash + Plotly + Pandas)
Lancer :  python app.py   puis ouvrir http://127.0.0.1:8050

  Rejeu des 300 mesures (bouton « Rejouer ») -> contrôle qualité (Ex. 1) -> fenêtres min/max/moyenne (Ex. 2)
  -> alertes seuil / variation / silence configurables (Ex. 3) -> journal d'épisodes, comparaison, export (Ex. 4)
  -> rapport automatisé par e-mail.
Architecture : quality / analysis / alerts / pipeline (logique, testée) · charts · report · app (interface).
"""
import json
import os
import smtplib
import socket
from functools import lru_cache
from pathlib import Path

import pandas as pd
from dash import Dash, Input, Output, State, ctx, dash_table, dcc, html, no_update

import charts as ch
import pipeline as pl
from alerts import journal_csv
from config import DEFAULT_WINDOW, PARAM_FIELDS, SENSORS, default_params
from quality import LABELS, quality_summary
from report import build_report, send_report

BASE = Path(__file__).parent
DATA_PATH = Path(os.getenv("MESURES_CSV", BASE / "data" / "mesures.csv"))
if not DATA_PATH.exists():
    import generator
    generator.main()
RAW = pl.load_raw(DATA_PATH)
N = len(RAW)

app = Dash(__name__, title="Surveillance IoT")
server = app.server


# ---------------------------------------------------------------- Calcul (mis en cache, fonction pure)
def table_to_params(rows):
    """Lignes du tableau de paramètres -> {capteur: {champ: float | None}}. Cellule vide = pas de contrôle."""
    params = default_params()
    for r in rows or []:
        sid = r.get("capteur")
        if sid not in params:
            continue
        for f in PARAM_FIELDS:
            v = r.get(f)
            try:
                params[sid][f] = None if v in (None, "") else float(v)
            except (TypeError, ValueError):
                pass
    return params


@lru_cache(maxsize=64)
def _compute(pos, rows_json, win, ordre, abs_sig):
    params = table_to_params(json.loads(rows_json))
    return pl.run(RAW, pos, params, win, ordre, abs_sig), params


def compute(pos, rows, win, ordre, abs_sig):
    win = max(int(win or DEFAULT_WINDOW), 1)
    return _compute(int(pos or 0), json.dumps(rows or [], sort_keys=True), win,
                    ordre or "réordonner", bool(abs_sig))


# ---------------------------------------------------------------- Helpers d'affichage
def fmt_ts(x):
    return "—" if pd.isna(x) else f"{x:%d/%m %H:%M:%S}"


def fmt_num(x, unit=""):
    return "—" if pd.isna(x) else f"{x:g}{(' ' + unit) if unit else ''}"


def fmt_dur(s):
    if pd.isna(s):
        return "—"
    s = int(s)
    return f"{s // 60} min {s % 60:02d} s"


def kpi(label, value, sub="", tone=""):
    return html.Div(className=f"kpi {tone}", children=[
        html.Div(label, className="kpi-label"), html.Div(value, className="kpi-value"),
        html.Div(sub, className="kpi-sub")])


def card(title, fig=None, content=None):
    body = content if content is not None else dcc.Graph(
        figure=fig, config={"displaylogo": False, "displayModeBar": False})
    return html.Div(className="card", children=[html.Div(title, className="card-title"), body])


def status(msg, ok=True):
    return html.Div(msg, className="status " + ("ok" if ok else "err"))


def table(df, page_size=10):
    return dash_table.DataTable(
        data=df.to_dict("records"), columns=[{"name": c, "id": c} for c in df.columns],
        page_size=page_size, sort_action="native", style_table={"overflowX": "auto"},
        style_cell={"fontFamily": "Inter, Roboto, Arial, sans-serif", "fontSize": 13, "padding": "8px 10px",
                    "textAlign": "left", "border": "none", "borderBottom": "1px solid #E2E8F0",
                    "maxWidth": 420, "overflow": "hidden", "textOverflow": "ellipsis"},
        style_header={"backgroundColor": "#F4F6FA", "fontWeight": "600", "color": "#334155"},
        style_data_conditional=[
            {"if": {"filter_query": '{Statut} = "en cours"'}, "color": ch.RED, "fontWeight": "600"}])


def journal_view(j):
    return pd.DataFrame({
        "ID": j["id"], "Capteur": j["capteur"], "Type": j["type"], "Début (alerte)": j["debut"].map(fmt_ts),
        "Fin (retour normal)": j["fin"].map(fmt_ts), "Statut": j["statut"],
        "Durée": j["duree_s"].map(fmt_dur), "Valeur": j["valeur_debut"].map(fmt_num), "Détail": j["detail"]})


def friendly(e):
    txt = str(e)
    if isinstance(e, smtplib.SMTPAuthenticationError):
        return ("Identifiants refusés. Avec Gmail, utilisez un « mot de passe d'application » "
                "(validation en 2 étapes requise), pas votre mot de passe habituel.")
    if isinstance(e, (socket.gaierror, TimeoutError, ConnectionError, OSError)):
        return f"Serveur SMTP injoignable ({txt}). Vérifiez le serveur, le port et votre connexion."
    return f"Erreur : {txt}"


# ---------------------------------------------------------------- Onglets d'analyse
def tab_monitor(res, params, sensor):
    kept = int(res.validated["kept"].sum())
    active = res.journal[res.journal["statut"] == "en cours"]
    cards = []
    for s in pl.sensor_states(res).itertuples():
        if "silence" in s.alertes:
            cls, txt = "silent", "SILENCE"
        elif s.alertes:
            cls, txt = "alert", "ALERTE : " + ", ".join(s.alertes)
        else:
            cls, txt = "ok", "OK"
        cards.append(html.Div(className=f"scard {cls}", children=[
            html.Div(s.capteur, className="scard-id"), html.Div(s.nom, className="scard-name"),
            html.Div(fmt_num(s.derniere_valeur, s.unite), className="scard-val"),
            html.Div(f"dernier signal {fmt_ts(s.dernier_signal)}", className="kpi-sub"),
            html.Div(txt, className="badge")]))
    return html.Div([
        html.Div(className="kpi-row", children=[
            kpi("Mesures reçues", f"{res.n} / {N}"),
            kpi("Mesures retenues", str(kept)),
            kpi("Mesures rejetées", str(res.n - kept), "voir l'onglet Qualité", tone="warn" if res.n - kept else ""),
            kpi("Alertes en cours", str(len(active)), tone="warn" if len(active) else ""),
            kpi("Épisodes enregistrés", str(len(res.journal)))]),
        html.Div(className="scards", children=cards),
        card(f"Détail : {sensor} — {SENSORS[sensor]['nom']}", ch.sensor_detail(res, sensor, params)),
        card("Alertes en cours", content=(table(journal_view(active), 5) if len(active)
                                          else html.Div("Aucune alerte en cours.", className="muted"))),
    ])


def tab_quality(res, params, sensor, ordre):
    v = res.validated
    summ = quality_summary(v, ordre)
    summ_view = pd.DataFrame({"Contrôle": summ["controle"], "Anomalies": summ["anomalies"],
                              "Traitement": summ["traitement"], "État": summ["etat"]})
    anomalies = v[v["status"] != "valide"]
    anom_view = pd.DataFrame({
        "N° reçu": anomalies["seq"], "Capteur (brut)": anomalies["raw_sensor_id"],
        "Horodatage (brut)": anomalies["raw_timestamp"], "Valeur (brute)": anomalies["raw_value"],
        "Unité (brute)": anomalies["raw_unit"], "Anomalie": anomalies["status"].map(LABELS),
        "Décision": anomalies["kept"].map({True: "Conservée", False: "Rejetée"})})
    kept = int(v["kept"].sum())
    return html.Div([
        html.Div(className="kpi-row", children=[
            kpi("Lignes reçues", str(len(v))), kpi("Retenues", str(kept)),
            kpi("Rejetées", str(len(v) - kept), tone="warn" if len(v) - kept else ""),
            kpi("Données absentes", str(int((v["kept"] & v["absent"]).sum())), "champ vide ≠ zéro"),
            kpi("Vraies valeurs zéro", str(int((v["kept"] & (v["value"] == 0)).sum())), "comptées dans les stats")]),
        card("Contrôles effectués", content=table(summ_view, 6)),
        card("Lignes en anomalie", content=table(anom_view, 12) if len(anom_view)
             else html.Div("Aucune anomalie.", className="muted")),
    ])


def tab_windows(res, params, sensor, win):
    w = res.windows[res.windows["capteur"] == sensor]
    view = pd.DataFrame({
        "Fenêtre": w["fenetre"], "Début": w["debut"].map(fmt_ts), "Fin": w["fin"].map(fmt_ts),
        "Mesures": w["n_mesures"], "Valides": w["n_valides"], "Absentes": w["n_absentes"],
        "Zéros": w["n_zeros"], "Min": w["minimum"].map(fmt_num), "Max": w["maximum"].map(fmt_num),
        "Moyenne": w["moyenne"].map(lambda x: "—" if pd.isna(x) else f"{x:.3f}"),
        "Complète": w["complete"].map({True: "oui", False: "non"})})
    return html.Div([
        html.Div(className="note", children=(
            f"Fenêtres consécutives de {win} mesures par capteur. Une donnée absente est ignorée par "
            "min/max/moyenne (elle n'est pas remplacée par 0) ; une valeur zéro est une vraie mesure et "
            "est comptée. Une fenêtre sans aucune valeur affiche « — », jamais 0.")),
        card(f"Fenêtres de {sensor} : moyenne et étendue min–max", ch.windows_chart(res, sensor)),
        card("Statistiques par fenêtre", content=table(view, 10)),
    ])


def tab_alerts(res, params, sensor):
    j = res.journal
    n = lambda t: int((j["type"] == t).sum()) if len(j) else 0  # noqa: E731
    return html.Div([
        html.Div(className="kpi-row", children=[
            kpi("Épisodes", str(len(j))), kpi("Seuil", str(n("seuil"))),
            kpi("Variation brusque", str(n("variation"))), kpi("Silence", str(n("silence"))),
            kpi("En cours", str(int((j["statut"] == "en cours").sum())) if len(j) else "0")]),
        card("Journal des alertes (une ligne = un épisode : alerte + retour à la normale)",
             content=table(journal_view(j), 12) if len(j) else html.Div("Aucune alerte.", className="muted")),
    ])


def tab_compare(res, params, sensor):
    return html.Div([
        card("Graphique 1 : évolution comparée des capteurs", ch.compare_trend(res)),
        card("Graphique 2 : épisodes d'alerte par capteur et par type", ch.compare_alerts(res)),
    ])


TABS = {"monitor": tab_monitor, "quality": tab_quality, "windows": tab_windows,
        "alerts": tab_alerts, "compare": tab_compare}


# ---------------------------------------------------------------- Layout
def field(label, component):
    return html.Div(className="field", children=[html.Label(label), component])


params_table = dash_table.DataTable(
    id="params", editable=True, style_table={"overflowX": "auto"},
    columns=[{"name": "capteur", "id": "capteur", "editable": False},
             {"name": "nom", "id": "nom", "editable": False},
             {"name": "unité", "id": "unite", "editable": False}] +
            [{"name": n, "id": i, "type": "numeric"} for n, i in
             (("seuil min", "seuil_min"), ("seuil max", "seuil_max"),
              ("variation max", "variation_max"), ("silence (s)", "silence_s"))],
    data=[{"capteur": sid, "nom": m["nom"], "unite": m["unite"],
           **{f: m[f] for f in PARAM_FIELDS}} for sid, m in SENSORS.items()],
    style_cell={"fontFamily": "Inter, Roboto, Arial, sans-serif", "fontSize": 13, "padding": "6px 10px"},
    style_header={"backgroundColor": "#F4F6FA", "fontWeight": "600"},
    style_data_conditional=[{"if": {"column_editable": True}, "backgroundColor": "#F0F7FF"}])

panel_report = html.Div(id="panel-report", className="panel", children=[
    html.H2("Rapport automatisé par e-mail"),
    html.P("Aperçu du rapport (état à la position du rejeu), envoyé avec le journal CSV en pièce jointe."),
    html.Pre(id="report-preview", className="preview"),
    html.Div(className="form-grid", children=[
        field("Destinataire(s) (séparés par une virgule)", dcc.Input(id="r-to", type="text", className="input")),
        field("Adresse d'envoi", dcc.Input(id="r-email", type="email", className="input")),
        field("Mot de passe (d'application)", dcc.Input(id="r-pass", type="password", className="input")),
        field("Serveur SMTP", dcc.Input(id="r-smtp", type="text", className="input", value="smtp.gmail.com")),
        field("Port SMTP", dcc.Input(id="r-port", type="number", className="input", value=587))]),
    html.Div(className="row", children=[html.Button("Envoyer le rapport", id="btn-send", className="btn")]),
    dcc.Loading(html.Div(id="send-status")),
    html.P("Envoi planifié sans interface : voir rapport_auto.py (README).", className="muted"),
])

app.layout = html.Div(className="page", children=[
    dcc.Interval(id="tick", interval=400, disabled=True),
    dcc.Download(id="download"),
    html.Div(className="header", children=[
        html.Div([html.H1("Surveillance des données IoT"),
                  html.P("5 capteurs · rejeu de 300 mesures · alertes · rapports e-mail")]),
        html.Button("Exporter le journal (CSV)", id="btn-export", className="btn")]),
    html.Div(className="replay", children=[
        html.Button("Rejouer", id="btn-replay", className="btn"),
        html.Button("Pause / Reprendre", id="btn-pause", className="btn ghost"),
        dcc.Dropdown(id="speed", clearable=False, value=3, style={"width": "190px"},
                     options=[{"label": "Vitesse lente", "value": 1}, {"label": "Vitesse normale", "value": 3},
                              {"label": "Vitesse rapide", "value": 10}, {"label": "Très rapide", "value": 30}]),
        html.Div(className="grow", children=[
            dcc.Slider(id="pos", min=0, max=N, step=1, value=N, marks={0: "0", N: str(N)},
                       tooltip={"placement": "bottom"})]),
        html.Div(id="clock", className="clock")]),
    html.Details(className="params", children=[
        html.Summary("Paramètres de détection (configurables)"),
        html.P("Cellules bleues modifiables. Une cellule vide désactive le contrôle correspondant.", className="muted"),
        params_table,
        html.Div(className="form-grid", children=[
            field("Taille de fenêtre (mesures)", dcc.Input(id="win", type="number", min=1, max=100, step=1,
                                                           value=DEFAULT_WINDOW, className="input", debounce=True)),
            field("Mesure hors ordre temporel", dcc.Dropdown(
                id="ordre", clearable=False, value="réordonner",
                options=[{"label": "Conserver et réordonner", "value": "réordonner"},
                         {"label": "Rejeter", "value": "rejeter"}])),
            field("Silence", dcc.Checklist(
                id="abs-sig", value=[], className="check",
                options=[{"label": " Une donnée absente compte comme signal (anti-silence)", "value": "oui"}]))]),
    ]),
    html.Div(className="filters", children=[
        html.Div(className="filter", children=[
            html.Label("Capteur affiché"),
            dcc.Dropdown(id="sensor", clearable=False, value="TEMP-01",
                         options=[{"label": f"{k} — {m['nom']}", "value": k} for k, m in SENSORS.items()])])]),
    dcc.Tabs(id="tabs", value="monitor", colors={"border": "#E2E8F0", "primary": "#1677FF", "background": "#F4F6FA"},
             children=[dcc.Tab(label="Surveillance", value="monitor"),
                       dcc.Tab(label="Qualité des données (Ex. 1)", value="quality"),
                       dcc.Tab(label="Fenêtres (Ex. 2)", value="windows"),
                       dcc.Tab(label="Alertes (Ex. 3-4)", value="alerts"),
                       dcc.Tab(label="Comparaison (Ex. 4)", value="compare"),
                       dcc.Tab(label="Rapport e-mail", value="report")]),
    dcc.Loading(html.Div(id="tab-content", className="content")),
    panel_report,
])

CTX_INPUTS = [Input("pos", "value"), Input("params", "data"), Input("win", "value"),
              Input("ordre", "value"), Input("abs-sig", "value")]
CTX_STATES = [State("pos", "value"), State("params", "data"), State("win", "value"),
              State("ordre", "value"), State("abs-sig", "value")]


# ---------------------------------------------------------------- Callbacks
@app.callback(Output("pos", "value"), Output("tick", "disabled"),
              Input("btn-replay", "n_clicks"), Input("btn-pause", "n_clicks"), Input("tick", "n_intervals"),
              State("pos", "value"), State("tick", "disabled"), State("speed", "value"),
              prevent_initial_call=True)
def control_replay(n_replay, n_pause, n_tick, pos, disabled, speed):
    trig = ctx.triggered_id
    if trig == "btn-replay":          # repart de zéro et rejoue
        return 0, False
    if trig == "btn-pause":
        return no_update, not disabled
    new = min(int(pos or 0) + int(speed or 1), N)
    return new, new >= N              # s'arrête à la fin du jeu de données


@app.callback(Output("clock", "children"), *CTX_INPUTS)
def clock(pos, rows, win, ordre, abs_sig):
    res, _ = compute(pos, rows, win, ordre, abs_sig)
    return f"Mesure {res.n}/{N} · horloge : {fmt_ts(res.now)}"


@app.callback(Output("tab-content", "style"), Output("panel-report", "style"), Input("tabs", "value"))
def toggle(tab):
    show, hide = {"display": "block"}, {"display": "none"}
    return (hide, show) if tab == "report" else (show, hide)


@app.callback(Output("tab-content", "children"), Input("tabs", "value"), Input("sensor", "value"), *CTX_INPUTS)
def render_tab(tab, sensor, pos, rows, win, ordre, abs_sig):
    if tab not in TABS:
        return no_update
    res, params = compute(pos, rows, win, ordre, abs_sig)
    if res.clean.empty:
        return html.Div("Aucune mesure reçue pour l'instant : cliquez sur « Rejouer » ou déplacez le curseur.",
                        className="empty")
    if tab == "quality":
        return tab_quality(res, params, sensor, ordre or "réordonner")
    if tab == "windows":
        return tab_windows(res, params, sensor, max(int(win or DEFAULT_WINDOW), 1))
    return TABS[tab](res, params, sensor)


@app.callback(Output("report-preview", "children"), *CTX_INPUTS)
def preview(pos, rows, win, ordre, abs_sig):
    res, _ = compute(pos, rows, win, ordre, abs_sig)
    if res.clean.empty:
        return "Aucune mesure reçue pour l'instant."
    return build_report(res)["text"]


@app.callback(Output("download", "data"), Input("btn-export", "n_clicks"), *CTX_STATES, prevent_initial_call=True)
def export_journal(n_clicks, pos, rows, win, ordre, abs_sig):
    res, _ = compute(pos, rows, win, ordre, abs_sig)
    return dcc.send_string(journal_csv(res.journal) if len(res.journal) else "\ufeff", "journal_alertes.csv")


@app.callback(Output("send-status", "children"), Input("btn-send", "n_clicks"),
              State("r-to", "value"), State("r-email", "value"), State("r-pass", "value"),
              State("r-smtp", "value"), State("r-port", "value"), *CTX_STATES,
              prevent_initial_call=True, running=[(Output("btn-send", "disabled"), True, False)])
def send(n_clicks, to, email, pwd, smtp_host, port, pos, rows, win, ordre, abs_sig):
    missing = [n for n, v in (("destinataire", to), ("adresse d'envoi", email),
                              ("mot de passe", pwd), ("serveur SMTP", smtp_host)) if not (v or "").strip()]
    if missing:
        return status("Champs manquants : " + ", ".join(missing) + ".", False)
    res, _ = compute(pos, rows, win, ordre, abs_sig)
    if res.clean.empty:
        return status("Aucune mesure à rapporter : lancez d'abord le rejeu.", False)
    try:
        send_report({"email": email.strip(), "password": pwd, "smtp": smtp_host.strip(),
                     "smtp_port": port or 587}, to, build_report(res))
    except Exception as e:
        return status(friendly(e), False)
    return status(f"Rapport envoyé à {to}.", True)


if __name__ == "__main__":
    run = app.run if hasattr(app, "run") else app.run_server  # compat. Dash 2.x / 3.x
    run(debug=True)
