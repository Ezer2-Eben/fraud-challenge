"""
Interface Streamlit — Hackathon INTELO2026.

Le jury lancera :  streamlit run app.py
"""

from pathlib import Path

import pandas as pd
import streamlit as st

from fraud_detection import detect_fraud, load_transactions

SAMPLE_CSV = Path(__file__).parent / "data" / "sample_transactions.csv"


def _risk_label(score: float) -> str:
    if score >= 0.85:
        return "Élevé"
    if score >= 0.5:
        return "Modéré"
    return "Faible"


def _risk_color(score: float) -> str:
    if score >= 0.85:
        return "#dc3545"
    if score >= 0.5:
        return "#fd7e14"
    return "#28a745"


def render_interface(transactions: list[dict], results: list[dict]) -> None:
    tx_by_id = {tx["transaction_id"]: tx for tx in transactions}
    alerts = [r for r in results if r["is_suspicious"]]
    clean = len(results) - len(alerts)

    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Transactions analysées", len(results))
    col2.metric("Alertes fraude", len(alerts))
    col3.metric("Transactions conformes", clean)
    col4.metric(
        "Taux d'alerte",
        f"{(len(alerts) / len(results) * 100):.0f} %" if results else "0 %",
    )

    st.divider()

    left, right = st.columns([1, 1])

    with left:
        st.subheader("Résultats")
        show = st.radio(
            "Afficher",
            ["Toutes", "Suspectes uniquement", "Conformes uniquement"],
            horizontal=True,
        )
        user_filter = st.selectbox(
            "Filtrer par client",
            ["Tous"] + sorted({tx.get("user_id") for tx in transactions if tx.get("user_id")}),
        )

        rows = []
        for result in results:
            if show == "Suspectes uniquement" and not result["is_suspicious"]:
                continue
            if show == "Conformes uniquement" and result["is_suspicious"]:
                continue
            tx = tx_by_id.get(result["transaction_id"], {})
            if user_filter != "Tous" and tx.get("user_id") != user_filter:
                continue
            rows.append(
                {
                    "ID": result["transaction_id"],
                    "Client": tx.get("user_id"),
                    "Montant": tx.get("amount"),
                    "Devise": tx.get("currency"),
                    "Pays": tx.get("country"),
                    "Score": result["fraud_score"],
                    "Risque": _risk_label(result["fraud_score"]),
                    "Suspecte": "Oui" if result["is_suspicious"] else "Non",
                    "Motif": result["reason"],
                }
            )

        if rows:
            st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
        else:
            st.info("Aucune transaction ne correspond aux filtres.")

    with right:
        st.subheader("Comprendre une alerte")
        suspicious = [r for r in results if r["is_suspicious"]]
        if not suspicious:
            st.success("Aucune transaction suspecte détectée sur ce lot.")
            return

        selected_id = st.selectbox(
            "Choisir une transaction suspecte",
            [r["transaction_id"] for r in suspicious],
        )
        result = next(r for r in results if r["transaction_id"] == selected_id)
        tx = tx_by_id.get(selected_id, {})

        st.markdown(
            f"<div style='padding:1rem;border-radius:8px;background:{_risk_color(result['fraud_score'])}22;"
            f"border-left:4px solid {_risk_color(result['fraud_score'])}'>"
            f"<strong>Score de risque : {result['fraud_score']}</strong><br>"
            f"{result['reason']}</div>",
            unsafe_allow_html=True,
        )

        st.markdown("**Détails de la transaction**")
        st.write(
            {
                "Client": tx.get("user_id"),
                "Montant": f"{tx.get('amount')} {tx.get('currency') or ''}".strip(),
                "Commerçant": tx.get("merchant"),
                "Pays": tx.get("country"),
                "Date": tx.get("timestamp"),
                "Carte présente": tx.get("card_present"),
            }
        )

        same_user = [
            t for t in transactions if t.get("user_id") == tx.get("user_id")
        ]
        if len(same_user) > 1:
            st.markdown("**Historique du client**")
            history_rows = [
                {
                    "ID": t["transaction_id"],
                    "Date": t.get("timestamp"),
                    "Montant": t.get("amount"),
                    "Pays": t.get("country"),
                }
                for t in same_user
            ]
            st.dataframe(pd.DataFrame(history_rows), use_container_width=True, hide_index=True)


def main() -> None:
    st.set_page_config(
        page_title="Détection de fraude — Hackathon INTELO2026",
        page_icon="🛡️",
        layout="wide",
    )

    st.title("Détection de fraude financière")
    st.caption(
        "Analyse des transactions en temps réel · comparaison au profil client · "
        "signalement des anomalies"
    )

    with st.sidebar:
        st.header("Données")
        use_sample = st.toggle("Utiliser le fichier d'exemple", value=True)
        transactions: list[dict] = []

        if use_sample:
            transactions = load_transactions(str(SAMPLE_CSV))
            st.success(f"{len(transactions)} transactions chargées")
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
            "**Comment ça marche ?**\n\n"
            "1. Chaque transaction est comparée à l'historique du client.\n"
            "2. Des signaux de risque sont calculés (montant, géographie, fréquence…).\n"
            "3. Un score et un verdict explicite sont produits."
        )

    if not transactions:
        st.info("Chargez des transactions dans la barre latérale, puis lancez l'analyse.")
        return

    if st.button("Analyser les transactions", type="primary", use_container_width=True):
        try:
            results = detect_fraud(transactions)
        except NotImplementedError:
            st.error("Implémentez d'abord `detect_fraud` dans `fraud_detection.py`.")
            return
        except Exception as exc:
            st.error(f"Erreur lors de l'analyse : {exc}")
            return

        render_interface(transactions, results)


if __name__ == "__main__":
    main()
