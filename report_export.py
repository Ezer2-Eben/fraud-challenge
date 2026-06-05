"""Génération de rapports exportables (Excel, PDF, CSV, JSON, HTML)."""

from __future__ import annotations

import io
import json
import unicodedata
from datetime import datetime, timezone

import pandas as pd
from fpdf import FPDF


def _to_bytes(data: bytes | bytearray) -> bytes:
    return bytes(data)


def _pdf_safe(text) -> str:
    normalized = unicodedata.normalize("NFKD", str(text or ""))
    return normalized.encode("ascii", "ignore").decode("ascii")


def _risk_label(score: float) -> str:
    if score >= 0.85:
        return "Critique"
    if score >= 0.5:
        return "Surveiller"
    return "Normal"


def _recommendation(reason: str) -> str:
    r = reason.lower()
    if "montant" in r and ("supérieur" in r or "négatif" in r or "nul" in r):
        return "Contacter le client et geler temporairement la carte"
    if "pays" in r:
        return "Verifier la localisation et bloquer jusqu'a confirmation"
    if "manquants" in r:
        return "Revue manuelle — donnees incompletes"
    if "dupliqué" in r:
        return "Rejeter le doublon et auditer le terminal"
    if "fréquence" in r:
        return "Limiter le debit carte et activer l'authentification renforcee"
    if "horaire" in r or "distance" in r:
        return "Demander une validation 3D Secure"
    return "Revue manuelle par un analyste fraude"


def build_report_rows(transactions: list[dict], results: list[dict]) -> list[dict]:
    tx_by_id = {tx["transaction_id"]: tx for tx in transactions}
    rows = []
    for result in results:
        tx = tx_by_id.get(result["transaction_id"], {})
        rows.append(
            {
                "transaction_id": result["transaction_id"],
                "client": tx.get("user_id"),
                "date": tx.get("timestamp"),
                "montant": tx.get("amount"),
                "devise": tx.get("currency"),
                "commercant": tx.get("merchant"),
                "pays": tx.get("country"),
                "carte_presente": tx.get("card_present"),
                "score_fraude": result["fraud_score"],
                "niveau_risque": _risk_label(result["fraud_score"]),
                "suspecte": "Oui" if result["is_suspicious"] else "Non",
                "motif": result["reason"],
                "action_recommandee": _recommendation(result["reason"]),
            }
        )
    return rows


def build_summary(transactions: list[dict], results: list[dict]) -> dict:
    alerts = [r for r in results if r["is_suspicious"]]
    return {
        "titre": "Sentinel Fraude — Rapport d'analyse",
        "genere_le": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "transactions_analysees": len(results),
        "alertes": len(alerts),
        "transactions_conformes": len(results) - len(alerts),
        "taux_alerte_pct": round(len(alerts) / len(results) * 100, 1) if results else 0,
        "score_max": max((r["fraud_score"] for r in results), default=0),
        "clients_concernes": len(
            {
                transactions[i].get("user_id")
                for i, r in enumerate(results)
                if r["is_suspicious"] and i < len(transactions)
            }
        ),
    }


def export_csv(transactions: list[dict], results: list[dict]) -> bytes:
    df = pd.DataFrame(build_report_rows(transactions, results))
    return df.to_csv(index=False).encode("utf-8-sig")


def export_json(transactions: list[dict], results: list[dict]) -> bytes:
    payload = {
        "synthese": build_summary(transactions, results),
        "transactions": build_report_rows(transactions, results),
    }
    return json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")


def export_excel(transactions: list[dict], results: list[dict]) -> bytes:
    buffer = io.BytesIO()
    summary = build_summary(transactions, results)
    df_all = pd.DataFrame(build_report_rows(transactions, results))
    df_alerts = df_all[df_all["suspecte"] == "Oui"]
    df_summary = pd.DataFrame(
        [{"Indicateur": k, "Valeur": v} for k, v in summary.items()]
    )

    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        df_summary.to_excel(writer, sheet_name="Synthese", index=False)
        df_all.to_excel(writer, sheet_name="Toutes transactions", index=False)
        df_alerts.to_excel(writer, sheet_name="Alertes", index=False)

    return buffer.getvalue()


def export_pdf(transactions: list[dict], results: list[dict]) -> bytes:
    summary = build_summary(transactions, results)
    rows = build_report_rows(transactions, results)

    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 16)
    pdf.cell(0, 10, "Sentinel Fraude - Rapport d'analyse", ln=True)
    pdf.set_font("Helvetica", "", 10)
    pdf.cell(0, 6, f"Genere le : {summary['genere_le']}", ln=True)
    pdf.ln(4)

    pdf.set_font("Helvetica", "B", 12)
    pdf.cell(0, 8, "Synthese", ln=True)
    pdf.set_font("Helvetica", "", 10)
    for key, label in [
        ("transactions_analysees", "Transactions analysees"),
        ("alertes", "Alertes detectees"),
        ("transactions_conformes", "Transactions conformes"),
        ("taux_alerte_pct", "Taux d'alerte (%)"),
        ("score_max", "Score maximum"),
        ("clients_concernes", "Clients avec alerte"),
    ]:
        pdf.cell(0, 6, f"  - {label} : {summary[key]}", ln=True)

    pdf.ln(4)
    pdf.set_font("Helvetica", "B", 12)
    pdf.cell(0, 8, "Detail des transactions", ln=True)

    col_widths = [22, 14, 16, 18, 12, 12, 40]
    headers = ["ID", "Client", "Montant", "Pays", "Score", "Alerte", "Motif"]
    pdf.set_font("Helvetica", "B", 8)
    for w, h in zip(col_widths, headers):
        pdf.cell(w, 7, h, border=1)
    pdf.ln()

    pdf.set_font("Helvetica", "", 7)
    for row in rows:
        values = [
            str(row["transaction_id"])[:12],
            str(row["client"] or "")[:8],
            str(row["montant"] or "")[:10],
            str(row["pays"] or "")[:8],
            str(row["score_fraude"]),
            row["suspecte"],
            _pdf_safe(row["motif"])[:35],
        ]
        for w, val in zip(col_widths, values):
            pdf.cell(w, 6, _pdf_safe(val), border=1)
        pdf.ln()

    return _to_bytes(pdf.output())


def export_alert_dossier_pdf(
    transactions: list[dict], results: list[dict], transaction_id: str
) -> bytes | None:
    tx_by_id = {tx["transaction_id"]: tx for tx in transactions}
    res_by_id = {r["transaction_id"]: r for r in results}
    tx = tx_by_id.get(transaction_id)
    result = res_by_id.get(transaction_id)
    if not tx or not result:
        return None

    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 15)
    pdf.cell(0, 10, f"Dossier enqueteur - {transaction_id}", ln=True)
    pdf.set_font("Helvetica", "", 11)
    pdf.cell(
        0,
        7,
        f"Score : {result['fraud_score']}  |  Statut : {_risk_label(result['fraud_score'])}",
        ln=True,
    )
    pdf.ln(3)
    pdf.set_font("Helvetica", "B", 11)
    pdf.cell(0, 7, "Motif", ln=True)
    pdf.set_font("Helvetica", "", 10)
    pdf.multi_cell(0, 6, _pdf_safe(result["reason"]))
    pdf.ln(2)
    pdf.set_font("Helvetica", "B", 11)
    pdf.cell(0, 7, "Action recommandee", ln=True)
    pdf.set_font("Helvetica", "", 10)
    pdf.multi_cell(0, 6, _pdf_safe(_recommendation(result["reason"])))
    pdf.ln(2)
    pdf.set_font("Helvetica", "B", 11)
    pdf.cell(0, 7, "Fiche transaction", ln=True)
    pdf.set_font("Helvetica", "", 10)
    for label, value in [
        ("Client", tx.get("user_id")),
        ("Montant", f"{tx.get('amount')} {tx.get('currency') or ''}".strip()),
        ("Commercant", tx.get("merchant")),
        ("Pays", tx.get("country")),
        ("Date", tx.get("timestamp")),
        ("Carte presente", tx.get("card_present")),
    ]:
        pdf.cell(0, 6, f"  {label} : {value}", ln=True)

    user_txs = [t for t in transactions if t.get("user_id") == tx.get("user_id")]
    if len(user_txs) > 1:
        pdf.ln(2)
        pdf.set_font("Helvetica", "B", 11)
        pdf.cell(0, 7, "Historique client", ln=True)
        pdf.set_font("Helvetica", "", 9)
        for t in user_txs:
            pdf.cell(
                0,
                5,
                f"  {t.get('transaction_id')} | {t.get('timestamp')} | {t.get('amount')} | {t.get('country')}",
                ln=True,
            )

    return _to_bytes(pdf.output())


def export_html(transactions: list[dict], results: list[dict]) -> bytes:
    summary = build_summary(transactions, results)
    rows = build_report_rows(transactions, results)
    alert_rows = [r for r in rows if r["suspecte"] == "Oui"]

    def table_html(data: list[dict]) -> str:
        if not data:
            return "<p>Aucune donnee.</p>"
        cols = list(data[0].keys())
        head = "".join(f"<th>{c}</th>" for c in cols)
        body = ""
        for row in data:
            cells = "".join(f"<td>{row[c]}</td>" for c in cols)
            body += f"<tr>{cells}</tr>"
        return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"

    doc = f"""<!DOCTYPE html>
<html lang="fr">
<head>
  <meta charset="utf-8"/>
  <title>Sentinel Fraude — Rapport</title>
  <style>
    body {{ font-family: 'Segoe UI', sans-serif; margin: 2rem; color: #1e293b; }}
    h1 {{ color: #0ea5a4; }}
    .kpi {{ display: flex; gap: 1rem; flex-wrap: wrap; margin: 1rem 0; }}
    .kpi div {{ background: #f1f5f9; padding: 1rem 1.4rem; border-radius: 10px; min-width: 140px; }}
    .kpi strong {{ display: block; font-size: 1.4rem; color: #0369a1; }}
    table {{ border-collapse: collapse; width: 100%; margin-top: 1rem; font-size: 0.85rem; }}
    th, td {{ border: 1px solid #cbd5e1; padding: 0.45rem 0.6rem; text-align: left; }}
    th {{ background: #0ea5a4; color: white; }}
    tr:nth-child(even) {{ background: #f8fafc; }}
    .alert {{ color: #dc2626; font-weight: 600; }}
    @media print {{ body {{ margin: 1cm; }} }}
  </style>
</head>
<body>
  <h1>Sentinel Fraude — Rapport d'analyse</h1>
  <p>Genere le {summary['genere_le']}</p>
  <div class="kpi">
    <div><strong>{summary['transactions_analysees']}</strong>Transactions</div>
    <div><strong>{summary['alertes']}</strong>Alertes</div>
    <div><strong>{summary['taux_alerte_pct']}%</strong>Taux d'alerte</div>
    <div><strong>{summary['score_max']}</strong>Score max</div>
  </div>
  <h2>Alertes detectees</h2>
  {table_html(alert_rows)}
  <h2>Journal complet</h2>
  {table_html(rows)}
  <p><em>Imprimez cette page (Ctrl+P) pour obtenir un PDF.</em></p>
</body>
</html>"""
    return doc.encode("utf-8")
