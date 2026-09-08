from django.test import SimpleTestCase

from modules.contacts.api.serializers import (
    AliasDiscoveryInputSerializer,
    ContactBlockInputSerializer,
    ContactRequestByAliasInputSerializer,
    ContactRequestByQRInputSerializer,
    EmptyInputSerializer,
    QRTokenInputSerializer,
)
from modules.contacts.models import ContactBlockReason


class ContactAPIInputSerializerTests(SimpleTestCase):
    def test_input_001_alias_is_normalized_exactly(self):
        serializer = AliasDiscoveryInputSerializer(
            data={"alias": "  Nino.Ejemplo  "}
        )

        self.assertTrue(serializer.is_valid(), serializer.errors)
        self.assertEqual(
            serializer.validated_data["alias"],
            "nino.ejemplo",
        )

    def test_input_002_alias_rejects_blank_and_overlong_values(self):
        for alias in ("", "   ", "a" * 31):
            with self.subTest(alias=alias):
                serializer = AliasDiscoveryInputSerializer(
                    data={"alias": alias}
                )
                self.assertFalse(serializer.is_valid())

    def test_input_003_request_by_alias_rejects_internal_fields(self):
        serializer = ContactRequestByAliasInputSerializer(
            data={
                "alias": "otro.nino",
                "target_id": "no-debe-ser-aceptado",
                "status": "APPROVED",
            }
        )

        self.assertFalse(serializer.is_valid())
        self.assertIn("non_field_errors", serializer.errors)

    def test_input_004_qr_token_is_input_only(self):
        serializer = QRTokenInputSerializer(
            data={"raw_token": "  opaque-token  "}
        )

        self.assertTrue(serializer.is_valid(), serializer.errors)
        self.assertEqual(
            serializer.validated_data["raw_token"],
            "opaque-token",
        )

        self.assertNotIn("raw_token", serializer.data)

    def test_input_005_qr_rejects_invalid_payloads(self):
        cases = (
            {"raw_token": ""},
            {"raw_token": "   "},
            {"raw_token": "x" * 129},
            {"raw_token": ["not", "a", "string"]},
            {
                "raw_token": "opaque-token",
                "target_id": "forbidden",
            },
        )

        for payload in cases:
            with self.subTest(payload=payload):
                serializer = ContactRequestByQRInputSerializer(
                    data=payload
                )
                self.assertFalse(serializer.is_valid())

    def test_input_006_block_reason_defaults_to_not_specified(self):
        serializer = ContactBlockInputSerializer(data={})

        self.assertTrue(serializer.is_valid(), serializer.errors)
        self.assertEqual(
            serializer.validated_data["reason"],
            ContactBlockReason.NOT_SPECIFIED,
        )

    def test_input_007_block_accepts_only_defined_reasons(self):
        for reason in ContactBlockReason.values:
            with self.subTest(reason=reason):
                serializer = ContactBlockInputSerializer(
                    data={"reason": reason}
                )
                self.assertTrue(
                    serializer.is_valid(),
                    serializer.errors,
                )

        invalid = ContactBlockInputSerializer(
            data={"reason": "CUSTOM_FREE_TEXT"}
        )
        self.assertFalse(invalid.is_valid())

    def test_input_008_empty_actions_reject_extra_fields(self):
        valid = EmptyInputSerializer(data={})
        self.assertTrue(valid.is_valid(), valid.errors)

        invalid = EmptyInputSerializer(
            data={"resolved_by": "otro-usuario"}
        )
        self.assertFalse(invalid.is_valid())
        self.assertIn(
            "non_field_errors",
            invalid.errors,
        )
