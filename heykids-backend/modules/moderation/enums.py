from django.db import models


class DeliveryDecision(models.TextChoices):
    ALLOW = "ALLOW", "Allow"
    ALLOW_WITH_FLAG = "ALLOW_WITH_FLAG", "Allow with flag"
    BLOCK = "BLOCK", "Block"


class ProtectionLevel(models.TextChoices):
    NONE = "NONE", "None"
    ORDINARY_SIGNAL = "ORDINARY_SIGNAL", "Ordinary signal"
    PRIORITY_SIGNAL = "PRIORITY_SIGNAL", "Priority signal"


class PolicyScope(models.TextChoices):
    CHILD_TO_CHILD = "CHILD_TO_CHILD", "Child to child"
    CHILD_TO_GUARDIAN = "CHILD_TO_GUARDIAN", "Child to guardian"
    GUARDIAN_TO_CHILD = "GUARDIAN_TO_CHILD", "Guardian to child"
    CHILD_TO_AUTHORIZED_ADULT = (
        "CHILD_TO_AUTHORIZED_ADULT",
        "Child to authorized adult",
    )
    AUTHORIZED_ADULT_TO_CHILD = (
        "AUTHORIZED_ADULT_TO_CHILD",
        "Authorized adult to child",
    )


class ModerationCategory(models.TextChoices):
    VERBAL_AGGRESSION = "VERBAL_AGGRESSION", "Verbal aggression"
    THREATS_AND_INTIMIDATION = (
        "THREATS_AND_INTIMIDATION",
        "Threats and intimidation",
    )
    PERSONAL_INFORMATION = (
        "PERSONAL_INFORMATION",
        "Personal information",
    )
    MEETING_REQUEST = "MEETING_REQUEST", "Meeting request"
    SEXUAL_CONTENT = "SEXUAL_CONTENT", "Sexual content"
    CHILD_VULNERABILITY = (
        "CHILD_VULNERABILITY",
        "Child vulnerability",
    )
