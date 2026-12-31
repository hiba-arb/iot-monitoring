"""
Surveillance et analyse des données IoT (Dash + Plotly + Pandas)
Lancer :  python app.py   puis ouvrir http://127.0.0.1:8050

Les mesures arrivent en continu côté serveur (flux partagé) ; l'interface ne met à jour que les
valeurs, tableaux et graphiques. Les e-mails d'alerte partent automatiquement aux utilisateurs concernés.
Comptes de démonstration : voir README.md
"""
import os
import socket
from pathlib import Path

from dash import Dash, Input, Output, State, ctx, dcc, html, no_update
from dash.exceptions import PreventUpdate

import auth
import charts as ch
import layout as ui
import pipeline as pl
import views as vw
from alerts import journal_csv
from config import SENSORS
from notifier import Notifier
from settings import SettingsStore, params_from_rows
from stream import LiveStream

BASE = Path(__file__).parent
DATA_PATH = Path(os.getenv("MESURES_CSV", BASE / "data" / "mesures.csv"))
if not DATA_PATH.exists():
    import generator
    generator.main()

RAW = pl.load_raw(DATA_PATH)
USERS = auth.UserStore()
SETTINGS = SettingsStore()
NOTIFIER = Notifier(USERS)
STREAM = LiveStream(RAW, SETTINGS, NOTIFIER)

app = Dash(__name__, title="Surveillance IoT")
server = app.server
app.layout = ui.build_layout()


# ---------------------------------------------------------------- Aides
def status(msg, ok=True):
    return html.Div(msg, className="status " + ("ok" if ok else "err"))


def need_user(token):
    user = USERS.get_session(token)
    if not user:
        raise PreventUpdate
    return user


def need_admin(token):
    user = need_user(token)
    if user["role"] != "admin":
        raise PreventUpdate
    return user


def kpi_outputs(ids):
    return [o for i in ids for o in (Output(i, "className"), Output(i + "-v", "children"))]


def K(value, warn=False):
    return ["kpi warn" if warn else "kpi", str(value)]


def flat(*groups):
    return [x for g in groups for x in g]


# ---------------------------------------------------------------- Connexion / session
@app.callback(Output("session", "data"), Output("lg-msg", "children"), Output("lg-pass", "value"),
              Input("btn-login", "n_clicks"), Input("lg-pass", "n_submit"),
              State("lg-user", "value"), State("lg-pass", "value"), prevent_initial_call=True)
def login(n_click, n_submit, username, password):
    user, err = USERS.authenticate(username, password)
    if not user:
        return no_update, status(err, False), ""
    return USERS.create_session(user["username"]), "", ""


@app.callback(Output("rg-msg", "children"), Input("btn-register", "n_clicks"),
              State("rg-user", "value"), State("rg-email", "value"), State("rg-pass", "value"),
              prevent_initial_call=True)
def register(n, username, email, password):
    ok, msg = USERS.register(username, email, password)
    return status(msg, ok)


@app.callback(Output("session", "data", allow_duplicate=True), Input("btn-logout", "n_clicks"),
              State("session", "data"), prevent_initial_call=True)
def logout(n, token):
    USERS.end_session(token)
    return None


@app.callback(Output("login-view", "style"), Output("main-view", "style"), Output("user-label", "children"),
              Output("ctl-admin", "style"), Output("tabs", "children"), Output("tabs", "value"),
              Input("session", "data"))
def gate(token):
    user = USERS.get_session(token)
    if not user:
        return {"display": "flex"}, {"display": "none"}, "", {"display": "none"}, [], "monitor"
    admin = user["role"] == "admin"
    label = f"{user['nom']} · {'administrateur' if admin else 'utilisateur'}"
    return ({"display": "none"}, {"display": "block"}, label,
            {"display": "flex"} if admin else {"display": "none"}, ui.tabs_for(user["role"]), "monitor")


@app.callback(Output("snap", "data"), Output("session", "data", allow_duplicate=True),
              Input("tick", "n_intervals"), State("snap", "data"), State("session", "data"),
              prevent_initial_call=True)
def tick(n, snap, token):
    """Toutes les secondes : ne signale un changement que si le flux a réellement évolué."""
    if not token:
        return no_update, no_update
    if not USERS.get_session(token):
        return no_update, None            # session expirée -> retour à la page de connexion
    new = {"v": STREAM.snapshot().version, "n": NOTIFIER.version}
    return (no_update if snap == new else new), no_update


@app.callback(Output("panel-monitor", "style"), Output("panel-quality", "style"), Output("panel-windows", "style"),
              Output("panel-alerts", "style"), Output("panel-compare", "style"), Output("panel-admin", "style"),
              Input("tabs", "value"))
def toggle_panels(tab):
    return tuple({"display": "block"} if tab == t else {"display": "none"}
                 for t in ("monitor", "quality", "windows", "alerts", "compare", "admin"))


# ---------------------------------------------------------------- Contrôle du flux (administrateur)
@app.callback(Output("ctl-ack", "data"), Input("btn-replay", "n_clicks"), Input("btn-pause", "n_clicks"),
              Input("speed", "value"), State("session", "data"), prevent_initial_call=True)
def control(n_replay, n_pause, speed, token):
    need_admin(token)
    t = ctx.triggered_id
    if t == "btn-replay":
        STREAM.reset()
    elif t == "btn-pause":
        STREAM.toggle()
    elif t == "speed":
        STREAM.set_speed(speed)
    return no_update


@app.callback(Output("clock", "children"), Output("progress-bar", "style"), Output("btn-pause", "children"),
              Input("snap", "data"), Input("session", "data"))
def clock(snap, token):
    need_user(token)
    s = STREAM.snapshot()
    text = f"Mesures reçues {s.pos}/{STREAM.N}"
    if not s.res.clean.empty:
        text += f" · horloge {vw.fmt_ts(s.res.now)}"
    label = "Terminé" if s.pos >= STREAM.N else ("Pause" if s.running else "Reprendre")
    return text, {"width": f"{s.pos / STREAM.N * 100:.1f}%"}, label


# ---------------------------------------------------------------- Panneaux de données (mise à jour des valeurs seulement)
MON_OUT = (kpi_outputs(ui.MON_KPIS)
           + [o for sid in SENSORS for o in (Output(f"sc-{sid}", "className"), Output(f"sc-{sid}-v", "children"),
                                             Output(f"sc-{sid}-s", "children"), Output(f"sc-{sid}-b", "children"))]
           + [Output("m-detail-title", "children"), Output("fig-detail", "figure"), Output("tbl-active", "data")])


@app.callback(*MON_OUT, Input("snap", "data"), Input("tabs", "value"), Input("sensor-m", "value"),
              Input("session", "data"))
def update_monitor(snap, tab, sensor, token):
    if tab != "monitor":
        raise PreventUpdate
    need_user(token)
    s = STREAM.snapshot()
    res, params = s.res, s.settings["params"]
    kept = int(res.validated["kept"].sum()) if len(res.validated) else 0
    active = res.journal[res.journal["statut"] == "en cours"]
    kpis = flat(K(f"{res.n} / {STREAM.N}"), K(kept), K(res.n - kept, res.n - kept > 0),
                K(len(active), len(active) > 0), K(len(res.journal)))
    cards = []
    for r in pl.sensor_states(res).itertuples():
        if "silence" in r.alertes:
            cls, badge = "scard silent", "SILENCE"
        elif r.alertes:
            cls, badge = "scard alert", "ALERTE : " + ", ".join(r.alertes)
        else:
            cls, badge = "scard ok", "OK"
        cards += [cls, vw.fmt_num(r.derniere_valeur, r.unite),
                  f"dernier signal {vw.fmt_ts(r.dernier_signal)}", badge]
    fig = ch.sensor_detail(res, sensor, params) if len(res.clean) else ch.empty_fig("En attente de mesures…")
    return kpis + cards + [f"{sensor} — {SENSORS[sensor]['nom']}", fig, vw.journal_rows(active)]


QUAL_OUT = (kpi_outputs(ui.Q_KPIS) + [Output("tbl-controls", "data")]
            + [o for k in vw.ANOMALY_KEYS for o in (Output(f"anom-card-{k}", "style"), Output(f"anom-title-{k}", "children"),
                                                   Output(f"anom-tbl-{k}", "data"))])


@app.callback(*QUAL_OUT, Input("snap", "data"), Input("tabs", "value"), Input("session", "data"))
def update_quality(snap, tab, token):
    if tab != "quality":
        raise PreventUpdate
    need_user(token)
    s = STREAM.snapshot()
    v = s.res.validated
    kept = int(v["kept"].sum()) if len(v) else 0
    kpis = flat(K(len(v)), K(kept), K(len(v) - kept, len(v) - kept > 0),
                K(int((v["kept"] & v["absent"]).sum()) if len(v) else 0),
                K(int((v["kept"] & (v["value"] == 0)).sum()) if len(v) else 0))
    groups = vw.anomaly_groups(v)
    cards = []
    for k in vw.ANOMALY_KEYS:
        rows = groups[k]
        cards += [{"display": "block"} if rows else {"display": "none"},
                  f"{ui.ANOMALY_TITLES[k]} — {len(rows)} anomalie(s)", rows]
    return kpis + [vw.control_rows(v, s.settings["ordre"])] + cards


@app.callback(Output("w-title", "children"), Output("fig-windows", "figure"), Output("tbl-windows", "data"),
              Input("snap", "data"), Input("tabs", "value"), Input("sensor-w", "value"), Input("session", "data"))
def update_windows(snap, tab, sensor, token):
    if tab != "windows":
        raise PreventUpdate
    need_user(token)
    res = STREAM.snapshot().res
    fig = ch.windows_chart(res, sensor) if len(res.clean) else ch.empty_fig("En attente de mesures…")
    return (f"{sensor} — moyenne et étendue min–max par fenêtre", fig,
            vw.window_rows(res.windows[res.windows["capteur"] == sensor]))


ALERT_OUT = kpi_outputs(ui.A_KPIS) + [Output("tbl-journal", "data"), Output("tbl-params-ro", "data")]


@app.callback(*ALERT_OUT, Input("snap", "data"), Input("tabs", "value"), Input("session", "data"))
def update_alerts(snap, tab, token):
    if tab != "alerts":
        raise PreventUpdate
    need_user(token)
    s = STREAM.snapshot()
    j = s.res.journal
    n = lambda t: int((j["type"] == t).sum())  # noqa: E731
    opened = int((j["statut"] == "en cours").sum())
    return flat(K(len(j)), K(n("seuil")), K(n("variation")), K(n("silence")), K(opened, opened > 0)) + [
        vw.journal_rows(j), vw.params_ro_rows(s.settings["params"])]


@app.callback(Output("fig-cmp-trend", "figure"), Output("fig-cmp-alerts", "figure"),
              Input("snap", "data"), Input("tabs", "value"), Input("cmp-sensors", "value"), Input("session", "data"))
def update_compare(snap, tab, sensors, token):
    if tab != "compare":
        raise PreventUpdate
    need_user(token)
    res = STREAM.snapshot().res
    return ch.compare_trend(res, sensors), ch.compare_alerts(res, sensors)


@app.callback(Output("download", "data"), Input("btn-export", "n_clicks"), State("session", "data"),
              prevent_initial_call=True)
def export_journal(n, token):
    need_user(token)
    j = STREAM.snapshot().res.journal
    return dcc.send_string(journal_csv(j) if len(j) else "\ufeff", "journal_alertes.csv")


# ---------------------------------------------------------------- Administration
@app.callback(Output("adm-params", "data"), Output("adm-win", "value"), Output("adm-ordre", "value"),
              Output("adm-abs", "value"), Output("adm-notif-rec", "value"),
              Output("adm-smtp-email", "value"), Output("adm-smtp-server", "value"), Output("adm-smtp-port", "value"),
              Output("tbl-users", "data"), Output("adm-user", "options"),
              Input("tabs", "value"), Input("session", "data"))
def admin_fill(tab, token):
    if tab != "admin":
        raise PreventUpdate
    need_admin(token)
    cfg, smtp = SETTINGS.get(), NOTIFIER.smtp() or {}
    users = USERS.list_users()
    return (vw.params_edit_rows(cfg["params"]), cfg["window"], cfg["ordre"],
            ["oui"] if cfg["abs_sig"] else [], ["oui"] if cfg["notify_recovery"] else [],
            smtp.get("email", ""), smtp.get("smtp", ""), smtp.get("smtp_port", 587),
            vw.users_rows(users), [{"label": f"{u['username']} ({u['statut']})", "value": u["username"]} for u in users])


@app.callback(Output("adm-settings-msg", "children"), Input("btn-save-settings", "n_clicks"),
              State("adm-params", "data"), State("adm-win", "value"), State("adm-ordre", "value"),
              State("adm-abs", "value"), State("adm-notif-rec", "value"), State("session", "data"),
              prevent_initial_call=True)
def save_settings(n, rows, win, ordre, abs_sig, notif_rec, token):
    need_admin(token)
    SETTINGS.update(params=params_from_rows(rows, SETTINGS.get()["params"]), window=win or 10, ordre=ordre,
                    abs_sig=bool(abs_sig), notify_recovery=bool(notif_rec))
    return status("Paramètres enregistrés et appliqués à tous les utilisateurs.", True)


@app.callback(Output("adm-email", "value"), Output("adm-sensors", "value"), Output("adm-user-info", "children"),
              Output("adm-newpass", "value"),
              Input("adm-user", "value"), State("session", "data"))
def user_select(username, token):
    need_admin(token)
    u = USERS.get_user(username) if username else None
    if not u:
        return "", [], "", ""
    return u["email"], u["alert_sensors"], f"Rôle : {u['role']} · Statut : {u['statut']}", ""


@app.callback(Output("adm-user-msg", "children"), Output("tbl-users", "data", allow_duplicate=True),
              Output("adm-user", "options", allow_duplicate=True), Output("adm-user", "value"),
              Input("btn-user-save", "n_clicks"), Input("btn-user-accept", "n_clicks"),
              Input("btn-user-refuse", "n_clicks"), Input("btn-user-delete", "n_clicks"),
              State("adm-user", "value"), State("adm-email", "value"), State("adm-sensors", "value"),
              State("adm-newpass", "value"), State("session", "data"), prevent_initial_call=True)
def user_actions(n1, n2, n3, n4, username, email, sensors, newpass, token):
    need_admin(token)
    if not username:
        return status("Choisissez d'abord un utilisateur.", False), no_update, no_update, no_update
    t = ctx.triggered_id
    if t == "btn-user-save":
        ok, msg = USERS.update_user(username, email=email or "", alert_sensors=sensors or [], password=newpass or None)
    elif t == "btn-user-accept":
        ok, msg = USERS.set_status(username, "accepté")
    elif t == "btn-user-refuse":
        ok, msg = USERS.set_status(username, "refusé")
    else:
        ok, msg = USERS.delete_user(username)
    users = USERS.list_users()
    return (status(msg, ok), vw.users_rows(users),
            [{"label": f"{u['username']} ({u['statut']})", "value": u["username"]} for u in users],
            None if (t == "btn-user-delete" and ok) else no_update)


@app.callback(Output("adm-smtp-msg", "children"), Input("btn-smtp-save", "n_clicks"), Input("btn-smtp-test", "n_clicks"),
              State("adm-smtp-email", "value"), State("adm-smtp-pass", "value"), State("adm-smtp-server", "value"),
              State("adm-smtp-port", "value"), State("adm-test-to", "value"), State("session", "data"),
              prevent_initial_call=True)
def smtp_actions(n1, n2, email, pwd, server_, port, test_to, token):
    need_admin(token)
    if ctx.triggered_id == "btn-smtp-save":
        if not (email or "").strip() or not (server_ or "").strip():
            return status("Renseignez l'adresse d'envoi et le serveur SMTP.", False)
        NOTIFIER.set_smtp(email, pwd, server_, port)
        return status("Paramètres SMTP enregistrés (conservés en mémoire tant que le serveur tourne).", True)
    if not (test_to or "").strip():
        return status("Indiquez l'adresse du destinataire du test.", False)
    ok, msg = NOTIFIER.send_test(test_to.strip())
    return status(msg, ok)


@app.callback(Output("tbl-notif", "data"), Output("adm-smtp-state", "children"),
              Output("tbl-users", "data", allow_duplicate=True),
              Output("adm-user", "options", allow_duplicate=True),
              Input("snap", "data"), Input("tabs", "value"), Input("session", "data"),
              State("adm-user", "options"), prevent_initial_call=True)
def admin_live(snap, tab, token, current_options):
    """Historique des envois et demandes d'accès : se met à jour seul."""
    if tab != "admin":
        raise PreventUpdate
    need_admin(token)
    cfg = NOTIFIER.smtp()
    state = (f"Envoi automatique actif (compte {cfg['email']})." if NOTIFIER.configured()
             else "Envoi automatique inactif : renseignez le SMTP ci-dessous (ou les variables d'environnement).")
    users = USERS.list_users()
    options = [{"label": f"{u['username']} ({u['statut']})", "value": u["username"]} for u in users]
    return (vw.notif_rows(NOTIFIER.log_rows()), state, vw.users_rows(users),
            no_update if options == current_options else options)


def free_port(start=8050, tries=20):
    """Premier port sur lequel personne n'écoute (évite de retomber sur une ancienne instance)."""
    for port in range(start, start + tries):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.settimeout(0.3)
            if sock.connect_ex(("127.0.0.1", port)) != 0:
                return port
    raise RuntimeError(f"Aucun port libre entre {start} et {start + tries - 1}")


if __name__ == "__main__":
    STREAM.start()                  # les mesures arrivent en continu, côté serveur
    port = free_port()
    if port != 8050:
        print("\n>>> ATTENTION : le port 8050 est déjà utilisé (une ancienne version tourne encore).")
    print(f">>> Cette version est disponible sur  http://127.0.0.1:{port}\n")
    run = app.run if hasattr(app, "run") else app.run_server  # compat. Dash 2.x / 3.x
    run(debug=True, use_reloader=False, port=port)  # use_reloader=False : un seul flux, pas d'e-mails en double