from fastapi import FastAPI, UploadFile, File, Form, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from starlette.concurrency import run_in_threadpool
import logging
import os
from threading import BoundedSemaphore
import uuid
from backend.schemas import (
    AnalysisCoverage,
    AnalyzeRequest,
    AnalyzeResponse,
    CoverageStatus,
)
from backend.protection import (
    MAX_IMAGE_UPLOAD_BYTES,
    InMemoryRateLimiter,
    RequestProtectionMiddleware,
)

app = FastAPI(title="ScamShield Backend", description="Hackatopia 2K26 FT-01")
logger = logging.getLogger(__name__)
_ocr_slot = BoundedSemaphore(1)
rate_limiter = InMemoryRateLimiter()


def _configured_cors_origins():
    configured = os.getenv("SCAMSHIELD_CORS_ORIGINS", "http://localhost:5173")
    return [origin.strip() for origin in configured.split(",") if origin.strip()]


def _run_ocr(image_bytes: bytes, language: str) -> str:
    from backend.engine.ocr import OCRBusyError, extract_text_from_image

    if not _ocr_slot.acquire(blocking=False):
        raise OCRBusyError("OCR capacity is temporarily unavailable.")
    try:
        return extract_text_from_image(image_bytes, language)
    finally:
        _ocr_slot.release()


async def _read_upload_limited(image: UploadFile) -> bytes:
    image_bytes = await image.read(MAX_IMAGE_UPLOAD_BYTES + 1)
    if len(image_bytes) > MAX_IMAGE_UPLOAD_BYTES:
        raise HTTPException(
            status_code=400,
            detail="Image is too large. Maximum allowed size is 10 MB.",
        )
    return image_bytes


app.add_middleware(RequestProtectionMiddleware, limiter=rate_limiter)

app.add_middleware(
    CORSMiddleware,
    allow_origins=_configured_cors_origins(),
    allow_methods=["POST", "GET", "OPTIONS"],
    allow_headers=["*"],
)

@app.get("/health")
def health_check():
    return {"status": "ok"}

@app.post("/analyze", response_model=AnalyzeResponse)
def analyze(request: AnalyzeRequest):
    message = request.message.strip() if request.message else ""
    url = request.url.strip() if request.url else ""
    qr_payload = request.qr_payload.strip() if request.qr_payload else ""
    payee = request.payee.strip() if request.payee else ""
    payment_received = request.payee is not None or request.amount is not None
    from backend.engine.url_analysis import extract_urls, analyze_url
    from backend.engine.payment_uri import parse_payment_uri, analyze_qr_payload
    correlation_results = []
    msg_result = None
    detected_urls = list(dict.fromkeys(([url] if url else []) + extract_urls(message)))
    url_findings = [analyze_url(item) for item in detected_urls]
    uri_matches = __import__('re').findall(r"upi://pay\?[^\s<>]+", message, flags=__import__('re').I)
    payment_findings = [parse_payment_uri(item.rstrip('.,;:!?)]}')) for item in uri_matches]
    qr_finding = analyze_qr_payload(qr_payload) if qr_payload else None

    message_coverage = (
        CoverageStatus.ANALYZED if message else
        CoverageStatus.INSUFFICIENT if request.message is not None else
        CoverageStatus.NOT_PROVIDED
    )
    if detected_urls:
        url_coverage = (
            CoverageStatus.UNSUPPORTED
            if any(finding.get("status") == "unsupported" for finding in url_findings)
            else CoverageStatus.ANALYZED
        )
    elif request.url is not None:
        url_coverage = CoverageStatus.INSUFFICIENT
    else:
        url_coverage = CoverageStatus.NOT_PROVIDED

    if qr_finding:
        qr_status = qr_finding.get("status")
        qr_coverage = (
            CoverageStatus.ANALYZED
            if qr_status in {"inspected", "suspicious"}
            else CoverageStatus.UNVERIFIED
            if qr_status == "unverified"
            else CoverageStatus.UNSUPPORTED
        )
    elif request.qr_payload is not None:
        qr_coverage = CoverageStatus.INSUFFICIENT
    else:
        qr_coverage = CoverageStatus.NOT_PROVIDED

    payment_parser_statuses = {finding.get("status") for finding in payment_findings}
    if "unsupported" in payment_parser_statuses:
        payment_coverage = CoverageStatus.UNSUPPORTED
    elif "unverified" in payment_parser_statuses:
        payment_coverage = CoverageStatus.UNVERIFIED
    elif payment_findings:
        payment_coverage = CoverageStatus.ANALYZED
    elif payment_received:
        payment_coverage = CoverageStatus.INSUFFICIENT
    else:
        payment_coverage = CoverageStatus.NOT_PROVIDED

    if message:
        from backend.engine.message_shield import (
            analyze_message, contains_qr_reference, contains_url,
        )
        from backend.engine.correlation import correlate_context, extract_amounts, extract_payees
        
        msg_result = analyze_message(message)
        if not detected_urls and contains_url(message):
            url_coverage = CoverageStatus.UNSUPPORTED
        if not qr_payload and contains_qr_reference(message):
            qr_coverage = CoverageStatus.UNSUPPORTED
        
        if payment_received:
            corr_result = correlate_context(message, payee or None, request.amount)
            correlation_results.append(corr_result)

            payment_comparable = (
                (request.amount is None or bool(extract_amounts(message)))
                and (
                    request.payee is None
                    or (bool(payee) and bool(extract_payees(message)))
                )
            )
            if not payment_comparable:
                payment_coverage = CoverageStatus.INSUFFICIENT
            elif payment_coverage not in {
                CoverageStatus.UNSUPPORTED,
                CoverageStatus.UNVERIFIED,
            }:
                payment_coverage = CoverageStatus.ANALYZED

    coverage = AnalysisCoverage(
        message=message_coverage,
        url=url_coverage,
        qr=qr_coverage,
        payment=payment_coverage,
    )

    from backend.engine.risk_aggregation import aggregate_risk
    aggregation = aggregate_risk(
        message_result=msg_result,
        url_findings=url_findings,
        qr_finding=qr_finding,
        payment_findings=payment_findings,
        correlation_results=correlation_results,
        coverage=coverage,
    )

    from backend.engine.explanations import get_reason
    reasons = [
        get_reason(signal, request.language)
        for signal in aggregation.signals
    ]
    if message and msg_result and not msg_result["signals"]:
        reasons.append(get_reason("no_known_indicators", request.language))

    evidence_reasons = {
        CoverageStatus.INSUFFICIENT: {
            "message": "evidence_message_insufficient",
            "url": "evidence_url_not_evaluated",
            "qr": "evidence_qr_not_evaluated",
            "payment": "evidence_payment_insufficient",
        },
        CoverageStatus.UNSUPPORTED: {
            "url": "evidence_url_not_evaluated",
            "qr": "evidence_qr_not_evaluated",
        },
        CoverageStatus.UNVERIFIED: {
            "url": "evidence_url_not_evaluated",
            "qr": "evidence_qr_not_evaluated",
        },
    }
    for evidence_type, status in (
        ("message", coverage.message),
        ("url", coverage.url),
        ("qr", coverage.qr),
        ("payment", coverage.payment),
    ):
        reason_code = evidence_reasons.get(status, {}).get(evidence_type)
        if reason_code:
            reasons.append(get_reason(reason_code, request.language))

    if any(
        finding.reputation_check_status.value == "unverified"
        for finding in aggregation.findings.urls
    ) or (
        aggregation.findings.qr
        and aggregation.findings.qr.url
        and aggregation.findings.qr.url.reputation_check_status.value == "unverified"
    ):
        reasons.append(get_reason("evidence_url_not_evaluated", request.language))

    if any(
        finding.status.value == "indeterminate"
        for finding in aggregation.findings.payments
    ) or (
        aggregation.findings.qr
        and aggregation.findings.qr.payment
        and aggregation.findings.qr.payment.status.value == "indeterminate"
    ):
        reasons.append(get_reason("evidence_payment_insufficient", request.language))

    english_correlation_reasons = {
        get_reason(signal, "en"): get_reason(signal, request.language)
        for result in correlation_results
        for signal in result.get("correlation_signals", [])
    }
    reasons.extend(
        english_correlation_reasons.get(reason, reason)
        for reason in aggregation.correlation_reasons
    )
    reasons = list(dict.fromkeys(reasons))

    return AnalyzeResponse(
        interaction_id=str(uuid.uuid4()),
        risk_level=aggregation.risk_level,
        score=aggregation.score,
        signals=aggregation.signals,
        reasons=reasons,
        recommendation=aggregation.recommendation,
        coverage=coverage,
        assessment_status=aggregation.assessment_status,
        findings=aggregation.findings,
    )

@app.post("/analyze/image")
async def analyze_image(
    image: UploadFile = File(...),
    language: str = Form("en")
):
    try:
        allowed_types = {"image/png", "image/jpeg", "image/webp"}
        if image.content_type not in allowed_types:
            raise HTTPException(
                status_code=400,
                detail="Unsupported image format. Allowed formats: PNG, JPEG, WEBP.",
            )

        image_bytes = await _read_upload_limited(image)
        if not image_bytes:
            raise HTTPException(status_code=400, detail="Empty image uploaded.")

        from backend.engine.ocr import (
            OCRBusyError,
            OCRProcessingError,
            OCRTimeoutError,
            TesseractUnavailableError,
        )

        try:
            extracted_text = await run_in_threadpool(_run_ocr, image_bytes, language)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None
        except OCRTimeoutError:
            raise HTTPException(
                status_code=504,
                detail="OCR processing timed out.",
            ) from None
        except (TesseractUnavailableError, OCRBusyError):
            raise HTTPException(
                status_code=503,
                detail="OCR service is temporarily unavailable.",
            ) from None
        except OCRProcessingError:
            logger.exception("OCR engine failed.")
            raise HTTPException(
                status_code=500,
                detail="OCR processing failed.",
            ) from None
        except Exception:
            logger.exception("Unexpected error while processing image upload.")
            raise HTTPException(
                status_code=500,
                detail="OCR processing failed.",
            ) from None

    finally:
        await image.close()

    # Run Message Shield on extracted text
    from backend.engine.message_shield import analyze_message, contains_url
    msg_result = analyze_message(extracted_text)
    score = msg_result["score"]
    signals = msg_result["signals"]
    
    # No payment context in this endpoint, so skip correlation
    risk_level = msg_result["risk_level"]
    recommendation = msg_result["recommendation"]
    
    coverage = {
        "message": "checked_via_ocr",
        "url": "unsupported" if contains_url(extracted_text) else "not_provided",
        "qr": "unsupported",
        "payment": "not_provided"
    }

    # Multilingual explanations
    from backend.engine.explanations import get_reason
    reasons = [get_reason(sig, language) for sig in signals]
    if not signals:
        reasons.append(get_reason("no_known_indicators", language))
    if coverage["url"] == "unsupported":
        reasons.append(get_reason("evidence_url_not_evaluated", language))
    reasons.append(get_reason("evidence_image_qr_not_evaluated", language))

    if risk_level != "HIGH_RISK":
        risk_level, recommendation = "SUSPICIOUS", "VERIFY"
    
    return {
        "interaction_id": str(uuid.uuid4()),
        "risk_level": risk_level,
        "score": score,
        "signals": signals,
        "reasons": reasons,
        "recommendation": recommendation,
        "coverage": coverage,
        "input_source": "image",
        "extracted_text": extracted_text
    }
