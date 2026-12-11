import re
import unicodedata
from typing import Any, Dict, Iterable, List, Sequence, Tuple


SIGNAL_PATTERNS: Dict[str, Dict[str, List[str]]] = {
    "urgent_language": {
        "en": [
            "urgent", "immediately", "act now", "within 24 hours",
            "within 30 minutes", "before midnight", "final warning",
            "last chance", "right away", "today only"
        ],
        "hi": [
            "तुरंत", "अभी करें", "आज ही", "तत्काल कार्रवाई", "अंतिम सूचना",
            "जल्दी करें", "आज रात तक", "अंतिम चेतावनी", "अभी तुरंत"
        ],
        "kn": [
            "ತಕ್ಷಣ", "ಈಗಲೇ", "ಇಂದೇ", "ಕೂಡಲೇ", "ತಕ್ಷಣವೇ",
            "ಇಂದು ರಾತ್ರಿ ಒಳಗೆ", "ಕೊನೆಯ ಎಚ್ಚರಿಕೆ"
        ]
    },
    "account_threat": {
        "en": [
            "account will be blocked", "account will be suspended",
            "account suspended", "account deactivated", "account will be frozen",
            "freeze your account", "account access will be stopped",
            "your account is locked"
        ],
        "hi": [
            "खाता बंद हो जाएगा", "खाता ब्लॉक हो जाएगा", "खाता फ्रीज़ हो जाएगा",
            "खाता फ्रीज हो जाएगा", "खाता बंद कर दिया जाएगा",
            "खाता निलंबित कर दिया जाएगा", "खाता निष्क्रिय कर दिया जाएगा"
        ],
        "kn": [
            "ಖಾತೆ ಬ್ಲಾಕ್ ಆಗುತ್ತದೆ", "ಖಾತೆ ಸ್ಥಗಿತಗೊಳ್ಳುತ್ತದೆ",
            "ಖಾತೆ ಬ್ಲಾಕ್ ಆಗಲಿದೆ", "ಖಾತೆ ಸ್ಥಗಿತಗೊಳ್ಳಲಿದೆ",
            "ಖಾತೆ ಸ್ಥಗಿತಗೊಳಿಸಲಾಗುತ್ತದೆ", "ಖಾತೆ ನಿಷ್ಕ್ರಿಯವಾಗುತ್ತದೆ",
            "ಖಾತೆ ಲಾಕ್ ಆಗುತ್ತದೆ", "ಖಾತೆ ನಿರ್ಬಂಧಿಸಲಾಗುತ್ತದೆ"
        ]
    },
    "kyc_pressure": {
        "en": [
            "update your kyc", "complete your kyc", "complete kyc",
            "complete kyc now",
            "verify your kyc", "kyc is expired", "submit kyc documents",
            "kyc update is required", "kyc update is due",
            "your kyc is due", "your kyc update is due"
        ],
        "hi": [
            "केवाईसी अपडेट करें", "केवाईसी पूरा करें", "केवाईसी अभी पूरा करें",
            "केवाईसी दस्तावेज़ भेजें", "केवाईसी लंबित है", "केवाईसी समाप्त हो गई",
            "kyc अपडेट करें", "अपना kyc अपडेट करें",
            "आपका kyc अपडेट बाकी है", "kyc अपडेट बाकी है"
        ],
        "kn": [
            "ಕೆವೈಸಿ ನವೀಕರಿಸಿ", "ಕೆವೈಸಿ ಪೂರ್ಣಗೊಳಿಸಿ", "ಕೆವೈಸಿ ಈಗ ಪೂರ್ಣಗೊಳಿಸಿ",
            "ಕೆವೈಸಿ ದಾಖಲೆಗಳನ್ನು ಕಳುಹಿಸಿ", "ಕೆವೈಸಿ ಬಾಕಿಯಿದೆ",
            "ನಿಮ್ಮ kyc ಪೂರ್ಣಗೊಳಿಸಿ", "kyc ಪೂರ್ಣಗೊಳಿಸಿ",
            "kyc ನವೀಕರಿಸಿ", "kyc ಅಪ್‌ಡೇಟ್ ಮಾಡಿ"
        ]
    },
    "impersonation": {
        "en": [
            "we are calling from your bank", "calling from the bank",
            "bank customer care", "bank officer speaking",
            "rbi officer speaking", "calling from rbi",
            "government officer speaking", "police officer speaking",
            "income tax department calling", "electricity office calling",
            "delivery support calling"
        ],
        "hi": [
            "बैंक से बोल रहे हैं", "बैंक से बात कर रहा हूं",
            "बैंक ग्राहक सेवा", "बैंक अधिकारी बोल रहा हूं",
            "आरबीआई अधिकारी", "सरकारी अधिकारी बोल रहा हूं",
            "पुलिस अधिकारी बोल रहा हूं", "बिजली विभाग से बोल रहे हैं",
            "आयकर विभाग से बोल रहे हैं", "डिलीवरी विभाग से बोल रहे हैं"
        ],
        "kn": [
            "ಬ್ಯಾಂಕ್‌ನಿಂದ ಮಾತನಾಡುತ್ತಿದ್ದೇವೆ", "ಬ್ಯಾಂಕ್‌ನಿಂದ ಕರೆ ಮಾಡುತ್ತಿದ್ದೇವೆ",
            "ಬ್ಯಾಂಕ್ ಗ್ರಾಹಕ ಸೇವೆ", "ಬ್ಯಾಂಕ್ ಅಧಿಕಾರಿ ಮಾತನಾಡುತ್ತಿದ್ದೇನೆ",
            "ಆರ್‌ಬಿಐ ಅಧಿಕಾರಿ", "ಸರ್ಕಾರಿ ಅಧಿಕಾರಿ ಮಾತನಾಡುತ್ತಿದ್ದೇನೆ",
            "ಪೊಲೀಸ್ ಅಧಿಕಾರಿ ಮಾತನಾಡುತ್ತಿದ್ದೇನೆ", "ವಿದ್ಯುತ್ ಇಲಾಖೆಯಿಂದ ಕರೆ",
            "ಆದಾಯ ತೆರಿಗೆ ಇಲಾಖೆಯಿಂದ ಕರೆ", "ಡೆಲಿವರಿ ವಿಭಾಗದಿಂದ ಕರೆ"
        ]
    },
    "credential_request": {
        "en": [
            "share your otp", "send your otp", "tell me your otp",
            "tell us your otp", "reply with your otp", "provide your otp",
            "enter your otp", "share otp", "send otp", "tell otp",
            "share your pin", "send your pin", "tell me your pin",
            "enter your pin", "enter your upi pin", "share your upi pin",
            "tell me your password",
            "share your password", "send your password", "provide your cvv",
            "share your cvv", "send your card details", "share your card details",
            "enter otp to receive", "enter your pin to receive"
        ],
        "hi": [
            "ओटीपी बताएं", "ओटीपी भेजें", "ओटीपी साझा करें", "ओटीपी शेयर करें",
            "ओटीपी डालें", "ओटीपी दर्ज करें", "पिन बताएं", "पिन भेजें",
            "पिन साझा करें", "पिन डालें", "पासवर्ड बताएं", "पासवर्ड भेजें",
            "सीवीवी बताएं", "कार्ड की जानकारी भेजें", "कार्ड विवरण साझा करें",
            "पैसे पाने के लिए पिन डालें", "पैसे पाने के लिए ओटीपी डालें",
            "otp भेजें", "otp बताएं", "otp साझा करें", "otp डालें",
            "pin भेजें", "pin बताएं", "pin डालें"
        ],
        "kn": [
            "ಒಟಿಪಿ ಹೇಳಿ", "ಒಟಿಪಿ ಕಳುಹಿಸಿ", "ಒಟಿಪಿ ಹಂಚಿಕೊಳ್ಳಿ", "ಒಟಿಪಿ ನಮೂದಿಸಿ",
            "ಪಿನ್ ಹೇಳಿ", "ಪಿನ್ ಕಳುಹಿಸಿ", "ಪಿನ್ ಹಂಚಿಕೊಳ್ಳಿ", "ಪಿನ್ ನಮೂದಿಸಿ",
            "ಪಾಸ್‌ವರ್ಡ್ ಹೇಳಿ", "ಪಾಸ್‌ವರ್ಡ್ ಕಳುಹಿಸಿ", "ಸಿವಿವಿ ಹೇಳಿ",
            "ಕಾರ್ಡ್ ವಿವರಗಳನ್ನು ಕಳುಹಿಸಿ", "ಹಣ ಪಡೆಯಲು ಪಿನ್ ನಮೂದಿಸಿ",
            "ಹಣ ಪಡೆಯಲು ಒಟಿಪಿ ನಮೂದಿಸಿ", "otp ಹೇಳಿ", "otp ಕಳುಹಿಸಿ",
            "otp ಹಂಚಿಕೊಳ್ಳಿ", "otp ನಮೂದಿಸಿ", "pin ಹೇಳಿ", "pin ಕಳುಹಿಸಿ",
            "pin ಹಂಚಿಕೊಳ್ಳಿ", "pin ನಮೂದಿಸಿ"
        ]
    },
    "payment_pressure": {
        "en": [
            "pay now", "send money", "send payment",
            "transfer the money", "transfer money",
            "make the payment now", "pay the fee", "pay a processing fee",
            "pay processing fee",
            "payment is required", "approve the payment", "pay to receive",
            "accept the collect request", "approve the collect request"
        ],
        "hi": [
            "पैसे भेजें", "रकम ट्रांसफर करें", "भुगतान अभी करें",
            "अभी भुगतान करें", "फीस जमा करें", "प्रोसेसिंग शुल्क भरें",
            "भुगतान मंजूर करें", "कलेक्ट रिक्वेस्ट स्वीकार करें",
            "यूपीआई अनुरोध मंजूर करें"
        ],
        "kn": [
            "ಹಣ ಕಳುಹಿಸಿ", "ಹಣ ವರ್ಗಾಯಿಸಿ", "ಈಗ ಪಾವತಿಸಿ", "ಶುಲ್ಕ ಪಾವತಿಸಿ",
            "ಪ್ರಕ್ರಿಯಾ ಶುಲ್ಕ ಪಾವತಿಸಿ", "ಪಾವತಿಯನ್ನು ಅನುಮೋದಿಸಿ",
            "ಕಲೆಕ್ಟ್ ವಿನಂತಿ ಒಪ್ಪಿಕೊಳ್ಳಿ", "ಯುಪಿಐ ವಿನಂತಿ ಅನುಮೋದಿಸಿ"
        ]
    },
    "suspicious_intent": {
        "en": [
            "pay a fee to claim", "pay to release your account",
            "send money to unlock", "pay to receive your refund",
            "send money to receive", "scan and pay to receive",
            "verify by sharing", "processing fee to claim",
            "fee to release your prize", "send your otp to verify",
            "share your otp to verify", "send your pin to verify",
            "otp and upi pin to verify"
        ],
        "hi": [
            "इनाम पाने के लिए शुल्क भेजें", "रिफंड पाने के लिए भुगतान करें",
            "खाता खोलने के लिए पैसे भेजें", "पुष्टि के लिए ओटीपी साझा करें",
            "पैसे पाने के लिए भुगतान करें", "पुरस्कार लेने के लिए फीस दें"
        ],
        "kn": [
            "ಬಹುಮಾನ ಪಡೆಯಲು ಶುಲ್ಕ ಕಳುಹಿಸಿ", "ಮರುಪಾವತಿ ಪಡೆಯಲು ಪಾವತಿಸಿ",
            "ಖಾತೆ ತೆರೆಯಲು ಹಣ ಕಳುಹಿಸಿ", "ಪರಿಶೀಲನೆಗೆ ಒಟಿಪಿ ಹಂಚಿಕೊಳ್ಳಿ",
            "ಹಣ ಪಡೆಯಲು ಪಾವತಿಸಿ"
        ]
    },
    "lottery_prize_scam": {
        "en": [
            "you have won", "you've won", "you won a lottery",
            "won a lottery", "won a prize", "lottery winner",
            "selected for a prize", "claim your prize", "prize money is waiting",
            "won a reward"
        ],
        "hi": [
            "आपने लॉटरी जीती", "इनाम जीत चुके हैं", "इनाम जीता है",
            "पुरस्कार के लिए चुने गए", "लॉटरी विजेता", "इनाम पाने का दावा करें"
        ],
        "kn": [
            "ಲಾಟರಿ ಗೆದ್ದಿದ್ದೀರಿ", "ಬಹುಮಾನ ಗೆದ್ದಿದ್ದೀರಿ",
            "ಬಹುಮಾನಕ್ಕೆ ಆಯ್ಕೆಯಾಗಿದ್ದೀರಿ", "ಬಹುಮಾನ ಪಡೆಯಲು",
            "ಲಾಟರಿ ವಿಜೇತರು"
        ]
    },
    "refund_reward_scam": {
        "en": [
            "claim your refund", "refund is waiting", "refund will expire",
            "claim your cashback", "cashback claim", "refund link",
            "get your refund now", "receive your refund", "reward is pending"
        ],
        "hi": [
            "रिफंड पाने के लिए", "कैशबैक पाने के लिए", "रिफंड लेने के लिए लिंक",
            "रिफंड का दावा करें", "कैशबैक का दावा करें", "रिफंड रुक जाएगा"
        ],
        "kn": [
            "ಮರುಪಾವತಿ ಪಡೆಯಲು", "ಕ್ಯಾಶ್‌ಬ್ಯಾಕ್ ಪಡೆಯಲು", "ರಿಫಂಡ್ ಪಡೆಯಲು",
            "ಮರುಪಾವತಿ ಕ್ಲೇಮ್ ಮಾಡಿ", "ಬಹುಮಾನ ಬಾಕಿಯಿದೆ"
        ]
    },
    "suspicious_link": {
        "en": [
            "click the link", "open this link", "use this link",
            "visit this link", "tap the link", "link to verify",
            "link below to update", "open the link to pay"
        ],
        "hi": [
            "इस लिंक पर क्लिक करें", "लिंक खोलें", "नीचे दिए लिंक पर जाएं",
            "लिंक से सत्यापन करें", "भुगतान के लिए लिंक खोलें"
        ],
        "kn": [
            "ಈ ಲಿಂಕ್ ಕ್ಲಿಕ್ ಮಾಡಿ", "ಲಿಂಕ್ ತೆರೆಯಿರಿ", "ಕೆಳಗಿನ ಲಿಂಕ್ ತೆರೆಯಿರಿ",
            "ಲಿಂಕ್ ಮೂಲಕ ಪರಿಶೀಲಿಸಿ", "ಪಾವತಿಸಲು ಲಿಂಕ್ ತೆರೆಯಿರಿ"
        ]
    },
    "callback_request": {
        "en": [
            "call this number", "call back on this number",
            "call the number in this message", "call our personal number",
            "call the number below"
        ],
        "hi": [
            "इस नंबर पर कॉल करें", "दिए गए नंबर पर फोन करें",
            "नीचे दिए नंबर पर कॉल करें", "इसी नंबर पर वापस फोन करें"
        ],
        "kn": [
            "ಈ ಸಂಖ್ಯೆಗೆ ಕರೆ ಮಾಡಿ", "ಈ ಸಂದೇಶದಲ್ಲಿರುವ ಸಂಖ್ಯೆಗೆ ಕರೆ ಮಾಡಿ",
            "ಕೆಳಗಿನ ಸಂಖ್ಯೆಗೆ ಕರೆ ಮಾಡಿ", "ಈ ಸಂಖ್ಯೆಗೆ ಮರಳಿ ಕರೆ ಮಾಡಿ"
        ]
    },
    "remote_access": {
        "en": [
            "install anydesk", "install teamviewer", "install a remote access app",
            "install remote support app", "give us remote access",
            "allow remote access to your phone"
        ],
        "hi": [
            "एनीडेस्क इंस्टॉल करें", "टीमव्यूअर इंस्टॉल करें",
            "रिमोट एक्सेस ऐप इंस्टॉल करें", "फोन का रिमोट एक्सेस दें",
            "रिमोट सपोर्ट ऐप इंस्टॉल करें"
        ],
        "kn": [
            "ಅನಿಡೆಸ್ಕ್ ಇನ್‌ಸ್ಟಾಲ್ ಮಾಡಿ", "ಟೀಮ್‌ವ್ಯೂವರ್ ಇನ್‌ಸ್ಟಾಲ್ ಮಾಡಿ",
            "ರಿಮೋಟ್ ಆಕ್ಸೆಸ್ ಆ್ಯಪ್ ಇನ್‌ಸ್ಟಾಲ್ ಮಾಡಿ",
            "ಫೋನ್‌ಗೆ ರಿಮೋಟ್ ಪ್ರವೇಶ ನೀಡಿ", "ರಿಮೋಟ್ ಸಪೋರ್ಟ್ ಆ್ಯಪ್ ಇನ್‌ಸ್ಟಾಲ್ ಮಾಡಿ"
        ]
    },
    "screen_sharing": {
        "en": [
            "share your screen", "turn on screen sharing",
            "allow us to see your screen", "grant device access",
            "share your phone screen"
        ],
        "hi": [
            "स्क्रीन शेयर करें", "स्क्रीन साझा करें",
            "हमें आपकी स्क्रीन देखने दें", "फोन का एक्सेस दें"
        ],
        "kn": [
            "ಸ್ಕ್ರೀನ್ ಹಂಚಿಕೊಳ್ಳಿ", "ಪರದೆಯನ್ನು ಹಂಚಿಕೊಳ್ಳಿ",
            "ನಿಮ್ಮ ಪರದೆ ನೋಡಲು ಅನುಮತಿಸಿ", "ಸಾಧನದ ಪ್ರವೇಶ ನೀಡಿ"
        ]
    },
    "upi_payment_manipulation": {
        "en": [
            "accept the upi collect request to receive", "approve collect to receive",
            "approve this upi collect request to receive",
            "scan this qr to receive money", "enter your upi pin to receive money",
            "upi pin to receive money", "approve this request to get a refund"
        ],
        "hi": [
            "पैसे पाने के लिए कलेक्ट अनुरोध स्वीकार करें",
            "रिफंड पाने के लिए यूपीआई अनुरोध मंजूर करें",
            "पैसे पाने के लिए यह क्यूआर स्कैन करें",
            "रिफंड के लिए यह भुगतान अनुरोध स्वीकार करें"
        ],
        "kn": [
            "ಹಣ ಪಡೆಯಲು ಕಲೆಕ್ಟ್ ವಿನಂತಿ ಒಪ್ಪಿಕೊಳ್ಳಿ",
            "ಮರುಪಾವತಿ ಪಡೆಯಲು ಯುಪಿಐ ವಿನಂತಿ ಒಪ್ಪಿಕೊಳ್ಳಿ",
            "ಹಣ ಪಡೆಯಲು ಈ ಕ್ಯೂಆರ್ ಸ್ಕ್ಯಾನ್ ಮಾಡಿ",
            "ರಿಫಂಡ್ ಪಡೆಯಲು ಈ ಪಾವತಿ ವಿನಂತಿ ಒಪ್ಪಿಕೊಳ್ಳಿ"
        ]
    },
    "delivery_fee_request": {
        "en": [
            "pay a redelivery fee", "pay the delivery fee to release",
            "pay a small delivery fee", "delivery failed pay the fee"
        ],
        "hi": [
            "दोबारा डिलीवरी के लिए शुल्क दें", "पार्सल पाने के लिए डिलीवरी फीस दें",
            "डिलीवरी शुल्क जमा करें",
            "डिलीवरी फिर से भेजने के लिए शुल्क जमा करें"
        ],
        "kn": [
            "ಮರು ವಿತರಣೆಗೆ ಶುಲ್ಕ ಪಾವತಿಸಿ", "ಪಾರ್ಸೆಲ್ ಪಡೆಯಲು ಡೆಲಿವರಿ ಶುಲ್ಕ ಪಾವತಿಸಿ",
            "ವಿತರಣಾ ಶುಲ್ಕ ಪಾವತಿಸಿ"
        ]
    }
}

# Keep the original public mapping available to existing imports while the
# detector uses language-grouped, action-oriented phrase rules.
SIGNAL_KEYWORDS: Dict[str, List[str]] = {
    signal: [phrase for phrases in languages.values() for phrase in phrases]
    for signal, languages in SIGNAL_PATTERNS.items()
}

SIGNAL_WEIGHTS = {
    "urgent_language": 15,
    "account_threat": 30,
    "kyc_pressure": 25,
    "impersonation": 25,
    "credential_request": 40,
    "payment_pressure": 25,
    "suspicious_intent": 30,
    "lottery_prize_scam": 25,
    "refund_reward_scam": 25,
    "suspicious_link": 20,
    "callback_request": 20,
    "remote_access": 40,
    "screen_sharing": 35,
    "upi_payment_manipulation": 40,
    "delivery_fee_request": 25
}

SIGNAL_GROUPS = (
    ("pressure", ("urgent_language", "account_threat", "kyc_pressure")),
    ("identity", ("impersonation",)),
    ("credentials", ("credential_request",)),
    ("money_action", (
        "payment_pressure", "suspicious_intent", "upi_payment_manipulation",
        "delivery_fee_request"
    )),
    ("lure", ("lottery_prize_scam", "refund_reward_scam")),
    ("route", ("suspicious_link", "callback_request")),
    ("device_access", ("remote_access", "screen_sharing"))
)

SIGNAL_REASONS = {
    "urgent_language": "The message pressures you to act quickly.",
    "account_threat": "The message threatens to block or suspend an account.",
    "kyc_pressure": "The message asks you to complete or update KYC.",
    "impersonation": "The sender claims to represent a bank, government office, or service.",
    "credential_request": "The message asks you to share a password, OTP, PIN, or card security detail.",
    "payment_pressure": "The message asks you to send or approve a payment.",
    "suspicious_intent": "The message ties a payment or secret to a refund, prize, verification, or account access.",
    "lottery_prize_scam": "The message claims you won a prize or lottery.",
    "refund_reward_scam": "The message uses a refund, cashback, or reward claim to prompt action.",
    "suspicious_link": "The message directs you to a link to take an account or payment action.",
    "callback_request": "The message asks you to call a number supplied by the sender.",
    "remote_access": "The message asks you to install or allow remote access software.",
    "screen_sharing": "The message asks you to share your screen or grant device access.",
    "upi_payment_manipulation": "The message presents a payment approval or UPI PIN as a way to receive money.",
    "delivery_fee_request": "The message asks for a delivery fee through an unverified payment route."
}

_CREDENTIAL_NEGATIONS = {
    "en": [
        "never", "do not", "don t", "do not share", "don t share",
        "do not tell", "don t tell", "do not give"
    ],
    "hi": [
        "किसी को न बताएं", "कभी न बताएं", "कभी साझा न करें",
        "किसी के साथ साझा न करें", "किसी को मत बताएं"
    ],
    "kn": [
        "ಯಾರಿಗೂ ಹೇಳಬೇಡಿ", "ಯಾರೊಂದಿಗೂ ಹಂಚಿಕೊಳ್ಳಬೇಡಿ",
        "ಹಂಚಿಕೊಳ್ಳಬೇಡಿ", "ಹೇಳಬೇಡಿ"
    ]
}

_SAFE_PAYMENT_CREDENTIAL_CONTEXTS = {
    "en": ["enter your pin to pay", "enter your upi pin to pay"],
    "hi": ["भुगतान करने के लिए पिन डालें"],
    "kn": [
        "ತಾವೇ ಪಾವತಿಸಲು pin ನಮೂದಿಸಿ", "ಪಾವತಿಸಲು pin ನಮೂದಿಸಿ",
        "ತಾವೇ ಪಾವತಿಸಲು ಪಿನ್ ನಮೂದಿಸಿ", "ಪಾವತಿಸಲು ಪಿನ್ ನಮೂದಿಸಿ"
    ]
}

_ROUTINE_NOTICE_PATTERNS = {
    "en": [
        "was debited from your account", "was credited to your account",
        "you received rs", "payment was successful",
        "your electricity bill is",
        "your order has been delivered successfully",
        "your parcel is out for delivery", "no payment is due to the courier"
    ],
    "hi": [
        "रुपये जमा हुए", "सफल हुआ", "पार्सल आज शाम",
        "डिलीवरी के समय किसी भुगतान की जरूरत नहीं है"
    ],
    "kn": [
        "ಕಡಿತವಾಗಿದೆ", "ಪಾವತಿ ಯಶಸ್ವಿಯಾಗಿದೆ", "ಪಾರ್ಸೆಲ್ ಇಂದು",
        "ವಿತರಣೆಗೆ ಯಾವುದೇ ಶುಲ್ಕ ಬಾಕಿ ಇಲ್ಲ",
        "ತಾವೇ ಪಾವತಿಸಲು pin ನಮೂದಿಸಿ", "ತಾವೇ ಪಾವತಿಸಲು ಪಿನ್ ನಮೂದಿಸಿ"
    ]
}

_URL_PATTERN = re.compile(r"(?:https?://|www\.)[^\s<>()]+", re.IGNORECASE)


def contains_url(text: str) -> bool:
    """Return whether text contains a URL, without claiming to assess it."""
    return bool(_URL_PATTERN.search(text))


def contains_qr_reference(text: str) -> bool:
    """Detect QR mentions in text without decoding or assessing QR content."""
    tokens = normalize_text(text).split()
    return any(
        _contains_phrase(tokens, phrase)
        for phrase in ("qr", "qr code", "क्यूआर", "ಕ್ಯೂಆರ್")
    )


def normalize_text(text: str) -> str:
    """Normalize text without discarding Unicode letters or combining marks."""
    normalized = unicodedata.normalize("NFKC", text).casefold()
    characters = []
    for character in normalized:
        category = unicodedata.category(character)
        if category == "Cf":
            continue
        if category[0] in ("L", "N", "M") or character.isspace():
            characters.append(character if not character.isspace() else " ")
        else:
            characters.append(" ")
    return re.sub(r"\s+", " ", "".join(characters)).strip()


def _contains_phrase(tokens: Sequence[str], phrase: str) -> bool:
    phrase_tokens = normalize_text(phrase).split()
    if not phrase_tokens or len(phrase_tokens) > len(tokens):
        return False
    width = len(phrase_tokens)
    return any(
        list(tokens[index:index + width]) == phrase_tokens
        for index in range(len(tokens) - width + 1)
    )


def _has_unnegated_phrase(
    tokens: Sequence[str],
    phrases: Iterable[str],
    negations: Iterable[str]
) -> bool:
    phrase_tokens = [normalize_text(phrase).split() for phrase in phrases]
    negation_tokens = [normalize_text(phrase).split() for phrase in negations]
    for target in phrase_tokens:
        if not target:
            continue
        width = len(target)
        for start in range(len(tokens) - width + 1):
            if list(tokens[start:start + width]) != target:
                continue
            preceding = tokens[max(0, start - 5):start]
            following = tokens[start + width:start + width + 3]
            is_negated = any(
                _contains_phrase(preceding, " ".join(negation))
                or _contains_phrase(following, " ".join(negation))
                for negation in negation_tokens
            )
            if not is_negated:
                return True
    return False


def detect_signals(text: str) -> List[str]:
    """Extract unique actionable scam indicators using Unicode-aware phrases."""
    normalized = normalize_text(text)
    tokens = normalized.split()
    detected = set()
    safe_payment_context = any(
        _contains_phrase(tokens, phrase)
        for phrases in _SAFE_PAYMENT_CREDENTIAL_CONTEXTS.values()
        for phrase in phrases
    )
    other_warning_context = any(
        _contains_phrase(tokens, phrase)
        for signal, languages in SIGNAL_PATTERNS.items()
        if signal != "credential_request"
        for phrases in languages.values()
        for phrase in phrases
    )

    for signal, languages in SIGNAL_PATTERNS.items():
        phrases = [phrase for values in languages.values() for phrase in values]
        if signal == "credential_request":
            negations = [
                phrase for values in _CREDENTIAL_NEGATIONS.values()
                for phrase in values
            ]
            matched = _has_unnegated_phrase(tokens, phrases, negations)
            if safe_payment_context and not other_warning_context:
                matched = False
        else:
            matched = any(_contains_phrase(tokens, phrase) for phrase in phrases)
        if matched:
            detected.add(signal)

    has_url = contains_url(text)
    has_link_instruction = "suspicious_link" in detected
    has_sensitive_action = bool(
        detected.intersection({
            "account_threat", "kyc_pressure", "credential_request",
            "payment_pressure", "suspicious_intent", "refund_reward_scam",
            "delivery_fee_request", "upi_payment_manipulation"
        })
    )
    if has_url and (has_link_instruction or has_sensitive_action):
        detected.add("suspicious_link")

    return sorted(detected)


def _has_routine_notice_context(message: str) -> bool:
    tokens = normalize_text(message).split()
    return any(
        _contains_phrase(tokens, phrase)
        for phrases in _ROUTINE_NOTICE_PATTERNS.values()
        for phrase in phrases
    )


def score_message(signals: List[str]) -> int:
    """Score independent evidence groups once, avoiding related-signal stacking."""
    unique_signals = set(signals)
    return min(100, sum(
        max(
            (SIGNAL_WEIGHTS[signal] for signal in group if signal in unique_signals),
            default=0
        )
        for _, group in SIGNAL_GROUPS
    ))


def map_score_to_risk(score: int) -> Tuple[str, str]:
    """Map numeric evidence strength to the stable API risk labels."""
    if score < 30:
        return "SAFE", "PROCEED"
    if score < 60:
        return "SUSPICIOUS", "VERIFY"
    return "HIGH_RISK", "STOP"


def _has_high_risk_combination(signals: set) -> bool:
    credential_context = {
        "account_threat", "kyc_pressure", "impersonation", "urgent_language",
        "payment_pressure", "suspicious_intent", "upi_payment_manipulation"
    }
    if "credential_request" in signals and signals.intersection(credential_context):
        return True

    device_context = {
        "impersonation", "account_threat", "urgent_language",
        "payment_pressure", "suspicious_link", "callback_request"
    }
    if signals.intersection({"remote_access", "screen_sharing"}) and signals.intersection(device_context):
        return True

    lure_signals = {"lottery_prize_scam", "refund_reward_scam"}
    action_signals = {
        "payment_pressure", "suspicious_intent", "credential_request",
        "upi_payment_manipulation", "delivery_fee_request"
    }
    if signals.intersection(lure_signals) and signals.intersection(action_signals):
        return True

    if (
        "delivery_fee_request" in signals
        and signals.intersection({"suspicious_link", "urgent_language", "callback_request"})
    ):
        return True

    return "upi_payment_manipulation" in signals and bool(
        signals.intersection({
            "urgent_language", "impersonation", "account_threat",
            "refund_reward_scam", "credential_request"
        })
    )


def generate_reasons(signals: List[str]) -> List[str]:
    """Generate concise reasons for extracted signals."""
    return [SIGNAL_REASONS[signal] for signal in signals if signal in SIGNAL_REASONS]


def analyze_message(message: str) -> Dict[str, Any]:
    """Analyze a message with deterministic phrase and context rules."""
    if not message or not message.strip():
        return {
            "score": 0,
            "signals": [],
            "reasons": [
                "No message text was provided, so the content could not be assessed."
            ],
            "risk_level": "SUSPICIOUS",
            "recommendation": "VERIFY"
        }

    signals = detect_signals(message)
    score = score_message(signals)

    if not signals and _has_routine_notice_context(message):
        risk_level, recommendation = "SAFE", "PROCEED"
    elif not signals:
        risk_level, recommendation = "SUSPICIOUS", "VERIFY"
    elif _has_high_risk_combination(set(signals)) or score >= 60:
        risk_level, recommendation = "HIGH_RISK", "STOP"
    else:
        risk_level, recommendation = "SUSPICIOUS", "VERIFY"

    reasons = generate_reasons(signals)
    if not signals:
        reasons.append(
            "No known warning pattern was detected. This automated check cannot guarantee safety."
        )

    return {
        "score": score,
        "signals": signals,
        "reasons": reasons,
        "risk_level": risk_level,
        "recommendation": recommendation
    }
