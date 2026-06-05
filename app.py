"""
Interface Streamlit — Hackathon INTELO2026.
Sentinel Fraude : cockpit d'investigation (sans IA générative).
"""

from __future__ import annotations

import html
import json
from datetime import datetime
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

from fraud_detection import detect_fraud, load_transactions
from report_export import (
    build_summary,
    export_alert_dossier_pdf,
    export_csv,
    export_excel,
    export_html,
    export_json,
    export_pdf,
)

SAMPLE_CSV = Path(__file__).parent / "data" / "sample_transactions.csv"
AUTHOR = "ODAH Koffi Ebenezer"


def _inject_theme() -> None:
    st.markdown(
        """
        <style>
          @import url('https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;600;700&family=JetBrains+Mono:wght@500&display=swap');
          .stApp { background: linear-gradient(165deg, #0b1220 0%, #111827 45%, #0f172a 100%); }
          h1, h2, h3, h4, p, label, span { font-family: 'DM Sans', sans-serif !important; }
          .sentinel-hero {
            background: linear-gradient(120deg, #0ea5a4 0%, #0369a1 100%);
            border-radius: 16px; padding: 1.4rem 1.6rem; margin-bottom: 1rem;
            box-shadow: 0 12px 40px rgba(14, 165, 164, 0.25);
          }
          .sentinel-hero h1 { color: #fff; margin: 0; font-size: 1.9rem; font-weight: 700; }
          .sentinel-hero p { color: #e0f2fe; margin: 0.35rem 0 0; font-size: 0.95rem; }
          .badge-live {
            display: inline-block; background: #fef3c7; color: #92400e;
            font-size: 0.72rem; font-weight: 700; padding: 0.2rem 0.55rem;
            border-radius: 999px; margin-left: 0.5rem; vertical-align: middle;
          }
          .case-card {
            background: #1e293b; border: 1px solid #334155; border-radius: 14px;
            padding: 1.2rem 1.4rem; margin: 0.5rem 0;
          }
          .case-card.alert { border-left: 5px solid #f43f5e; }
          .case-card.ok { border-left: 5px solid #10b981; }
          .chat-user {
            background: #1d4ed8; color: white; padding: 0.65rem 0.9rem;
            border-radius: 12px 12px 4px 12px; margin: 0.4rem 0; max-width: 85%;
          }
          .chat-bot {
            background: #334155; color: #f1f5f9; padding: 0.65rem 0.9rem;
            border-radius: 12px 12px 12px 4px; margin: 0.4rem 0; max-width: 90%;
            border: 1px solid #475569;
          }
          .mono { font-family: 'JetBrains Mono', monospace !important; font-size: 0.85rem; }
          div[data-testid="stMetric"] {
            background: #1e293b; border: 1px solid #334155; border-radius: 12px;
            padding: 0.6rem 0.8rem;
          }
        </style>
        """,
        unsafe_allow_html=True,
    )


def _risk_label(score: float) -> str:
    if score >= 0.85:
        return "Critique"
    if score >= 0.5:
        return "Surveiller"
    return "Normal"


def _risk_color(score: float) -> str:
    if score >= 0.85:
        return "#f43f5e"
    if score >= 0.5:
        return "#f59e0b"
    return "#10b981"


def _parse_ts(ts: str | None) -> datetime | None:
    if not ts:
        return None
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError:
        return None


def _build_context(transactions: list[dict], results: list[dict]) -> dict:
    tx_by_id = {tx["transaction_id"]: tx for tx in transactions}
    res_by_id = {r["transaction_id"]: r for r in results}
    alerts = [r for r in results if r["is_suspicious"]]
    users = sorted({tx.get("user_id") for tx in transactions if tx.get("user_id")})
    return {
        "tx_by_id": tx_by_id,
        "res_by_id": res_by_id,
        "alerts": alerts,
        "users": users,
    }


def _voice_reader(text: str, button_label: str = "Ecouter l'explication") -> None:
    safe = json.dumps(text)
    components.html(
        f"""
        <div style="font-family: DM Sans, sans-serif;">
          <button id="speakBtn" style="
            background:#0ea5a4;color:white;border:none;padding:10px 16px;
            border-radius:10px;cursor:pointer;font-weight:600;font-size:14px;">
            🔊 {button_label}
          </button>
          <span id="status" style="margin-left:10px;color:#64748b;font-size:13px;"></span>
          <script>
            const msg = {safe};
            document.getElementById('speakBtn').onclick = () => {{
              const u = new SpeechSynthesisUtterance(msg);
              u.lang = 'fr-FR';
              u.rate = 0.95;
              speechSynthesis.cancel();
              speechSynthesis.speak(u);
              document.getElementById('status').textContent = 'Lecture en cours…';
              u.onend = () => document.getElementById('status').textContent = '';
            }};
          </script>
        </div>
        """,
        height=60,
    )


def _plain_summary(tx: dict, result: dict) -> str:
    amount = tx.get("amount")
    currency = tx.get("currency") or ""
    merchant = tx.get("merchant") or "commerçant inconnu"
    country = tx.get("country") or "pays non renseigné"
    verdict = "suspecte" if result["is_suspicious"] else "conforme"
    return (
        f"Transaction {result['transaction_id']} du client {tx.get('user_id')}. "
        f"Montant {amount} {currency} chez {merchant}, en {country}. "
        f"Score {result['fraud_score']}, statut {verdict}. "
        f"Motif : {result['reason']}."
    )


def _assistant_answer(
    question: str,
    transactions: list[dict],
    results: list[dict],
    focus_id: str | None,
) -> str:
    ctx = _build_context(transactions, results)
    q = question.lower().strip()
    alerts = ctx["alerts"]

    if not q:
        return "Posez une question ou utilisez un raccourci ci-dessous."

    if any(w in q for w in ("bonjour", "salut", "hello")):
        return (
            f"Bonjour, je suis l'assistant Sentinel — aide à la décision, "
            f"100 % basé sur vos règles métier (aucune IA générative). "
            f"J'ai analysé {len(results)} transactions et relevé {len(alerts)} alerte(s)."
        )

    if any(w in q for w in ("combien", "nombre", "total", "alertes")):
        rate = (len(alerts) / len(results) * 100) if results else 0
        return (
            f"Sur ce lot : {len(results)} transactions, {len(alerts)} alerte(s), "
            f"soit {rate:.0f} % du flux signalé."
        )

    if "client" in q and focus_id:
        tx = ctx["tx_by_id"].get(focus_id, {})
        uid = tx.get("user_id")
        user_txs = [t for t in transactions if t.get("user_id") == uid]
        user_alerts = [
            r for r in results
            if ctx["tx_by_id"].get(r["transaction_id"], {}).get("user_id") == uid
            and r["is_suspicious"]
        ]
        return (
            f"Le client {uid} a {len(user_txs)} transaction(s) dont {len(user_alerts)} alerte(s). "
            f"Consultez l'onglet Parcours client pour voir sa chronologie."
        )

    if focus_id and any(w in q for w in ("pourquoi", "motif", "raison", "explique")):
        tx = ctx["tx_by_id"].get(focus_id, {})
        result = ctx["res_by_id"].get(focus_id, {})
        if not result.get("is_suspicious"):
            return (
                f"{focus_id} n'est pas signalée : {result.get('reason', 'conforme')}. "
                "Aucune action immédiate requise."
            )
        reco = _recommendation(result["reason"])
        return (
            f"Alerte sur {focus_id} : {result['reason']}. "
            f"Score {result['fraud_score']} (seuil 0,85). "
            f"Recommandation : {reco}"
        )

    if any(w in q for w in ("recommand", "faire", "action", "bloquer")):
        if not focus_id:
            return "Sélectionnez d'abord une transaction dans le Mode enquêteur."
        result = ctx["res_by_id"].get(focus_id, {})
        return f"Pour {focus_id} : {_recommendation(result.get('reason', ''))}"

    if "pays" in q or "géo" in q or "geo" in q or "voyage" in q:
        geo_alerts = [
            r for r in alerts if "pays" in r["reason"].lower()
        ]
        if not geo_alerts:
            return "Aucune incohérence géographique détectée sur ce lot."
        ids = ", ".join(r["transaction_id"] for r in geo_alerts)
        return (
            f"Incohérence géographique sur : {ids}. "
            "Deux pays éloignés en très peu de temps — déplacement physiquement improbable."
        )

    if "montant" in q or "somme" in q:
        amt_alerts = [r for r in alerts if "montant" in r["reason"].lower()]
        if not amt_alerts:
            return "Aucune anomalie de montant détectée."
        ids = ", ".join(r["transaction_id"] for r in amt_alerts)
        return f"Montants anormaux repérés sur : {ids}. Comparaison à l'historique du client."

    if focus_id:
        tx = ctx["tx_by_id"].get(focus_id, {})
        result = ctx["res_by_id"].get(focus_id, {})
        return _plain_summary(tx, result)

    return (
        "Je peux répondre sur : le nombre d'alertes, les motifs, les clients, "
        "la géographie, les montants ou les actions recommandées. "
        "Essayez « Pourquoi cette alerte ? » ou « Que faire ? »."
    )


def _recommendation(reason: str) -> str:
    r = reason.lower()
    if "montant" in r and ("supérieur" in r or "négatif" in r or "nul" in r):
        return "Contacter le client sous 15 min et geler temporairement la carte."
    if "pays" in r:
        return "Vérifier la localisation du titulaire et bloquer jusqu'à confirmation."
    if "manquants" in r:
        return "Mettre en file de revue manuelle — données incomplètes."
    if "dupliqué" in r:
        return "Rejeter le doublon et auditer le terminal de paiement."
    if "fréquence" in r:
        return "Limiter le débit carte et activer l'authentification renforcée."
    if "horaire" in r or "distance" in r:
        return "Demander une validation 3D Secure avant d'accepter."
    return "Revue manuelle par un analyste fraude."


def _render_hero() -> None:
    st.markdown(
        f"""
        <div class="sentinel-hero">
          <h1>Sentinel Fraude
            <span class="badge-live">LIVE</span>
          </h1>
          <p>Cockpit d'investigation · règles métier explicables · par {AUTHOR}</p>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _render_kpis(results: list[dict]) -> None:
    alerts = [r for r in results if r["is_suspicious"]]
    clean = len(results) - len(alerts)
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Flux analysé", len(results))
    c2.metric("Dossiers ouverts", len(alerts), delta=f"-{clean} OK" if clean else None)
    c3.metric("Taux de risque", f"{len(alerts) / len(results) * 100:.0f} %" if results else "0 %")
    max_score = max((r["fraud_score"] for r in results), default=0)
    c4.metric("Pic de score", f"{max_score:.2f}")


def _render_charts(transactions: list[dict], results: list[dict]) -> None:
    df = pd.DataFrame(
        [
            {
                "transaction_id": r["transaction_id"],
                "score": r["fraud_score"],
                "statut": "Alerte" if r["is_suspicious"] else "OK",
                "client": transactions[i].get("user_id") if i < len(transactions) else "",
            }
            for i, r in enumerate(results)
        ]
    )
    left, right = st.columns(2)
    with left:
        st.markdown("**Répartition des scores**")
        chart = (
            alt.Chart(df)
            .mark_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4)
            .encode(
                x=alt.X("transaction_id:N", title="Transaction"),
                y=alt.Y("score:Q", title="Score", scale=alt.Scale(domain=[0, 1])),
                color=alt.Color(
                    "statut:N",
                    scale=alt.Scale(domain=["OK", "Alerte"], range=["#10b981", "#f43f5e"]),
                ),
                tooltip=["transaction_id", "score", "statut", "client"],
            )
            .properties(height=260)
        )
        st.altair_chart(chart, width="stretch")
    with right:
        st.markdown("**Alertes par client**")
        alert_df = df[df["statut"] == "Alerte"]
        if alert_df.empty:
            st.info("Aucune alerte — flux sain.")
        else:
            pie = (
                alt.Chart(alert_df)
                .mark_arc(innerRadius=50)
                .encode(
                    theta="count()",
                    color=alt.Color("client:N", title="Client"),
                    tooltip=["client", "count()"],
                )
                .properties(height=260)
            )
            st.altair_chart(pie, width="stretch")


def _render_investigator(
    transactions: list[dict],
    results: list[dict],
    ctx: dict,
) -> None:
    st.markdown("### Mode enquêteur")
    st.caption("Parcourez chaque dossier comme un analyste fraude — une alerte à la fois.")

    focus_list = ctx["alerts"] if ctx["alerts"] else results
    if "case_idx" not in st.session_state:
        st.session_state.case_idx = 0
    st.session_state.case_idx = min(st.session_state.case_idx, len(focus_list) - 1)

    nav1, nav2, nav3 = st.columns([1, 2, 1])
    with nav1:
        if st.button("← Dossier précédent", width="stretch") and st.session_state.case_idx > 0:
            st.session_state.case_idx -= 1
    with nav2:
        st.markdown(
            f"<p style='text-align:center;margin:0.4rem 0;'>"
            f"Dossier <b>{st.session_state.case_idx + 1}</b> / {len(focus_list)}</p>",
            unsafe_allow_html=True,
        )
    with nav3:
        if (
            st.button("Dossier suivant →", width="stretch")
            and st.session_state.case_idx < len(focus_list) - 1
        ):
            st.session_state.case_idx += 1

    result = focus_list[st.session_state.case_idx]
    tx = ctx["tx_by_id"].get(result["transaction_id"], {})
    st.session_state.focus_id = result["transaction_id"]

    css_class = "alert" if result["is_suspicious"] else "ok"
    color = _risk_color(result["fraud_score"])
    st.markdown(
        f"""
        <div class="case-card {css_class}">
          <div style="display:flex;justify-content:space-between;align-items:center;">
            <span class="mono">{html.escape(result['transaction_id'])}</span>
            <span style="color:{color};font-weight:700;">{_risk_label(result['fraud_score'])}</span>
          </div>
          <h3 style="margin:0.6rem 0 0.3rem;color:#f8fafc;">
            {html.escape(result['reason'])}
          </h3>
          <p style="color:#94a3b8;margin:0;">Score {result['fraud_score']} · Client {html.escape(str(tx.get('user_id')))}</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    d1, d2 = st.columns(2)
    with d1:
        st.markdown("**Fiche transaction**")
        st.json(
            {
                "Montant": f"{tx.get('amount')} {tx.get('currency') or ''}".strip(),
                "Commerçant": tx.get("merchant"),
                "Pays": tx.get("country"),
                "Date": tx.get("timestamp"),
                "Carte présente": tx.get("card_present"),
            }
        )
    with d2:
        st.markdown("**Action recommandée**")
        st.warning(_recommendation(result["reason"]))
        summary = _plain_summary(tx, result)
        _voice_reader(summary)
        st.caption("Assistance vocale via le navigateur (Web Speech API, sans cloud).")

        dossier_pdf = export_alert_dossier_pdf(
            transactions, results, result["transaction_id"]
        )
        if dossier_pdf:
            st.download_button(
                "Telecharger ce dossier (PDF)",
                data=dossier_pdf,
                file_name=f"dossier_{result['transaction_id']}.pdf",
                mime="application/pdf",
                width="stretch",
            )


def _render_assistant(transactions: list[dict], results: list[dict]) -> None:
    st.markdown("### Assistant Sentinel")
    st.caption(
        "Assistant à base de règles — réponses construites à partir de vos résultats, "
        "pas de modèle génératif externe."
    )

    focus_id = st.session_state.get("focus_id")
    if focus_id:
        st.info(f"Contexte actif : transaction **{focus_id}** (depuis le mode enquêteur)")

    if "chat_log" not in st.session_state:
        st.session_state.chat_log = [
            ("bot", "Bonjour. Je suis Sentinel, votre copilote fraude. Que souhaitez-vous savoir ?")
        ]

    for role, msg in st.session_state.chat_log[-8:]:
        css = "chat-user" if role == "user" else "chat-bot"
        label = "Vous" if role == "user" else "Sentinel"
        st.markdown(
            f"<div class='{css}'><b>{label}</b><br>{html.escape(msg)}</div>",
            unsafe_allow_html=True,
        )

    shortcuts = st.columns(4)
    prompts = [
        "Combien d'alertes ?",
        "Pourquoi cette alerte ?",
        "Que recommandez-vous ?",
        "Problème géographique ?",
    ]
    for col, prompt in zip(shortcuts, prompts):
        with col:
            if st.button(prompt, width="stretch"):
                answer = _assistant_answer(prompt, transactions, results, focus_id)
                st.session_state.chat_log.append(("user", prompt))
                st.session_state.chat_log.append(("bot", answer))
                st.rerun()

    question = st.chat_input("Votre question…")
    if question:
        answer = _assistant_answer(question, transactions, results, focus_id)
        st.session_state.chat_log.append(("user", question))
        st.session_state.chat_log.append(("bot", answer))
        st.rerun()


def _render_journey(transactions: list[dict], results: list[dict], ctx: dict) -> None:
    st.markdown("### Parcours client")
    user = st.selectbox("Client à inspecter", ctx["users"])
    user_txs = [t for t in transactions if t.get("user_id") == user]
    user_txs_sorted = sorted(
        user_txs,
        key=lambda t: _parse_ts(t.get("timestamp")) or datetime.min,
    )

    timeline_rows = []
    for tx in user_txs_sorted:
        res = ctx["res_by_id"].get(tx["transaction_id"], {})
        timeline_rows.append(
            {
                "Date": tx.get("timestamp") or "—",
                "Montant": tx.get("amount"),
                "Pays": tx.get("country") or "?",
                "Commerçant": tx.get("merchant"),
                "Score": res.get("fraud_score", 0),
                "Alerte": "⚠" if res.get("is_suspicious") else "✓",
            }
        )
    st.dataframe(pd.DataFrame(timeline_rows), width="stretch", hide_index=True)

    amounts = [
        {"t": _parse_ts(t.get("timestamp")), "amount": t.get("amount") or 0, "id": t["transaction_id"]}
        for t in user_txs_sorted
        if t.get("amount") is not None
    ]
    if len(amounts) >= 2:
        st.markdown("**Courbe des montants**")
        adf = pd.DataFrame(amounts)
        line = (
            alt.Chart(adf)
            .mark_line(point=True, color="#0ea5a4")
            .encode(
                x=alt.X("t:T", title="Date"),
                y=alt.Y("amount:Q", title="Montant"),
                tooltip=["id", "amount", "t"],
            )
            .properties(height=220)
        )
        st.altair_chart(line, width="stretch")

    st.markdown("**Trajet géographique**")
    countries = [t.get("country") or "?" for t in user_txs_sorted]
    path = " → ".join(countries)
    st.markdown(f"<p class='mono' style='font-size:1.1rem;color:#38bdf8;'>{html.escape(path)}</p>", unsafe_allow_html=True)


def _render_exports(transactions: list[dict], results: list[dict]) -> None:
    st.markdown("### Rapports & exports")
    st.caption(
        "Telechargez l'analyse complete pour archivage, partage avec la banque ou impression."
    )

    summary = build_summary(transactions, results)
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Transactions", summary["transactions_analysees"])
    c2.metric("Alertes", summary["alertes"])
    c3.metric("Taux d'alerte", f"{summary['taux_alerte_pct']} %")
    c4.metric("Score max", summary["score_max"])

    st.markdown("**Formats disponibles**")
    col1, col2, col3 = st.columns(3)
    stamp = datetime.now().strftime("%Y%m%d_%H%M")

    with col1:
        st.download_button(
            "Excel (.xlsx)",
            data=export_excel(transactions, results),
            file_name=f"sentinel_fraude_{stamp}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            width="stretch",
            help="3 onglets : Synthese, Toutes transactions, Alertes",
        )
        st.download_button(
            "CSV",
            data=export_csv(transactions, results),
            file_name=f"sentinel_fraude_{stamp}.csv",
            mime="text/csv",
            width="stretch",
        )

    with col2:
        st.download_button(
            "PDF",
            data=export_pdf(transactions, results),
            file_name=f"sentinel_fraude_{stamp}.pdf",
            mime="application/pdf",
            width="stretch",
            help="Rapport synthese + tableau des transactions",
        )
        st.download_button(
            "JSON",
            data=export_json(transactions, results),
            file_name=f"sentinel_fraude_{stamp}.json",
            mime="application/json",
            width="stretch",
            help="Format machine pour integration API",
        )

    with col3:
        st.download_button(
            "HTML (imprimable)",
            data=export_html(transactions, results),
            file_name=f"sentinel_fraude_{stamp}.html",
            mime="text/html",
            width="stretch",
            help="Ouvrez dans le navigateur puis Ctrl+P pour PDF",
        )

    st.info(
        "Astuce : dans le **Mode enqueteur**, telechargez aussi un **dossier PDF** "
        "par alerte (une transaction a la fois)."
    )


def _render_sidebar_exports(transactions: list[dict], results: list[dict]) -> None:
    st.markdown("#### Exports rapides")
    stamp = datetime.now().strftime("%Y%m%d_%H%M")
    st.download_button(
        "Excel",
        data=export_excel(transactions, results),
        file_name=f"sentinel_fraude_{stamp}.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        width="stretch",
    )
    st.download_button(
        "PDF",
        data=export_pdf(transactions, results),
        file_name=f"sentinel_fraude_{stamp}.pdf",
        mime="application/pdf",
        width="stretch",
    )


def _data_key(transactions: list[dict]) -> tuple:
    return tuple(tx.get("transaction_id") for tx in transactions)


def _run_analysis(transactions: list[dict]) -> None:
    results = detect_fraud(transactions)
    st.session_state.transactions = transactions
    st.session_state.results = results
    st.session_state.data_key = _data_key(transactions)
    st.session_state.case_idx = 0
    st.session_state.chat_log = [
        (
            "bot",
            f"Analyse terminée : {sum(1 for r in results if r['is_suspicious'])} alerte(s) détectée(s).",
        )
    ]


def render_interface(transactions: list[dict], results: list[dict]) -> None:
    ctx = _build_context(transactions, results)
    _render_kpis(results)

    tab1, tab2, tab3, tab4, tab5 = st.tabs(
        [
            "Tableau de bord",
            "Mode enquêteur",
            "Assistant Sentinel",
            "Parcours client",
            "Rapports & exports",
        ]
    )

    with tab1:
        _render_charts(transactions, results)
        st.markdown("**Journal complet**")
        rows = []
        for r in results:
            tx = ctx["tx_by_id"].get(r["transaction_id"], {})
            rows.append(
                {
                    "ID": r["transaction_id"],
                    "Client": tx.get("user_id"),
                    "Montant": tx.get("amount"),
                    "Pays": tx.get("country"),
                    "Score": r["fraud_score"],
                    "Alerte": "Oui" if r["is_suspicious"] else "Non",
                    "Motif": r["reason"],
                }
            )
        st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)

    with tab2:
        _render_investigator(transactions, results, ctx)

    with tab3:
        _render_assistant(transactions, results)

    with tab4:
        _render_journey(transactions, results, ctx)

    with tab5:
        _render_exports(transactions, results)


def main() -> None:
    st.set_page_config(
        page_title="Sentinel Fraude — INTELO2026",
        page_icon="🛡️",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    _inject_theme()
    _render_hero()

    with st.sidebar:
        st.markdown("#### Centre de contrôle")
        use_sample = st.toggle("Fichier d'exemple", value=True)
        transactions: list[dict] = []

        if use_sample:
            transactions = load_transactions(str(SAMPLE_CSV))
            st.success(f"{len(transactions)} transactions prêtes")
        else:
            uploaded = st.file_uploader("Importer un CSV", type=["csv"])
            if uploaded:
                tmp = Path(".streamlit_upload.csv")
                tmp.write_bytes(uploaded.getvalue())
                transactions = load_transactions(str(tmp))
                tmp.unlink(missing_ok=True)
                st.success(f"{len(transactions)} transactions importées")

        st.divider()
        st.markdown(
            "**3 piliers de Sentinel**\n\n"
            "1. **Enquêteur** — dossier par dossier\n"
            "2. **Assistant** — réponses basées sur vos règles\n"
            "3. **Voix** — lecture des alertes (navigateur)"
        )
        st.caption(f"Réalisé par {AUTHOR}")

        if st.session_state.get("results"):
            st.divider()
            _render_sidebar_exports(
                st.session_state.transactions, st.session_state.results
            )

    if not transactions:
        st.info("Chargez un fichier CSV dans la barre latérale.")
        return

    current_key = _data_key(transactions)
    if st.session_state.get("data_key") not in (None, current_key):
        st.session_state.results = None
        st.session_state.data_key = None

    if not st.session_state.get("results"):
        if st.button("Lancer l'analyse anti-fraude", type="primary", width="stretch"):
            try:
                _run_analysis(transactions)
            except NotImplementedError:
                st.error("Implémentez `detect_fraud` dans fraud_detection.py.")
                return
            except Exception as exc:
                st.error(f"Erreur : {exc}")
                return
    else:
        render_interface(st.session_state.transactions, st.session_state.results)


if __name__ == "__main__":
    main()
