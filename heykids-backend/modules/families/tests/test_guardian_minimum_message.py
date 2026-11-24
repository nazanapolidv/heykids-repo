"""Regresión del mensaje de continuidad de tutela."""

from django.test import SimpleTestCase

from modules.families.exceptions import (
    GuardianMinimumRequiredError,
)


class GuardianMinimumMessageTests(SimpleTestCase):
    def test_message_is_clear_and_preserves_policy(self):
        message = str(GuardianMinimumRequiredError())

        self.assertIn("al menos dos tutores", message)
        self.assertIn("tutor principal", message)
        self.assertNotIn("PRIMARY", message)
        self.assertNotIn("procedimiento extraordinario", message)
