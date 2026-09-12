import uuid

from django.test import SimpleTestCase

from modules.messaging.validation import (
    MessageInputValidationError,
    normalize_client_message_id,
    normalize_message_body,
)


class MessageValidationTests(SimpleTestCase):
    def test_validation_001_normalizes_unicode_to_nfc(self):
        decomposed = "Cafe\u0301"

        self.assertEqual(
            normalize_message_body(decomposed),
            "Café",
        )

    def test_validation_002_normalizes_line_endings(self):
        self.assertEqual(
            normalize_message_body(
                "uno\r\ndos\rtres"
            ),
            "uno\ndos\ntres",
        )

    def test_validation_003_preserves_spaces_and_case(self):
        body = "  HoLa Mundo  "

        self.assertEqual(
            normalize_message_body(body),
            body,
        )

    def test_validation_004_rejects_empty_body(self):
        with self.assertRaises(
            MessageInputValidationError
        ):
            normalize_message_body("")

    def test_validation_005_rejects_whitespace_only(self):
        with self.assertRaises(
            MessageInputValidationError
        ):
            normalize_message_body(
                " \n\t "
            )

    def test_validation_006_rejects_more_than_2000_characters(
        self,
    ):
        with self.assertRaises(
            MessageInputValidationError
        ):
            normalize_message_body(
                "a" * 2001
            )

    def test_validation_007_accepts_exactly_2000_characters(
        self,
    ):
        body = "😀" * 2000

        self.assertEqual(
            normalize_message_body(body),
            body,
        )

    def test_validation_008_rejects_non_string_body(self):
        with self.assertRaises(
            MessageInputValidationError
        ):
            normalize_message_body(123)

    def test_validation_009_normalizes_client_message_uuid(
        self,
    ):
        value = uuid.uuid4()

        self.assertEqual(
            normalize_client_message_id(str(value)),
            value,
        )

    def test_validation_010_rejects_invalid_client_message_uuid(
        self,
    ):
        with self.assertRaises(
            MessageInputValidationError
        ):
            normalize_client_message_id(
                "not-a-uuid"
            )
