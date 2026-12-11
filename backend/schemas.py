from enum import Enum
from typing import Optional, List, Dict, Any
from pydantic import BaseModel, Field, model_validator
import uuid


class AssessmentStatus(str, Enum):
    ASSESSED = "ASSESSED"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"


class CoverageStatus(str, Enum):
    ANALYZED = "analyzed"
    NOT_PROVIDED = "not_provided"
    UNVERIFIED = "unverified"
    UNSUPPORTED = "unsupported"
    INSUFFICIENT = "insufficient"
    LEGACY_INSPECTED = "inspected"
    LEGACY_SUSPICIOUS = "suspicious"


class FindingStatus(str, Enum):
    NO_FINDING = "no_finding"
    FLAGGED = "flagged"
    INDETERMINATE = "indeterminate"


class UrlReputationCheckStatus(str, Enum):
    UNVERIFIED = "unverified"
    CHECKED = "checked"
    UNAVAILABLE = "unavailable"


class UrlThreatVerdict(str, Enum):
    UNKNOWN = "unknown"
    NO_KNOWN_THREAT = "no_known_threat"
    THREAT_REPORTED = "threat_reported"


class AnalyzeRequest(BaseModel):
    message: Optional[str] = None
    url: Optional[str] = None
    qr_payload: Optional[str] = None
    payee: Optional[str] = None
    amount: Optional[float] = Field(default=None, ge=0.0)
    currency: str = Field(default="INR")
    language: str = Field(default="en")

    @model_validator(mode='after')
    def check_not_empty(self) -> 'AnalyzeRequest':
        def has_text(value: Optional[str]) -> bool:
            return bool(value and value.strip())

        if not any([
            has_text(self.message),
            has_text(self.url),
            has_text(self.qr_payload),
            has_text(self.payee),
            self.amount is not None
        ]):
            raise ValueError("Request must contain at least one piece of evidence (message, url, qr_payload, payee, or amount).")
        return self


class MessageFinding(BaseModel):
    status: FindingStatus
    score: Optional[int] = Field(default=None, ge=0, le=100)
    signals: List[str] = Field(default_factory=list)
    reasons: List[str] = Field(default_factory=list)


class UrlFinding(BaseModel):
    status: FindingStatus
    normalized_url: Optional[str] = None
    host: Optional[str] = None
    reputation_check_status: UrlReputationCheckStatus = UrlReputationCheckStatus.UNVERIFIED
    threat_verdict: UrlThreatVerdict = UrlThreatVerdict.UNKNOWN
    signals: List[str] = Field(default_factory=list)


class PaymentFinding(BaseModel):
    status: FindingStatus
    source: Optional[str] = None
    payee: Optional[str] = None
    upi_id: Optional[str] = None
    amount: Optional[float] = Field(default=None, ge=0.0)
    currency: Optional[str] = None
    context: Optional[str] = None
    signals: List[str] = Field(default_factory=list)


class QrFinding(BaseModel):
    status: FindingStatus
    payload_type: Optional[str] = None
    url: Optional[UrlFinding] = None
    payment: Optional[PaymentFinding] = None
    signals: List[str] = Field(default_factory=list)
    details: Dict[str, Any] = Field(default_factory=dict)


class AnalysisFindings(BaseModel):
    message: Optional[MessageFinding] = None
    urls: List[UrlFinding] = Field(default_factory=list)
    qr: Optional[QrFinding] = None
    payments: List[PaymentFinding] = Field(default_factory=list)


class AnalysisCoverage(BaseModel):
    message: CoverageStatus
    url: CoverageStatus
    qr: CoverageStatus
    payment: CoverageStatus


class AnalyzeResponse(BaseModel):
    interaction_id: str
    risk_level: str
    score: int
    signals: List[str]
    reasons: List[str]
    recommendation: str
    coverage: AnalysisCoverage
    assessment_status: Optional[AssessmentStatus] = None
    findings: Optional[AnalysisFindings] = None
