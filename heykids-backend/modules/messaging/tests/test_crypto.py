import base64
import secrets
import uuid

from django.test import SimpleTestCase, override_settings

from modules.messaging.crypto import (
    CryptoConfigurationError,
    CryptoIntegrityError,
    EnvKeyProvider,
    KeyUnavailableError,
    build_key_wrap_aad,
    build_message_aad,
    decrypt_message,
    encrypt_message,
    generate_dek,
    rewrap_dek,
    unwrap_dek,
    wrap_dek,
)


class FakeKeyProvider:
    def __init__(
        self,
        *,
        current_version,
        keys,
    ):
        self._current_version = current_version
        self._keys = keys

    @property
    def current_version(self):
        return self._current_version

    def get_kek(self, version):
        if version not in self._keys:
            raise KeyUnavailableError(
                "KEK de prueba no disponible."
            )

        return self._keys[version]


class EnvKeyProviderTests(SimpleTestCase):
    def test_crypto_001_env_provider_accepts_valid_256_bit_kek(
        self,
    ):
        key = secrets.token_bytes(32)

        with override_settings(
            MESSAGING_KEK_VERSION="test-v1",
            MESSAGING_KEK_B64=base64.b64encode(
                key
            ).decode("ascii"),
            SECRET_KEY="different-django-secret",
        ):
            provider = EnvKeyProvider()

        self.assertEqual(
            provider.current_version,
            "test-v1",
        )
        self.assertEqual(
            provider.get_kek("test-v1"),
            key,
        )

    def test_crypto_002_missing_configuration_fails_closed(
        self,
    ):
        with override_settings(
            MESSAGING_KEK_VERSION="",
            MESSAGING_KEK_B64="",
        ):
            with self.assertRaises(
                CryptoConfigurationError
            ):
                EnvKeyProvider()

    def test_crypto_003_invalid_base64_fails_closed(self):
        with override_settings(
            MESSAGING_KEK_VERSION="test-v1",
            MESSAGING_KEK_B64="%%%not-base64%%%",
        ):
            with self.assertRaises(
                CryptoConfigurationError
            ):
                EnvKeyProvider()

    def test_crypto_004_wrong_kek_size_fails_closed(self):
        with override_settings(
            MESSAGING_KEK_VERSION="test-v1",
            MESSAGING_KEK_B64=base64.b64encode(
                secrets.token_bytes(16)
            ).decode("ascii"),
        ):
            with self.assertRaises(
                CryptoConfigurationError
            ):
                EnvKeyProvider()

    def test_crypto_005_django_secret_cannot_be_reused_as_kek(
        self,
    ):
        django_secret = "x" * 32

        with override_settings(
            SECRET_KEY=django_secret,
            MESSAGING_KEK_VERSION="test-v1",
            MESSAGING_KEK_B64=base64.b64encode(
                django_secret.encode("utf-8")
            ).decode("ascii"),
        ):
            with self.assertRaises(
                CryptoConfigurationError
            ):
                EnvKeyProvider()

    def test_crypto_006_unknown_kek_version_is_unavailable(
        self,
    ):
        key = secrets.token_bytes(32)

        with override_settings(
            MESSAGING_KEK_VERSION="test-v1",
            MESSAGING_KEK_B64=base64.b64encode(
                key
            ).decode("ascii"),
            SECRET_KEY="different-django-secret",
        ):
            provider = EnvKeyProvider()

        with self.assertRaises(KeyUnavailableError):
            provider.get_kek("test-v0")


class ConversationKeyCryptoTests(SimpleTestCase):
    def setUp(self):
        self.conversation_id = uuid.uuid4()
        self.conversation_key_id = uuid.uuid4()

        self.old_kek = secrets.token_bytes(32)
        self.new_kek = secrets.token_bytes(32)

        self.old_provider = FakeKeyProvider(
            current_version="kek-v1",
            keys={
                "kek-v1": self.old_kek,
            },
        )

        self.new_provider = FakeKeyProvider(
            current_version="kek-v2",
            keys={
                "kek-v2": self.new_kek,
            },
        )

    def test_crypto_007_dek_is_256_bit_csprng(self):
        first = generate_dek()
        second = generate_dek()

        self.assertEqual(len(first), 32)
        self.assertEqual(len(second), 32)
        self.assertNotEqual(first, second)

    def test_crypto_008_wrap_unwrap_roundtrip(self):
        dek = generate_dek()

        wrapped = wrap_dek(
            dek=dek,
            conversation_key_id=self.conversation_key_id,
            conversation_id=self.conversation_id,
            key_version=1,
            key_provider=self.old_provider,
        )

        recovered = unwrap_dek(
            wrapped_dek=wrapped.wrapped_dek,
            nonce=wrapped.nonce,
            conversation_key_id=self.conversation_key_id,
            conversation_id=self.conversation_id,
            key_version=1,
            kek_version=wrapped.kek_version,
            key_provider=self.old_provider,
        )

        self.assertEqual(recovered, dek)
        self.assertEqual(len(wrapped.nonce), 12)
        self.assertEqual(len(wrapped.wrapped_dek), 48)

    def test_crypto_009_wrap_nonce_is_not_reused(self):
        dek = generate_dek()

        first = wrap_dek(
            dek=dek,
            conversation_key_id=self.conversation_key_id,
            conversation_id=self.conversation_id,
            key_version=1,
            key_provider=self.old_provider,
        )
        second = wrap_dek(
            dek=dek,
            conversation_key_id=self.conversation_key_id,
            conversation_id=self.conversation_id,
            key_version=1,
            key_provider=self.old_provider,
        )

        self.assertNotEqual(first.nonce, second.nonce)
        self.assertNotEqual(
            first.wrapped_dek,
            second.wrapped_dek,
        )

    def test_crypto_010_tampered_wrapped_dek_is_rejected(
        self,
    ):
        dek = generate_dek()

        wrapped = wrap_dek(
            dek=dek,
            conversation_key_id=self.conversation_key_id,
            conversation_id=self.conversation_id,
            key_version=1,
            key_provider=self.old_provider,
        )

        tampered = bytearray(wrapped.wrapped_dek)
        tampered[0] ^= 1

        with self.assertRaises(CryptoIntegrityError):
            unwrap_dek(
                wrapped_dek=bytes(tampered),
                nonce=wrapped.nonce,
                conversation_key_id=self.conversation_key_id,
                conversation_id=self.conversation_id,
                key_version=1,
                kek_version=wrapped.kek_version,
                key_provider=self.old_provider,
            )

    def test_crypto_011_wrong_kek_is_rejected(self):
        dek = generate_dek()

        wrapped = wrap_dek(
            dek=dek,
            conversation_key_id=self.conversation_key_id,
            conversation_id=self.conversation_id,
            key_version=1,
            key_provider=self.old_provider,
        )

        wrong_provider = FakeKeyProvider(
            current_version="kek-v1",
            keys={
                "kek-v1": secrets.token_bytes(32),
            },
        )

        with self.assertRaises(CryptoIntegrityError):
            unwrap_dek(
                wrapped_dek=wrapped.wrapped_dek,
                nonce=wrapped.nonce,
                conversation_key_id=self.conversation_key_id,
                conversation_id=self.conversation_id,
                key_version=1,
                kek_version="kek-v1",
                key_provider=wrong_provider,
            )

    def test_crypto_012_key_wrap_aad_binds_conversation(
        self,
    ):
        dek = generate_dek()

        wrapped = wrap_dek(
            dek=dek,
            conversation_key_id=self.conversation_key_id,
            conversation_id=self.conversation_id,
            key_version=1,
            key_provider=self.old_provider,
        )

        with self.assertRaises(CryptoIntegrityError):
            unwrap_dek(
                wrapped_dek=wrapped.wrapped_dek,
                nonce=wrapped.nonce,
                conversation_key_id=self.conversation_key_id,
                conversation_id=uuid.uuid4(),
                key_version=1,
                kek_version=wrapped.kek_version,
                key_provider=self.old_provider,
            )

    def test_crypto_013_key_wrap_aad_is_deterministic(
        self,
    ):
        first = build_key_wrap_aad(
            conversation_key_id=self.conversation_key_id,
            conversation_id=self.conversation_id,
            key_version=1,
            kek_version="kek-v1",
        )
        second = build_key_wrap_aad(
            conversation_key_id=self.conversation_key_id,
            conversation_id=self.conversation_id,
            key_version=1,
            kek_version="kek-v1",
        )

        self.assertEqual(first, second)

    def test_crypto_014_kek_rewrap_preserves_dek(self):
        dek = generate_dek()

        old_wrapped = wrap_dek(
            dek=dek,
            conversation_key_id=self.conversation_key_id,
            conversation_id=self.conversation_id,
            key_version=1,
            key_provider=self.old_provider,
        )

        new_wrapped = rewrap_dek(
            wrapped_dek=old_wrapped.wrapped_dek,
            nonce=old_wrapped.nonce,
            conversation_key_id=self.conversation_key_id,
            conversation_id=self.conversation_id,
            key_version=1,
            kek_version=old_wrapped.kek_version,
            old_key_provider=self.old_provider,
            new_key_provider=self.new_provider,
        )

        recovered = unwrap_dek(
            wrapped_dek=new_wrapped.wrapped_dek,
            nonce=new_wrapped.nonce,
            conversation_key_id=self.conversation_key_id,
            conversation_id=self.conversation_id,
            key_version=1,
            kek_version=new_wrapped.kek_version,
            key_provider=self.new_provider,
        )

        self.assertEqual(recovered, dek)
        self.assertEqual(
            new_wrapped.kek_version,
            "kek-v2",
        )
        self.assertNotEqual(
            old_wrapped.wrapped_dek,
            new_wrapped.wrapped_dek,
        )


class MessageCryptoTests(SimpleTestCase):
    def setUp(self):
        self.dek = generate_dek()

        self.ids = {
            "message_id": uuid.uuid4(),
            "conversation_id": uuid.uuid4(),
            "sender_id": uuid.uuid4(),
            "authorization_relationship_id": uuid.uuid4(),
            "client_message_id": uuid.uuid4(),
            "conversation_key_id": uuid.uuid4(),
        }

    def _encrypt(self, plaintext="Hola 👋"):
        return encrypt_message(
            plaintext=plaintext,
            dek=self.dek,
            **self.ids,
        )

    def _decrypt(self, encrypted, **overrides):
        values = self.ids | overrides

        return decrypt_message(
            ciphertext=encrypted.ciphertext,
            nonce=encrypted.nonce,
            dek=self.dek,
            **values,
        )

    def test_crypto_015_message_roundtrip_utf8(self):
        body = "Hola 👋 ¿cómo estás? áéíóú"

        encrypted = self._encrypt(body)

        self.assertEqual(
            self._decrypt(encrypted),
            body,
        )
        self.assertEqual(len(encrypted.nonce), 12)
        self.assertNotIn(
            body.encode("utf-8"),
            encrypted.ciphertext,
        )

    def test_crypto_016_message_nonce_is_not_reused(self):
        first = self._encrypt("mismo contenido")
        second = self._encrypt("mismo contenido")

        self.assertNotEqual(first.nonce, second.nonce)
        self.assertNotEqual(
            first.ciphertext,
            second.ciphertext,
        )

    def test_crypto_017_tampered_ciphertext_is_rejected(
        self,
    ):
        encrypted = self._encrypt()

        tampered = bytearray(encrypted.ciphertext)
        tampered[0] ^= 1

        with self.assertRaises(CryptoIntegrityError):
            decrypt_message(
                ciphertext=bytes(tampered),
                nonce=encrypted.nonce,
                dek=self.dek,
                **self.ids,
            )

    def test_crypto_018_wrong_dek_is_rejected(self):
        encrypted = self._encrypt()

        with self.assertRaises(CryptoIntegrityError):
            decrypt_message(
                ciphertext=encrypted.ciphertext,
                nonce=encrypted.nonce,
                dek=generate_dek(),
                **self.ids,
            )

    def test_crypto_019_message_aad_binds_metadata(self):
        encrypted = self._encrypt()

        with self.assertRaises(CryptoIntegrityError):
            self._decrypt(
                encrypted,
                message_id=uuid.uuid4(),
            )

        with self.assertRaises(CryptoIntegrityError):
            self._decrypt(
                encrypted,
                conversation_id=uuid.uuid4(),
            )

        with self.assertRaises(CryptoIntegrityError):
            self._decrypt(
                encrypted,
                sender_id=uuid.uuid4(),
            )

        with self.assertRaises(CryptoIntegrityError):
            self._decrypt(
                encrypted,
                authorization_relationship_id=uuid.uuid4(),
            )

        with self.assertRaises(CryptoIntegrityError):
            self._decrypt(
                encrypted,
                client_message_id=uuid.uuid4(),
            )

        with self.assertRaises(CryptoIntegrityError):
            self._decrypt(
                encrypted,
                conversation_key_id=uuid.uuid4(),
            )

    def test_crypto_020_message_aad_is_deterministic(
        self,
    ):
        first = build_message_aad(**self.ids)
        second = build_message_aad(**self.ids)

        self.assertEqual(first, second)
