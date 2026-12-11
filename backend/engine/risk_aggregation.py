"""Combine existing ScamShield module results without adding detector scores."""

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from backend.engine.message_shield import map_score_to_risk
from backend.engine.url_analysis import normalize_url
from backend.schemas import (
    AnalysisFindings,
    AnalysisCoverage,
    AssessmentStatus,
    CoverageStatus,
    FindingStatus,
    MessageFinding,
    PaymentFinding,
    QrFinding,
    UrlFinding,
    UrlReputationCheckStatus,
    UrlThreatVerdict,
)


@dataclass(frozen=True)
class RiskAggregationResult:
    score: int
    risk_level: str
    recommendation: str
    signals: List[str]
    assessment_status: AssessmentStatus
    correlation_reasons: List[str]
    findings: AnalysisFindings


def _strings(value: Any, field: str) -> List[str]:
    if value is None:
        return []
    if isinstance(value, str) or not isinstance(value, Sequence):
        raise TypeError(f"{field} must be a sequence of strings")
    if any(not isinstance(item, str) for item in value):
        raise TypeError(f"{field} must contain only strings")
    return list(value)


def _status(value: Any) -> str:
    return value.value if hasattr(value, "value") else value if isinstance(value, str) else ""


def _score(value: Any, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{field} must be a non-negative integer")
    return value


def _unique(values: Sequence[str]) -> List[str]:
    return list(dict.fromkeys(values))


def _canonical_text(value: Optional[str], *, uppercase: bool = False) -> Optional[str]:
    if value is None:
        return None
    normalized = " ".join(value.split())
    if not normalized:
        return None
    return normalized.upper() if uppercase else normalized.casefold()


def _url_reputation(raw: Mapping[str, Any]) -> Tuple[UrlReputationCheckStatus, UrlThreatVerdict]:
    check_value = raw.get("reputation_check_status", raw.get("reputation", "unverified"))
    verdict_value = raw.get("threat_verdict", "unknown")
    try:
        check_status = UrlReputationCheckStatus(_status(check_value))
    except ValueError as exc:
        raise ValueError(f"Unsupported URL reputation check status: {check_value!r}") from exc
    try:
        verdict = UrlThreatVerdict(_status(verdict_value))
    except ValueError as exc:
        raise ValueError(f"Unsupported URL threat verdict: {verdict_value!r}") from exc
    return check_status, verdict


def _url_finding(raw: Mapping[str, Any]) -> UrlFinding:
    raw_status = _status(raw.get("status"))
    signals = _unique(_strings(raw.get("signals"), "URL signals"))
    check_status, verdict = _url_reputation(raw)

    if raw_status == "suspicious" or verdict == UrlThreatVerdict.THREAT_REPORTED:
        finding_status = FindingStatus.FLAGGED
    elif (
        raw_status in {"unsupported", "unverified"}
        or check_status != UrlReputationCheckStatus.CHECKED
        or verdict == UrlThreatVerdict.UNKNOWN
    ):
        finding_status = FindingStatus.INDETERMINATE
    else:
        finding_status = FindingStatus.NO_FINDING

    raw_url = raw.get("normalized_url")
    normalized = normalize_url(raw_url) if isinstance(raw_url, str) else None
    host = raw.get("host")
    return UrlFinding(
        status=finding_status,
        normalized_url=normalized,
        host=host if isinstance(host, str) else None,
        reputation_check_status=check_status,
        threat_verdict=verdict,
        signals=signals,
    )


def _url_key(finding: UrlFinding, index: int) -> Tuple[str, str]:
    if finding.normalized_url is None:
        return ("unparseable", str(index))
    return ("normalized", finding.normalized_url)


def _merge_url_findings(existing: UrlFinding, incoming: UrlFinding) -> UrlFinding:
    statuses = {existing.status, incoming.status}
    if FindingStatus.FLAGGED in statuses:
        finding_status = FindingStatus.FLAGGED
    elif FindingStatus.INDETERMINATE in statuses:
        finding_status = FindingStatus.INDETERMINATE
    else:
        finding_status = FindingStatus.NO_FINDING

    if UrlThreatVerdict.THREAT_REPORTED in {existing.threat_verdict, incoming.threat_verdict}:
        verdict = UrlThreatVerdict.THREAT_REPORTED
    elif UrlThreatVerdict.NO_KNOWN_THREAT in {existing.threat_verdict, incoming.threat_verdict}:
        verdict = UrlThreatVerdict.NO_KNOWN_THREAT
    else:
        verdict = UrlThreatVerdict.UNKNOWN

    if UrlReputationCheckStatus.CHECKED in {
        existing.reputation_check_status,
        incoming.reputation_check_status,
    }:
        check_status = UrlReputationCheckStatus.CHECKED
    elif UrlReputationCheckStatus.UNAVAILABLE in {
        existing.reputation_check_status,
        incoming.reputation_check_status,
    }:
        check_status = UrlReputationCheckStatus.UNAVAILABLE
    else:
        check_status = UrlReputationCheckStatus.UNVERIFIED

    return UrlFinding(
        status=finding_status,
        normalized_url=existing.normalized_url,
        host=existing.host or incoming.host,
        reputation_check_status=check_status,
        threat_verdict=verdict,
        signals=_unique(existing.signals + incoming.signals),
    )


def _normalize_urls(raw_findings: Sequence[Mapping[str, Any]]) -> List[UrlFinding]:
    findings: List[UrlFinding] = []
    positions: Dict[Tuple[str, str], int] = {}
    for raw in raw_findings:
        finding = _url_finding(raw)
        key = _url_key(finding, len(findings))
        existing_index = positions.get(key)
        if existing_index is None:
            positions[key] = len(findings)
            findings.append(finding)
        else:
            findings[existing_index] = _merge_url_findings(findings[existing_index], finding)
    return findings


def _canonical_amount(value: Optional[float]) -> Optional[Decimal]:
    if value is None:
        return None
    try:
        return Decimal(str(value)).normalize()
    except InvalidOperation as exc:
        raise ValueError(f"Invalid payment amount: {value!r}") from exc


def _payment_key(finding: PaymentFinding) -> Optional[Tuple[Any, ...]]:
    amount = _canonical_amount(finding.amount)
    currency = _canonical_text(finding.currency, uppercase=True)
    vpa = _canonical_text(finding.upi_id)
    payee = _canonical_text(finding.payee)
    if amount is None or currency is None:
        return None
    if vpa is not None:
        return ("vpa", vpa, amount, currency)
    if payee is not None:
        return ("payee", payee, amount, currency)
    return None


def _payments_conflict(existing: PaymentFinding, incoming: PaymentFinding) -> bool:
    for field in ("upi_id", "payee", "currency"):
        existing_value = getattr(existing, field)
        incoming_value = getattr(incoming, field)
        if existing_value is None or incoming_value is None:
            continue
        uppercase = field == "currency"
        if _canonical_text(existing_value, uppercase=uppercase) != _canonical_text(
            incoming_value,
            uppercase=uppercase,
        ):
            return True
    return (
        existing.amount is not None
        and incoming.amount is not None
        and _canonical_amount(existing.amount) != _canonical_amount(incoming.amount)
    )


def _merge_payment_provenance(existing: PaymentFinding, incoming: PaymentFinding) -> PaymentFinding:
    sources = _unique(
        [
            source
            for value in (existing.source, incoming.source)
            if value
            for source in value.split("+")
        ]
    )
    statuses = {existing.status, incoming.status}
    if FindingStatus.FLAGGED in statuses:
        status = FindingStatus.FLAGGED
    elif FindingStatus.INDETERMINATE in statuses:
        status = FindingStatus.INDETERMINATE
    else:
        status = FindingStatus.NO_FINDING
    contexts = _unique(
        [
            context
            for value in (existing.context, incoming.context)
            if value
            for context in [value.strip()]
            if context.strip()
        ]
    )
    return existing.model_copy(
        update={
            "source": "+".join(sources) or None,
            "status": status,
            "payee": existing.payee or incoming.payee,
            "upi_id": existing.upi_id or incoming.upi_id,
            "amount": existing.amount if existing.amount is not None else incoming.amount,
            "currency": existing.currency or incoming.currency,
            "context": "; ".join(contexts) or None,
            "signals": _unique(existing.signals + incoming.signals),
        }
    )


def _deduplicate_payments(findings: Sequence[PaymentFinding]) -> List[PaymentFinding]:
    deduplicated: List[PaymentFinding] = []
    for finding in findings:
        key = _payment_key(finding)
        existing_index = None
        if key is not None:
            for index, existing in enumerate(deduplicated):
                if (
                    _payment_key(existing) == key
                    and not _payments_conflict(existing, finding)
                ):
                    existing_index = index
                    break
        if existing_index is None:
            deduplicated.append(finding)
        else:
            deduplicated[existing_index] = _merge_payment_provenance(
                deduplicated[existing_index],
                finding,
            )
    return deduplicated


def _deduplicate_nested_findings(
    urls: List[UrlFinding],
    payments: List[PaymentFinding],
    qr: Optional[QrFinding],
) -> Tuple[List[UrlFinding], List[PaymentFinding], Optional[QrFinding]]:
    if qr is None:
        return urls, payments, None

    updated_qr = qr
    if qr.url is not None and qr.url.normalized_url is not None:
        for index, finding in enumerate(urls):
            if finding.normalized_url == qr.url.normalized_url:
                urls[index] = _merge_url_findings(finding, qr.url)
                updated_qr = updated_qr.model_copy(update={"url": None})
                break

    if updated_qr.payment is not None:
        nested_key = _payment_key(updated_qr.payment)
        if nested_key is not None:
            for index, finding in enumerate(payments):
                if (
                    _payment_key(finding) == nested_key
                    and not _payments_conflict(finding, updated_qr.payment)
                ):
                    payments[index] = _merge_payment_provenance(finding, updated_qr.payment)
                    updated_qr = updated_qr.model_copy(update={"payment": None})
                    break

    return urls, payments, updated_qr


def _payment_finding(
    raw: Mapping[str, Any],
    *,
    source: str,
    correlation: bool = False,
    payment_coverage: CoverageStatus,
) -> PaymentFinding:
    raw_status = _status(raw.get("status"))
    signal_key = "correlation_signals" if correlation else "signals"
    signals = _unique(_strings(raw.get(signal_key), "payment signals"))
    if correlation:
        signals = _unique(signals + _strings(raw.get("signals"), "payment signals"))

    if raw_status == "suspicious":
        finding_status = FindingStatus.FLAGGED
    elif raw_status in {"unsupported", "unverified"}:
        finding_status = FindingStatus.INDETERMINATE
    elif signals:
        finding_status = FindingStatus.FLAGGED
    elif correlation and payment_coverage not in {
        CoverageStatus.INSUFFICIENT,
        CoverageStatus.UNSUPPORTED,
        CoverageStatus.UNVERIFIED,
    }:
        finding_status = FindingStatus.NO_FINDING
    else:
        finding_status = FindingStatus.INDETERMINATE

    amount = raw.get("amount")
    if amount is not None and (isinstance(amount, bool) or not isinstance(amount, (int, float))):
        raise TypeError("payment amount must be numeric")
    if amount is not None and not Decimal(str(amount)).is_finite():
        raise ValueError("payment amount must be finite")

    return PaymentFinding(
        status=finding_status,
        source=raw.get("source") or source,
        payee=raw.get("payee") if isinstance(raw.get("payee"), str) else None,
        upi_id=raw.get("upi_id") if isinstance(raw.get("upi_id"), str) else None,
        amount=amount,
        currency=raw.get("currency") if isinstance(raw.get("currency"), str) else None,
        context=raw.get("context") if isinstance(raw.get("context"), str) else None,
        signals=signals,
    )


def _qr_finding(
    raw: Mapping[str, Any],
    *,
    payment_coverage: CoverageStatus,
) -> QrFinding:
    raw_status = _status(raw.get("status"))
    payload_type = raw.get("payload_type", raw.get("type"))
    signals = _unique(_strings(raw.get("signals"), "QR signals"))

    url = None
    payment = None
    if payload_type == "url" or isinstance(raw.get("normalized_url"), str):
        url = _url_finding(raw)
    if payload_type == "upi" or any(
        key in raw for key in ("upi_id", "payee", "amount", "currency")
    ):
        payment = _payment_finding(
            raw,
            source="qr_upi",
            payment_coverage=payment_coverage,
        )

    nested_flagged = (
        url is not None and url.status == FindingStatus.FLAGGED
    ) or (
        payment is not None and payment.status == FindingStatus.FLAGGED
    )
    if (
        raw_status == "suspicious"
        or (signals and raw_status not in {"unsupported", "unverified"})
        or nested_flagged
    ):
        finding_status = FindingStatus.FLAGGED
    elif raw_status in {"unsupported", "unverified"}:
        finding_status = FindingStatus.INDETERMINATE
    elif payload_type == "upi":
        finding_status = FindingStatus.INDETERMINATE
    elif url is not None and url.status == FindingStatus.INDETERMINATE:
        finding_status = FindingStatus.INDETERMINATE
    elif payment is not None and payment.status == FindingStatus.INDETERMINATE:
        finding_status = FindingStatus.INDETERMINATE
    elif raw_status in {"inspected", "no_finding"}:
        finding_status = FindingStatus.NO_FINDING
    else:
        finding_status = FindingStatus.INDETERMINATE

    known_keys = {
        "status", "type", "payload_type", "signals", "normalized_url", "host",
        "reputation", "reputation_check_status", "threat_verdict", "payee",
        "upi_id", "amount", "currency", "context",
    }
    details = {key: value for key, value in raw.items() if key not in known_keys}
    return QrFinding(
        status=finding_status,
        payload_type=payload_type if isinstance(payload_type, str) else None,
        url=url,
        payment=payment,
        signals=signals,
        details=details,
    )


def _message_finding(raw: Mapping[str, Any]) -> MessageFinding:
    risk_level = raw.get("risk_level")
    signals = _unique(_strings(raw.get("signals"), "message signals"))
    if risk_level == "HIGH_RISK" or signals:
        status = FindingStatus.FLAGGED
    elif risk_level == "SAFE":
        status = FindingStatus.NO_FINDING
    else:
        status = FindingStatus.INDETERMINATE

    return MessageFinding(
        status=status,
        score=_score(raw.get("score"), "message score"),
        signals=signals,
        reasons=_strings(raw.get("reasons"), "message reasons"),
    )


def _coverage_statuses(coverage: AnalysisCoverage) -> List[CoverageStatus]:
    return [coverage.message, coverage.url, coverage.qr, coverage.payment]


def _assessment_status(
    coverage: AnalysisCoverage,
    *,
    message_result: Optional[Mapping[str, Any]],
    urls: Sequence[UrlFinding],
    qr: Optional[QrFinding],
    payments: Sequence[PaymentFinding],
) -> AssessmentStatus:
    statuses = _coverage_statuses(coverage)
    if all(status == CoverageStatus.NOT_PROVIDED for status in statuses):
        return AssessmentStatus.INSUFFICIENT_EVIDENCE
    if any(
        status in {
            CoverageStatus.INSUFFICIENT,
            CoverageStatus.UNSUPPORTED,
            CoverageStatus.UNVERIFIED,
        }
        for status in statuses
    ):
        return AssessmentStatus.INSUFFICIENT_EVIDENCE
    analyzed_statuses = {
        CoverageStatus.ANALYZED,
        CoverageStatus.LEGACY_INSPECTED,
        CoverageStatus.LEGACY_SUSPICIOUS,
    }
    if (
        coverage.message in analyzed_statuses and message_result is None
    ) or (
        coverage.message == CoverageStatus.NOT_PROVIDED and message_result is not None
    ):
        return AssessmentStatus.INSUFFICIENT_EVIDENCE
    qr_url = qr.url if qr is not None else None
    all_urls = list(urls) + ([qr_url] if qr_url is not None else [])
    if (
        coverage.url in analyzed_statuses and not all_urls
    ) or (
        coverage.url == CoverageStatus.NOT_PROVIDED and all_urls
    ):
        return AssessmentStatus.INSUFFICIENT_EVIDENCE
    if any(
        finding.status == FindingStatus.INDETERMINATE
        or finding.reputation_check_status != UrlReputationCheckStatus.CHECKED
        or finding.threat_verdict == UrlThreatVerdict.UNKNOWN
        for finding in all_urls
    ):
        return AssessmentStatus.INSUFFICIENT_EVIDENCE
    if (
        coverage.qr in analyzed_statuses and qr is None
    ) or (
        coverage.qr == CoverageStatus.NOT_PROVIDED and qr is not None
    ):
        return AssessmentStatus.INSUFFICIENT_EVIDENCE
    if qr is not None and (
        qr.status == FindingStatus.INDETERMINATE
        or qr.payload_type in {"upi", "unsupported_payload"}
    ):
        return AssessmentStatus.INSUFFICIENT_EVIDENCE

    qr_payment = qr.payment if qr is not None else None
    all_payments = list(payments) + ([qr_payment] if qr_payment is not None else [])
    if (
        coverage.payment in analyzed_statuses and not all_payments
    ) or (
        coverage.payment == CoverageStatus.NOT_PROVIDED and all_payments
    ):
        return AssessmentStatus.INSUFFICIENT_EVIDENCE
    if any(
        finding.status == FindingStatus.INDETERMINATE
        or (
            finding.source in {"upi_uri", "qr_upi"}
            and finding.status != FindingStatus.FLAGGED
        )
        for finding in all_payments
    ):
        return AssessmentStatus.INSUFFICIENT_EVIDENCE
    return AssessmentStatus.ASSESSED


def _risk_rank(risk_level: str) -> int:
    ranks = {"SAFE": 0, "SUSPICIOUS": 1, "HIGH_RISK": 2}
    try:
        return ranks[risk_level]
    except KeyError as exc:
        raise ValueError(f"Unsupported risk level: {risk_level!r}") from exc


def aggregate_risk(
    *,
    message_result: Optional[Mapping[str, Any]],
    url_findings: Sequence[Mapping[str, Any]],
    qr_finding: Optional[Mapping[str, Any]],
    payment_findings: Sequence[Mapping[str, Any]],
    correlation_results: Sequence[Mapping[str, Any]],
    coverage: AnalysisCoverage,
) -> RiskAggregationResult:
    """Combine existing module outputs without assigning new evidence weights."""
    message = _message_finding(message_result) if message_result is not None else None
    urls = _normalize_urls(url_findings)
    qr = (
        _qr_finding(qr_finding, payment_coverage=coverage.payment)
        if qr_finding is not None
        else None
    )
    payments = [
        _payment_finding(
            finding,
            source="upi_uri",
            payment_coverage=coverage.payment,
        )
        for finding in payment_findings
    ]
    payments = _deduplicate_payments(payments)

    correlation_scores: List[int] = []
    correlation_signals: List[str] = []
    correlation_reasons: List[str] = []
    correlated_payments: List[PaymentFinding] = []
    for result in correlation_results:
        signals = _unique(
            _strings(result.get("correlation_signals"), "correlation signals")
        )
        correlation_reasons.extend(
            _strings(result.get("correlation_reasons"), "correlation reasons")
        )
        score = _score(result.get("correlation_score"), "correlation score")
        correlation_scores.append(score)
        finding = _payment_finding(
            result,
            source="correlation",
            correlation=True,
            payment_coverage=coverage.payment,
        )
        key = _payment_key(finding)
        existing_index = None
        if key is not None:
            for index, existing in enumerate(correlated_payments):
                if (
                    _payment_key(existing) == key
                    and not _payments_conflict(existing, finding)
                ):
                    existing_index = index
                    break
        if existing_index is None:
            correlated_payments.append(finding)
        else:
            correlated_payments[existing_index] = _merge_payment_provenance(
                correlated_payments[existing_index],
                finding,
            )

    payments.extend(correlated_payments)
    payments = _deduplicate_payments(payments)
    correlation_signals = [
        signal
        for finding in correlated_payments
        for signal in finding.signals
    ]
    urls, payments, qr = _deduplicate_nested_findings(urls, payments, qr)

    message_score = _score(message_result.get("score"), "message score") if message_result else 0
    correlation_score = max(correlation_scores, default=0)
    score = min(100, message_score + correlation_score)
    score_risk, score_recommendation = map_score_to_risk(score)

    message_risk = message_result.get("risk_level") if message_result else None
    message_recommendation = message_result.get("recommendation") if message_result else None
    if message_risk is not None:
        _risk_rank(message_risk)

    assessment_status = _assessment_status(
        coverage,
        message_result=message_result,
        urls=urls,
        qr=qr,
        payments=payments,
    )
    all_findings = [finding.status for finding in (message, qr) if finding is not None]
    all_findings.extend(finding.status for finding in urls)
    all_findings.extend(finding.status for finding in payments)
    has_flagged_evidence = FindingStatus.FLAGGED in all_findings
    needs_verify = (
        assessment_status == AssessmentStatus.INSUFFICIENT_EVIDENCE
        or has_flagged_evidence
        or FindingStatus.INDETERMINATE in all_findings
    )

    risk_level = score_risk
    if message_risk is not None and _risk_rank(message_risk) > _risk_rank(risk_level):
        risk_level = message_risk
    if has_flagged_evidence and _risk_rank(risk_level) < _risk_rank("SUSPICIOUS"):
        risk_level = "SUSPICIOUS"

    if assessment_status == AssessmentStatus.INSUFFICIENT_EVIDENCE:
        recommendation = "VERIFY"
    elif risk_level == "HIGH_RISK":
        recommendation = (
            message_recommendation
            if message_risk == "HIGH_RISK" and isinstance(message_recommendation, str)
            else score_recommendation
        )
    elif needs_verify or risk_level == "SUSPICIOUS":
        recommendation = "VERIFY"
    elif message_result is not None and isinstance(message_recommendation, str):
        recommendation = message_recommendation
    else:
        recommendation = score_recommendation

    signals: List[str] = []
    if message is not None:
        signals.extend(message.signals)
    for finding in urls:
        signals.extend(finding.signals)
    if qr is not None:
        signals.extend(qr.signals)
        if qr.url is not None:
            signals.extend(qr.url.signals)
        if qr.payment is not None:
            signals.extend(qr.payment.signals)
    for finding in payments:
        signals.extend(finding.signals)
    signals.extend(correlation_signals)

    findings = AnalysisFindings(
        message=message,
        urls=urls,
        qr=qr,
        payments=payments,
    )
    return RiskAggregationResult(
        score=score,
        risk_level=risk_level,
        recommendation=recommendation,
        signals=_unique(signals),
        assessment_status=assessment_status,
        correlation_reasons=_unique(correlation_reasons),
        findings=findings,
    )
