import base64
from uuid import UUID

from django.test import SimpleTestCase, override_settings

from modules.moderation.exceptions import (
    FingerprintKeyUnavailableError,
    ModerationConfigurationError,
    ModerationValidationError,
)
from modules.moderation.fingerprints import (
    EnvFingerprintKeyProvider,
    FINGERPRINT_DOMAIN,
    build_body_fingerprint,
    build_fingerprint_payload,
)


SENDER_ID = UUID("11111111-1111-1111-1111-111111111111")
CONVERSATION_ID = UUID(
    "22222222-2222-2222-2222-222222222222"
)
CLIENT_MESSAGE_ID = UUID(
    "33333333-3333-3333-3333-333333333333"
)

TEST_KEY = b"k" * 32
TEST_KEY_B64 = base64.b64encode(TEST_KEY).decode("ascii")


class StaticFingerprintKeyProvider:
    current_version = "test-v1"

    def get_key(self, version):
        if version != self.current_version:
            raise FingerprintKeyUnavailableError(
                "Versión no disponible."
            )
        return TEST_KEY


class ModerationFingerprintTests(SimpleTestCase):
    def test_payload_is_deterministic_and_contains_domain(self):
        first = build_fingerprint_payload(
            sender_id=SENDER_ID,
            conversation_id=CONVERSATION_ID,
            client_message_id=CLIENT_MESSAGE_ID,
            normalized_body="Hola ñ 😊",
        )
        second = build_fingerprint_payload(
            sender_id=SENDER_ID,
            conversation_id=CONVERSATION_ID,
            client_message_id=CLIENT_MESSAGE_ID,
            normalized_body="Hola ñ 😊",
        )

        self.assertEqual(first, second)
        self.assertIn(
            FINGERPRINT_DOMAIN.encode("utf-8"),
            first,
        )

    def test_fingerprint_is_stable_for_same_operation(self):
        first = build_body_fingerprint(
            sender_id=SENDER_ID,
            conversation_id=CONVERSATION_ID,
            client_message_id=CLIENT_MESSAGE_ID,
            normalized_body="mensaje normalizado",
            key_provider=StaticFingerprintKeyProvider(),
        )
        second = build_body_fingerprint(
            sender_id=SENDER_ID,
            conversation_id=CONVERSATION_ID,
            client_message_id=CLIENT_MESSAGE_ID,
            normalized_body="mensaje normalizado",
            key_provider=StaticFingerprintKeyProvider(),
        )

        self.assertEqual(first, second)
        self.assertEqual(len(first.digest), 32)
        self.assertEqual(first.key_version, "test-v1")

    def test_body_change_changes_fingerprint(self):
        first = build_body_fingerprint(
            sender_id=SENDER_ID,
            conversation_id=CONVERSATION_ID,
            client_message_id=CLIENT_MESSAGE_ID,
            normalized_body="uno",
            key_provider=StaticFingerprintKeyProvider(),
        )
        second = build_body_fingerprint(
            sender_id=SENDER_ID,
            conversation_id=CONVERSATION_ID,
            client_message_id=CLIENT_MESSAGE_ID,
            normalized_body="dos",
            key_provider=StaticFingerprintKeyProvider(),
        )

        self.assertNotEqual(first.digest, second.digest)

    def test_context_change_changes_fingerprint(self):
        first = build_body_fingerprint(
            sender_id=SENDER_ID,
            conversation_id=CONVERSATION_ID,
            client_message_id=CLIENT_MESSAGE_ID,
            normalized_body="igual",
            key_provider=StaticFingerprintKeyProvider(),
        )
        second = build_body_fingerprint(
            sender_id=SENDER_ID,
            conversation_id=UUID(
                "44444444-4444-4444-4444-444444444444"
            ),
            client_message_id=CLIENT_MESSAGE_ID,
            normalized_body="igual",
            key_provider=StaticFingerprintKeyProvider(),
        )

        self.assertNotEqual(first.digest, second.digest)

    def test_invalid_uuid_is_rejected(self):
        with self.assertRaises(ModerationValidationError):
            build_fingerprint_payload(
                sender_id="invalid",
                conversation_id=CONVERSATION_ID,
                client_message_id=CLIENT_MESSAGE_ID,
                normalized_body="body",
            )

    def test_non_string_body_is_rejected(self):
        with self.assertRaises(ModerationValidationError):
            build_fingerprint_payload(
                sender_id=SENDER_ID,
                conversation_id=CONVERSATION_ID,
                client_message_id=CLIENT_MESSAGE_ID,
                normalized_body=123,
            )

    @override_settings(
        MODERATION_FINGERPRINT_KEY_VERSION="test-v1",
        MODERATION_FINGERPRINT_KEY_B64=TEST_KEY_B64,
        MESSAGING_KEK_B64="",
    )
    def test_env_provider_loads_valid_key(self):
        provider = EnvFingerprintKeyProvider()

        self.assertEqual(
            provider.current_version,
            "test-v1",
        )
        self.assertEqual(
            provider.get_key("test-v1"),
            TEST_KEY,
        )

    @override_settings(
        MODERATION_FINGERPRINT_KEY_VERSION="",
        MODERATION_FINGERPRINT_KEY_B64=TEST_KEY_B64,
    )
    def test_env_provider_requires_version(self):
        with self.assertRaises(
            ModerationConfigurationError
        ):
            EnvFingerprintKeyProvider()

    @override_settings(
        MODERATION_FINGERPRINT_KEY_VERSION="test-v1",
        MODERATION_FINGERPRINT_KEY_B64="not-base64!",
    )
    def test_env_provider_rejects_invalid_base64(self):
        with self.assertRaises(
            ModerationConfigurationError
        ):
            EnvFingerprintKeyProvider()

    @override_settings(
        MODERATION_FINGERPRINT_KEY_VERSION="test-v1",
        MODERATION_FINGERPRINT_KEY_B64=TEST_KEY_B64,
        MESSAGING_KEK_B64=TEST_KEY_B64,
    )
    def test_env_provider_rejects_messaging_kek_reuse(self):
        with self.assertRaises(
            ModerationConfigurationError
        ):
            EnvFingerprintKeyProvider()

    @override_settings(
        SECRET_KEY=TEST_KEY.decode("ascii"),
        MODERATION_FINGERPRINT_KEY_VERSION="test-v1",
        MODERATION_FINGERPRINT_KEY_B64=TEST_KEY_B64,
        MESSAGING_KEK_B64="",
    )
    def test_env_provider_rejects_django_secret_reuse(self):
        with self.assertRaises(
            ModerationConfigurationError
        ):
            EnvFingerprintKeyProvider()

    @override_settings(
        MODERATION_FINGERPRINT_KEY_VERSION="test-v1",
        MODERATION_FINGERPRINT_KEY_B64=TEST_KEY_B64,
        MESSAGING_KEK_B64="",
    )
    def test_unknown_key_version_fails(self):
        provider = EnvFingerprintKeyProvider()

        with self.assertRaises(
            FingerprintKeyUnavailableError
        ):
            provider.get_key("old-v1")

    def test_explicit_key_version_is_used(self):
        old_key = b"o" * 32
        current_key = b"n" * 32

        class RotatingProvider:
            current_version = "test-v2"

            def get_key(self, version):
                keys = {
                    "test-v1": old_key,
                    "test-v2": current_key,
                }
                if version not in keys:
                    raise FingerprintKeyUnavailableError(
                        "Versión no disponible."
                    )
                return keys[version]

        fingerprint = build_body_fingerprint(
            sender_id=SENDER_ID,
            conversation_id=CONVERSATION_ID,
            client_message_id=CLIENT_MESSAGE_ID,
            normalized_body="mensaje histórico",
            key_provider=RotatingProvider(),
            key_version="test-v1",
        )

        self.assertEqual(
            fingerprint.key_version,
            "test-v1",
        )

        current = build_body_fingerprint(
            sender_id=SENDER_ID,
            conversation_id=CONVERSATION_ID,
            client_message_id=CLIENT_MESSAGE_ID,
            normalized_body="mensaje histórico",
            key_provider=RotatingProvider(),
        )

        self.assertNotEqual(
            fingerprint.digest,
            current.digest,
        )

    def test_explicit_unavailable_key_version_fails(self):
        class CurrentOnlyProvider:
            current_version = "test-v2"

            def get_key(self, version):
                if version != self.current_version:
                    raise FingerprintKeyUnavailableError(
                        "Versión no disponible."
                    )
                return b"n" * 32

        with self.assertRaises(
            FingerprintKeyUnavailableError
        ):
            build_body_fingerprint(
                sender_id=SENDER_ID,
                conversation_id=CONVERSATION_ID,
                client_message_id=CLIENT_MESSAGE_ID,
                normalized_body="mensaje histórico",
                key_provider=CurrentOnlyProvider(),
                key_version="test-v1",
            )
