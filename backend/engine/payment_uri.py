"""Parse UPI payment intents without contacting payment providers."""
import math
from urllib.parse import parse_qs, urlsplit
import re

def parse_payment_uri(value: str):
    raw = (value or "").strip()
    if not raw.lower().startswith("upi://"):
        return {"status": "unsupported", "signals": ["payment_uri_unsupported"]}
    try:
        parts = urlsplit(raw)
        if parts.netloc.lower() != "pay":
            return {"status": "unsupported", "signals": ["payment_uri_unsupported"]}
        query = {k.lower(): v[0] for k, v in parse_qs(parts.query, keep_blank_values=True).items()}
        vpa = query.get("pa", "")
        amount = query.get("am")
        if vpa and not re.fullmatch(r"[A-Za-z0-9._-]{2,256}@[A-Za-z0-9.-]{2,64}", vpa):
            return {"status": "suspicious", "signals": ["payment_uri_invalid_vpa"], "upi_id": vpa}
        try: amount = float(amount) if amount else None
        except ValueError: return {"status": "suspicious", "signals": ["payment_uri_invalid_amount"]}
        if amount is not None and (not math.isfinite(amount) or amount <= 0):
            return {"status": "suspicious", "signals": ["payment_uri_invalid_amount"]}
        if not vpa:
            return {"status": "unverified", "signals": [], "amount": amount, "context": query.get("tn") or query.get("tr")}
        return {"status": "inspected", "signals": [], "payee": query.get("pn"), "upi_id": vpa,
                "amount": amount, "context": query.get("tn") or query.get("tr"), "currency": query.get("cu", "INR")}
    except Exception:
        return {"status": "unsupported", "signals": ["payment_uri_unsupported"]}

def analyze_qr_payload(value: str):
    payload = (value or "").strip()
    if not payload:
        return {"status": "unsupported", "signals": ["qr_empty"]}
    if payload.lower().startswith("upi://"):
        result = parse_payment_uri(payload)
        return {**result, "type": "upi"}
    from backend.engine.url_analysis import analyze_url, extract_urls
    urls = extract_urls(payload)
    if payload.lower().startswith(("http://", "https://", "www.")) or urls:
        parsed = analyze_url(urls[0] if urls else payload)
        return {**parsed, "type": "url"}
    return {"status": "unverified", "signals": [], "type": "unsupported_payload"}
