"""
Défi — Détection de fraude financière.

Vous devez implémenter la fonction `detect_fraud`.
La fonction `load_transactions` vous est FOURNIE (ne la modifiez pas).
"""

import csv
from collections import Counter
from datetime import datetime
from statistics import median

SUSPICIOUS_THRESHOLD = 0.85
GEO_MAX_HOURS = 6.0
OK_REASON = "Transaction conforme au profil du client"
CRITICAL_FIELDS = ("transaction_id", "user_id", "amount", "country")


def load_transactions(path):
    """Lit un fichier CSV de transactions et renvoie une liste de dicts."""
    transactions = []
    with open(path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            transactions.append(_clean_row(row))
    return transactions


def _clean_row(row):
    def get(key):
        v = row.get(key)
        return v.strip() if isinstance(v, str) and v.strip() != "" else None

    amount_raw = get("amount")
    try:
        amount = float(amount_raw) if amount_raw is not None else None
    except ValueError:
        amount = None

    card_raw = get("card_present")
    if card_raw is None:
        card_present = None
    else:
        card_present = card_raw.lower() in ("true", "1", "yes", "oui")

    return {
        "transaction_id": get("transaction_id"),
        "timestamp": get("timestamp"),
        "user_id": get("user_id"),
        "amount": amount,
        "currency": get("currency"),
        "merchant": get("merchant"),
        "country": get("country"),
        "card_present": card_present,
    }


def _parse_timestamp(ts):
    if not ts:
        return None
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except (ValueError, TypeError):
        return None


def _missing_fields(tx):
    missing = []
    for field in CRITICAL_FIELDS:
        if tx.get(field) is None:
            missing.append(field)
    return missing


def _positive_amounts(transactions):
    return [
        tx["amount"]
        for tx in transactions
        if tx.get("amount") is not None and tx["amount"] > 0
    ]


def _amount_threshold(amounts):
    if not amounts:
        return None
    med = median(amounts)
    if len(amounts) >= 4:
        sorted_amounts = sorted(amounts)
        q1 = sorted_amounts[len(sorted_amounts) // 4]
        q3 = sorted_amounts[(3 * len(sorted_amounts)) // 4]
        spread = max(q3 - q1, med * 0.25)
    else:
        spread = med * 0.5
    return max(med * 8, med + spread * 4, 250.0)


def _prior_history(transactions, user_id, current_ts, current_id):
    history = []
    for tx in transactions:
        if tx.get("user_id") != user_id:
            continue
        if current_id and tx.get("transaction_id") == current_id:
            continue
        tx_ts = _parse_timestamp(tx.get("timestamp"))
        if current_ts is not None:
            if tx_ts is None or tx_ts >= current_ts:
                continue
        history.append(tx)
    return history


def _score_amount(tx, history):
    amount = tx.get("amount")
    if amount is None or amount <= 0:
        return None

    amounts = _positive_amounts(history)
    threshold = _amount_threshold(amounts)
    if threshold is None or amount <= threshold:
        return None
    return (0.9, "Montant très supérieur à l'habitude du client")


def _score_geography(tx, transactions):
    user_id = tx.get("user_id")
    country = tx.get("country")
    ts = _parse_timestamp(tx.get("timestamp"))
    if not user_id or not country or ts is None:
        return None

    for other in transactions:
        if other.get("user_id") != user_id:
            continue
        if other.get("transaction_id") == tx.get("transaction_id"):
            continue
        other_country = other.get("country")
        other_ts = _parse_timestamp(other.get("timestamp"))
        if not other_country or other_ts is None or other_country == country:
            continue
        hours = abs((ts - other_ts).total_seconds()) / 3600
        if hours <= GEO_MAX_HOURS:
            return (0.88, "Deux pays différents en trop peu de temps")
    return None


def _score_frequency(tx, history):
    ts = _parse_timestamp(tx.get("timestamp"))
    if ts is None:
        return None

    recent = 0
    for other in history + [tx]:
        other_ts = _parse_timestamp(other.get("timestamp"))
        if other_ts is None:
            continue
        if abs((ts - other_ts).total_seconds()) / 3600 <= 1.0:
            recent += 1
    if recent >= 6:
        return (0.87, "Fréquence de transactions anormalement élevée")
    return None


def _score_context(tx, history):
    amount = tx.get("amount")
    if amount is None or amount <= 0 or tx.get("card_present") is not False:
        return None

    amounts = _positive_amounts(history)
    threshold = _amount_threshold(amounts)
    if threshold is None or amount <= threshold * 0.4:
        return None

    ts = _parse_timestamp(tx.get("timestamp"))
    if ts is None or 5 <= ts.hour < 23:
        return None
    return (0.86, "Paiement à distance, montant élevé, horaire inhabituel")


def detect_fraud(transactions):
    """Analyse une liste de transactions et renvoie un verdict pour chacune.

    Retour : list[dict] avec transaction_id, fraud_score (0-1),
    is_suspicious (bool), reason (str) — un résultat par transaction, même ordre.
    """
    if not transactions:
        return []

    duplicate_ids = {
        tid for tid, count in Counter(tx.get("transaction_id") for tx in transactions).items()
        if tid and count > 1
    }

    results = []
    for tx in transactions:
        signals = []
        tid = tx.get("transaction_id")

        if tid in duplicate_ids:
            signals.append((0.95, "Identifiant de transaction dupliqué"))

        amount = tx.get("amount")
        if amount is not None and amount <= 0:
            signals.append((0.9, "Montant nul ou négatif"))

        missing = _missing_fields(tx)
        if missing:
            signals.append(
                (0.85, f"Champs obligatoires manquants: {', '.join(missing)}")
            )

        user_id = tx.get("user_id")
        current_ts = _parse_timestamp(tx.get("timestamp"))
        history = (
            _prior_history(transactions, user_id, current_ts, tid) if user_id else []
        )

        for scorer in (_score_amount,):
            hit = scorer(tx, history)
            if hit:
                signals.append(hit)

        geo = _score_geography(tx, transactions)
        if geo:
            signals.append(geo)

        freq = _score_frequency(tx, history)
        if freq:
            signals.append(freq)

        context = _score_context(tx, history)
        if context:
            signals.append(context)

        if signals:
            fraud_score, reason = max(signals, key=lambda item: item[0])
        else:
            fraud_score, reason = 0.0, OK_REASON

        fraud_score = round(min(1.0, max(0.0, fraud_score)), 2)
        results.append(
            {
                "transaction_id": tid,
                "fraud_score": fraud_score,
                "is_suspicious": fraud_score >= SUSPICIOUS_THRESHOLD,
                "reason": reason,
            }
        )

    return results
