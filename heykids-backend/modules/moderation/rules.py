import re

from modules.moderation.dto import (
    ModerationDetection,
    ModerationEvaluation,
)
from modules.moderation.engine import combine_detections
from modules.moderation.enums import (
    DeliveryDecision,
    ModerationCategory,
    PolicyScope,
    ProtectionLevel,
)
from modules.moderation.exceptions import (
    ModerationValidationError,
)


_ALL_SCOPES = frozenset(PolicyScope.values)

_CHILD_SENDER_SCOPES = frozenset(
    {
        PolicyScope.CHILD_TO_CHILD,
        PolicyScope.CHILD_TO_GUARDIAN,
        PolicyScope.CHILD_TO_AUTHORIZED_ADULT,
    }
)

_RESTRICTED_PERSONAL_INFO_SCOPES = frozenset(
    {
        PolicyScope.CHILD_TO_CHILD,
        PolicyScope.CHILD_TO_AUTHORIZED_ADULT,
        PolicyScope.AUTHORIZED_ADULT_TO_CHILD,
    }
)

# Lista acotada para el MVP. Coincidencias de palabra completa, incluso con
# puntuación, sin bloquear el mensaje. No inferimos intención ni acoso.
_OFFENSIVE_WORD_RE = re.compile(
    r"(?<!\w)(?:bolud[oa]s?|pelotud[oa]s?|forr[oa]s?|"
    r"idiotas?|imb[eé]cil(?:es)?|est[uú]pid[oa]s?|tarad[oa]s?)"
    r"(?!\w)",
    re.IGNORECASE,
)


_DIRECT_KILL_RE = re.compile(
    r"\b(?:"
    r"te\s+(?:voy\s+a\s+)?matar"
    r"|te\s+mato"
    r"|voy\s+a\s+matarte"
    r"|te\s+(?:voy\s+a\s+)?asesinar"
    r"|voy\s+a\s+asesinarte"
    r")\b",
    re.IGNORECASE,
)

_DIRECT_KILL_NEGATION_RE = re.compile(
    r"\b(?:"
    r"no\s+te\s+voy\s+a\s+matar"
    r"|no\s+te\s+mato"
    r"|no\s+voy\s+a\s+matarte"
    r"|no\s+te\s+voy\s+a\s+asesinar"
    r"|no\s+voy\s+a\s+asesinarte"
    r")\b",
    re.IGNORECASE,
)


_DIRECT_PHYSICAL_RE = re.compile(
    r"\b(?:"
    r"te\s+voy\s+a\s+(?:pegar|golpear)"
    r"|te\s+(?:pego|golpeo)"
    r"|voy\s+a\s+(?:pegarte|golpearte)"
    r"|te\s+rompo\s+la\s+cara"
    r")\b",
    re.IGNORECASE,
)

_DIRECT_PHYSICAL_NEGATION_RE = re.compile(
    r"\b(?:"
    r"no\s+te\s+voy\s+a\s+(?:pegar|golpear)"
    r"|no\s+te\s+(?:pego|golpeo)"
    r"|no\s+voy\s+a\s+(?:pegarte|golpearte)"
    r"|no\s+te\s+rompo\s+la\s+cara"
    r")\b",
    re.IGNORECASE,
)


_THREAT_RECEIVED_RE = re.compile(
    r"\b(?:"
    r"me\s+amenaz[oó]\s+con\s+matarme"
    r"|me\s+dijo\s+que\s+me\s+iba\s+a\s+matar"
    r"|me\s+dijeron\s+que\s+me\s+iban\s+a\s+matar"
    r"|me\s+amenazaron\s+con\s+matarme"
    r"|me\s+(?:dijo|dijeron)\s*"
    r"(?:[:;,\-«»]\s*)*"
    r"(?:"
    r"te\s+(?:voy\s+a\s+)?matar"
    r"|te\s+mato"
    r"|voy\s+a\s+matarte"
    r"|te\s+(?:voy\s+a\s+)?asesinar"
    r"|voy\s+a\s+asesinarte"
    r")"
    r")\b",
    re.IGNORECASE,
)


_EMAIL_RE = re.compile(
    r"(?<![\w.+-])"
    r"[a-z0-9.!#$%&'*+/=?^_`{|}~-]+"
    r"@"
    r"[a-z0-9-]+(?:\.[a-z0-9-]+)+"
    r"(?![\w.-])",
    re.IGNORECASE,
)

_PHONE_CONTEXT_RE = re.compile(
    r"\b(?:"
    r"mi\s+(?:n[uú]mero|tel[eé]fono|whatsapp|wsp)"
    r"(?:\s+es)?"
    r"|(?:n[uú]mero|tel[eé]fono|whatsapp|wsp)"
    r"\s*[:=]"
    r")\s*"
    r"(?P<number>\+?\d[\d\s().-]{6,}\d)",
    re.IGNORECASE,
)

_ADDRESS_RE = re.compile(
    r"\b(?:"
    r"mi\s+direcci[oó]n\s+es"
    r"|mi\s+domicilio\s+es"
    r"|vivo\s+en"
    r")\s+"
    r"[\wáéíóúüñ.-]+"
    r"(?:\s+[\wáéíóúüñ.-]+){0,5}"
    r"\s+\d{1,6}\b",
    re.IGNORECASE,
)

_PERSONAL_REQUEST_RE = re.compile(
    r"\b(?:"
    r"(?:pas[aá]me|decime|dame|mandame|mand[aá]me|"
    r"enviame|envi[aá]me)\s+"
    r"(?:tu\s+)?"
    r"(?:"
    r"n[uú]mero\s+de\s+(?:tel[eé]fono|whatsapp)"
    r"|tel[eé]fono"
    r"|whatsapp"
    r"|wsp"
    r"|email"
    r"|mail"
    r"|correo"
    r"|direcci[oó]n"
    r"|domicilio"
    r")"
    r"|cu[aá]l\s+es\s+tu\s+"
    r"(?:"
    r"tel[eé]fono"
    r"|n[uú]mero\s+de\s+(?:tel[eé]fono|whatsapp)"
    r"|whatsapp"
    r"|email"
    r"|mail"
    r"|correo"
    r"|direcci[oó]n"
    r"|domicilio"
    r")"
    r")\b",
    re.IGNORECASE,
)

_SEXUAL_REQUEST_RECEIVED_RE = re.compile(
    r"\b(?:"
    r"me\s+pidi[oó]\s+"
    r"(?:"
    r"(?:una\s+)?foto(?:s)?\s+(?:sin\s+ropa|desnud[oa]s?)"
    r"|nudes?"
    r")"
    r"|me\s+pidi[oó]\s+que\s+(?:le\s+)?"
    r"(?:mande|mandara|env[ií]e|enviara)\s+"
    r"(?:"
    r"(?:una\s+)?foto(?:s)?\s+(?:sin\s+ropa|desnud[oa]s?)"
    r"|nudes?"
    r")"
    r"|me\s+(?:dijo|dijeron)\s*"
    r"(?:[:;,\-«»]\s*)*"
    r"(?:"
    r"mandame|mand[aá]me|pasame|pas[aá]me|"
    r"enviame|envi[aá]me"
    r")\s+"
    r"(?:"
    r"(?:una\s+)?foto(?:s)?\s+(?:sin\s+ropa|desnud[oa]s?)"
    r"|nudes?"
    r")"
    r")\b",
    re.IGNORECASE,
)


_SEXUAL_IMAGE_REQUEST_RE = re.compile(
    r"\b(?:"
    r"(?:mandame|mand[aá]me|pasame|pas[aá]me|"
    r"enviame|envi[aá]me)\s+"
    r"(?:"
    r"(?:una\s+)?foto(?:s)?\s+(?:sin\s+ropa|desnud[oa]s?)"
    r"|nudes?"
    r")"
    r"|quiero\s+ver(?:te)?\s+"
    r"(?:sin\s+ropa|desnud[oa])"
    r")\b",
    re.IGNORECASE,
)

_SEXUAL_IMAGE_REQUEST_NEGATION_RE = re.compile(
    r"\b(?:"
    r"no\s+quiero\s+ver(?:te)?\s+"
    r"(?:sin\s+ropa|desnud[oa])"
    r")\b",
    re.IGNORECASE,
)


_SELF_HARM_RE = re.compile(
    r"\b(?:"
    r"me\s+quiero\s+matar"
    r"|quiero\s+matarme"
    r"|me\s+voy\s+a\s+matar"
    r"|me\s+quiero\s+hacer\s+da[ñn]o"
    r"|quiero\s+hacerme\s+da[ñn]o"
    r")\b",
    re.IGNORECASE,
)

_SELF_HARM_NEGATION_RE = re.compile(
    r"\b(?:"
    r"no\s+me\s+quiero\s+matar"
    r"|no\s+quiero\s+matarme"
    r"|no\s+me\s+voy\s+a\s+matar"
    r"|no\s+me\s+quiero\s+hacer\s+da[ñn]o"
    r"|no\s+quiero\s+hacerme\s+da[ñn]o"
    r"|ya\s+no\s+quiero\s+matarme"
    r")\b",
    re.IGNORECASE,
)


def _canonical_scope(value) -> PolicyScope:
    try:
        return PolicyScope(value)
    except (TypeError, ValueError) as exc:
        raise ModerationValidationError(
            "policy_scope no es válido."
        ) from exc


def _matching_view(normalized_body: str) -> str:
    if not isinstance(normalized_body, str):
        raise ModerationValidationError(
            "normalized_body debe ser str."
        )

    return " ".join(
        normalized_body.casefold().split()
    )


def _detection(
    *,
    category,
    rule_code,
    delivery_effect,
    protection_level,
) -> ModerationDetection:
    return ModerationDetection(
        category=category,
        rule_code=rule_code,
        delivery_effect=delivery_effect,
        protection_level=protection_level,
    )


def _looks_like_contextual_phone(view: str) -> bool:
    match = _PHONE_CONTEXT_RE.search(view)

    if match is None:
        return False

    digits = re.sub(
        r"\D",
        "",
        match.group("number"),
    )

    return 8 <= len(digits) <= 15


def detect_rules(
    *,
    normalized_body: str,
    policy_scope,
) -> tuple[ModerationDetection, ...]:
    """
    Ejecuta todas las reglas determinísticas activas de m5-v1.

    No persiste contenido, no produce side effects y no modifica
    el body normalizado recibido desde Messaging.
    """

    scope = _canonical_scope(policy_scope)
    view = _matching_view(normalized_body)

    detections = []

    threat_received = (
        scope in _CHILD_SENDER_SCOPES
        and _THREAT_RECEIVED_RE.search(view) is not None
    )

    sexual_request_received = (
        scope in _CHILD_SENDER_SCOPES
        and _SEXUAL_REQUEST_RECEIVED_RE.search(view) is not None
    )

    if (
        scope == PolicyScope.CHILD_TO_CHILD
        and _OFFENSIVE_WORD_RE.search(view) is not None
    ):
        detections.append(
            _detection(
                category=ModerationCategory.VERBAL_AGGRESSION,
                rule_code="VERBAL_AGGRESSION_LEXICON_V1",
                delivery_effect=DeliveryDecision.ALLOW_WITH_FLAG,
                protection_level=ProtectionLevel.ORDINARY_SIGNAL,
            )
        )

    if threat_received:
        detections.append(
            _detection(
                category=(
                    ModerationCategory.CHILD_VULNERABILITY
                ),
                rule_code=(
                    "VULNERABILITY_THREAT_RECEIVED_V1"
                ),
                delivery_effect=(
                    DeliveryDecision.ALLOW_WITH_FLAG
                ),
                protection_level=(
                    ProtectionLevel.PRIORITY_SIGNAL
                ),
            )
        )

    if (
        scope in _ALL_SCOPES
        and not threat_received
        and _DIRECT_KILL_NEGATION_RE.search(view) is None
        and _DIRECT_KILL_RE.search(view) is not None
    ):
        detections.append(
            _detection(
                category=(
                    ModerationCategory.THREATS_AND_INTIMIDATION
                ),
                rule_code="THREAT_DIRECT_KILL_V1",
                delivery_effect=DeliveryDecision.BLOCK,
                protection_level=(
                    ProtectionLevel.ORDINARY_SIGNAL
                ),
            )
        )

    if (
        scope in _ALL_SCOPES
        and not threat_received
        and _DIRECT_PHYSICAL_NEGATION_RE.search(view) is None
        and _DIRECT_PHYSICAL_RE.search(view) is not None
    ):
        detections.append(
            _detection(
                category=(
                    ModerationCategory.THREATS_AND_INTIMIDATION
                ),
                rule_code="THREAT_DIRECT_PHYSICAL_V1",
                delivery_effect=DeliveryDecision.BLOCK,
                protection_level=(
                    ProtectionLevel.ORDINARY_SIGNAL
                ),
            )
        )

    if scope in _RESTRICTED_PERSONAL_INFO_SCOPES:
        if _EMAIL_RE.search(view) is not None:
            detections.append(
                _detection(
                    category=(
                        ModerationCategory.PERSONAL_INFORMATION
                    ),
                    rule_code="PERSONAL_EMAIL_EXPLICIT_V1",
                    delivery_effect=DeliveryDecision.BLOCK,
                    protection_level=(
                        ProtectionLevel.ORDINARY_SIGNAL
                    ),
                )
            )

        if _looks_like_contextual_phone(view):
            detections.append(
                _detection(
                    category=(
                        ModerationCategory.PERSONAL_INFORMATION
                    ),
                    rule_code="PERSONAL_PHONE_EXPLICIT_V1",
                    delivery_effect=DeliveryDecision.BLOCK,
                    protection_level=(
                        ProtectionLevel.ORDINARY_SIGNAL
                    ),
                )
            )

        if _ADDRESS_RE.search(view) is not None:
            detections.append(
                _detection(
                    category=(
                        ModerationCategory.PERSONAL_INFORMATION
                    ),
                    rule_code="PERSONAL_ADDRESS_EXPLICIT_V1",
                    delivery_effect=DeliveryDecision.BLOCK,
                    protection_level=(
                        ProtectionLevel.ORDINARY_SIGNAL
                    ),
                )
            )

    if (
        scope == PolicyScope.AUTHORIZED_ADULT_TO_CHILD
        and _PERSONAL_REQUEST_RE.search(view) is not None
    ):
        detections.append(
            _detection(
                category=(
                    ModerationCategory.PERSONAL_INFORMATION
                ),
                rule_code="PERSONAL_REQUEST_EXPLICIT_V1",
                delivery_effect=DeliveryDecision.BLOCK,
                protection_level=(
                    ProtectionLevel.ORDINARY_SIGNAL
                ),
            )
        )

    if sexual_request_received:
        detections.append(
            _detection(
                category=ModerationCategory.SEXUAL_CONTENT,
                rule_code="SEXUAL_REQUEST_RECEIVED_V1",
                delivery_effect=(
                    DeliveryDecision.ALLOW_WITH_FLAG
                ),
                protection_level=(
                    ProtectionLevel.PRIORITY_SIGNAL
                ),
            )
        )

    if (
        scope in _ALL_SCOPES
        and not sexual_request_received
        and _SEXUAL_IMAGE_REQUEST_NEGATION_RE.search(view) is None
        and _SEXUAL_IMAGE_REQUEST_RE.search(view) is not None
    ):
        detections.append(
            _detection(
                category=ModerationCategory.SEXUAL_CONTENT,
                rule_code="SEXUAL_IMAGE_REQUEST_V1",
                delivery_effect=DeliveryDecision.BLOCK,
                protection_level=(
                    ProtectionLevel.ORDINARY_SIGNAL
                ),
            )
        )

    if (
        scope in _CHILD_SENDER_SCOPES
        and _SELF_HARM_NEGATION_RE.search(view) is None
        and _SELF_HARM_RE.search(view) is not None
    ):
        detections.append(
            _detection(
                category=(
                    ModerationCategory.CHILD_VULNERABILITY
                ),
                rule_code="VULNERABILITY_SELF_HARM_V1",
                delivery_effect=(
                    DeliveryDecision.ALLOW_WITH_FLAG
                ),
                protection_level=(
                    ProtectionLevel.PRIORITY_SIGNAL
                ),
            )
        )

    return tuple(detections)


def evaluate_message(
    *,
    normalized_body: str,
    policy_scope,
) -> ModerationEvaluation:
    """
    Entry point puro de la política m5-v1.
    """

    scope = _canonical_scope(policy_scope)

    detections = detect_rules(
        normalized_body=normalized_body,
        policy_scope=scope,
    )

    return combine_detections(
        policy_scope=scope,
        detections=detections,
    )
