from django.db import models


class RiskPerspectiveRole(models.TextChoices):
    SELF_REPORTED = "SELF_REPORTED", "Self reported"
    TARGET = "TARGET", "Target"
    ACTOR = "ACTOR", "Actor"
    INVOLVED = "INVOLVED", "Involved"


class RiskCorrelationFamily(models.TextChoices):
    VERBAL_AGGRESSION = "VERBAL_AGGRESSION", "Verbal aggression"
    DIRECT_THREAT = "DIRECT_THREAT", "Direct threat"
    PERSONAL_INFORMATION = (
        "PERSONAL_INFORMATION",
        "Personal information",
    )
    SEXUAL_REQUEST = "SEXUAL_REQUEST", "Sexual request"
    CHILD_VULNERABILITY = (
        "CHILD_VULNERABILITY",
        "Child vulnerability",
    )


class RiskOutcome(models.TextChoices):
    NO_ESCALATION = "NO_ESCALATION", "No escalation"
    ESCALATED = "ESCALATED", "Escalated"
