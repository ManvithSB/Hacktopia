"""Local URL extraction and structural analysis; no reputation lookups."""
import ipaddress
import re
from urllib.parse import urlsplit, urlunsplit

URL_RE = re.compile(r"(?i)(?:(?:https?://|www\.)[^\s<>\"']+|\b[a-z0-9][a-z0-9.-]*\.[a-z]{2,}(?:/[^\s<>\"']*)?)")
SHORTENERS = {"bit.ly", "t.co", "tinyurl.com", "goo.gl", "ow.ly", "is.gd", "buff.ly", "cutt.ly", "rb.gy"}
BRANDS = {"google", "paypal", "amazon", "microsoft", "apple", "sbi", "hdfc", "icici", "phonepe", "paytm", "npci"}

def extract_urls(text: str):
    return list(dict.fromkeys(m.group(0).rstrip(".,;:!?)]}>") for m in URL_RE.finditer(text or "")))

def normalize_url(value: str):
    raw = (value or "").strip().rstrip(".,;:!?)]}>")
    if raw.lower().startswith("www."):
        raw = "https://" + raw
    if "://" not in raw:
        raw = "https://" + raw
    try:
        parts = urlsplit(raw)
        host = (parts.hostname or "").rstrip(".").encode("idna").decode("ascii").lower()
        if not host or parts.username or parts.password:
            return None
        port = f":{parts.port}" if parts.port else ""
        netloc = host + port
        path = parts.path or "/"
        return urlunsplit((parts.scheme.lower(), netloc, path, parts.query, ""))
    except (ValueError, UnicodeError):
        return None

def analyze_url(value: str):
    normalized = normalize_url(value)
    if not normalized:
        return {"status": "unsupported", "normalized_url": None, "signals": ["url_unparseable"]}
    parts = urlsplit(normalized); host = parts.hostname or ""; labels = host.split("."); signals = []
    try:
        ipaddress.ip_address(host); signals.append("url_ip_address")
    except ValueError:
        pass
    if host in SHORTENERS: signals.append("url_shortener")
    if parts.scheme != "https": signals.append("url_no_https")
    if any(brand in labels[:-1] for brand in BRANDS) and not any(host == b or host.endswith("." + b) for b in BRANDS):
        signals.append("url_misleading_domain")
    if len(labels) >= 4: signals.append("url_deep_subdomains")
    if parts.username: signals.append("url_userinfo")
    status = "suspicious" if signals else "inspected"
    return {"status": status, "normalized_url": normalized, "host": host, "signals": signals, "reputation": "unverified"}
