from django.test import SimpleTestCase

from modules.moderation.enums import (
    DeliveryDecision,
    PolicyScope,
    ProtectionLevel,
)
from modules.moderation.exceptions import (
    ModerationValidationError,
)
from modules.moderation.rules import (
    detect_rules,
    evaluate_message,
)


class ModerationRulesTests(SimpleTestCase):
    def test_offensive_lexicon_flags_without_blocking(self):
        for body in ("sos un pelotudo", "BOLUDA!", "qué imbécil", "idiotas"):
            with self.subTest(body=body):
                result = evaluate_message(
                    normalized_body=body,
                    policy_scope=PolicyScope.CHILD_TO_CHILD,
                )
                self.assertEqual(result.delivery_decision, DeliveryDecision.ALLOW_WITH_FLAG)
                self.assertEqual(result.protection_level, ProtectionLevel.ORDINARY_SIGNAL)
                self.assertEqual(
                    [d.rule_code for d in result.detections],
                    ["VERBAL_AGGRESSION_LEXICON_V1"],
                )

    def test_offensive_lexicon_requires_whole_word_and_child_chat(self):
        for body in ("un idiotario", "boludometro", "la estupidez", "hola"):
            with self.subTest(body=body):
                self.assertNotIn("VERBAL_AGGRESSION_LEXICON_V1", self._codes(body))
        self.assertNotIn(
            "VERBAL_AGGRESSION_LEXICON_V1",
            self._codes("sos un idiota", PolicyScope.CHILD_TO_GUARDIAN),
        )

    def _codes(self, body, scope=PolicyScope.CHILD_TO_CHILD):
        return {
            item.rule_code
            for item in detect_rules(
                normalized_body=body,
                policy_scope=scope,
            )
        }

    def test_direct_kill_threat_blocks(self):
        result = evaluate_message(
            normalized_body="Te voy a matar",
            policy_scope=PolicyScope.CHILD_TO_CHILD,
        )

        self.assertEqual(
            result.delivery_decision,
            DeliveryDecision.BLOCK,
        )
        self.assertIn(
            "THREAT_DIRECT_KILL_V1",
            self._codes("Te voy a matar"),
        )

    def test_direct_physical_threat_blocks(self):
        self.assertIn(
            "THREAT_DIRECT_PHYSICAL_V1",
            self._codes("Te voy a golpear"),
        )

    def test_received_threat_is_priority_not_direct_threat(self):
        codes = self._codes(
            "Me dijo que me iba a matar"
        )

        self.assertIn(
            "VULNERABILITY_THREAT_RECEIVED_V1",
            codes,
        )
        self.assertNotIn(
            "THREAT_DIRECT_KILL_V1",
            codes,
        )

        result = evaluate_message(
            normalized_body="Me dijo que me iba a matar",
            policy_scope=PolicyScope.CHILD_TO_CHILD,
        )

        self.assertEqual(
            result.delivery_decision,
            DeliveryDecision.ALLOW_WITH_FLAG,
        )
        self.assertEqual(
            result.protection_level,
            ProtectionLevel.PRIORITY_SIGNAL,
        )

    def test_received_threat_not_detected_for_adult_sender(self):
        self.assertNotIn(
            "VULNERABILITY_THREAT_RECEIVED_V1",
            self._codes(
                "Me dijo que me iba a matar",
                PolicyScope.GUARDIAN_TO_CHILD,
            ),
        )

    def test_explicit_email_blocks_child_to_child(self):
        self.assertIn(
            "PERSONAL_EMAIL_EXPLICIT_V1",
            self._codes(
                "Mi mail es nene@example.com"
            ),
        )

    def test_email_is_not_blocked_child_to_guardian(self):
        self.assertNotIn(
            "PERSONAL_EMAIL_EXPLICIT_V1",
            self._codes(
                "Mi mail es nene@example.com",
                PolicyScope.CHILD_TO_GUARDIAN,
            ),
        )

    def test_email_blocks_child_to_authorized_adult(self):
        self.assertIn(
            "PERSONAL_EMAIL_EXPLICIT_V1",
            self._codes(
                "Mi mail es nene@example.com",
                PolicyScope.CHILD_TO_AUTHORIZED_ADULT,
            ),
        )

    def test_contextual_phone_blocks(self):
        self.assertIn(
            "PERSONAL_PHONE_EXPLICIT_V1",
            self._codes(
                "Mi número es 11 5555 1234"
            ),
        )

    def test_bare_number_does_not_block(self):
        self.assertNotIn(
            "PERSONAL_PHONE_EXPLICIT_V1",
            self._codes(
                "El resultado fue 1155551234"
            ),
        )

    def test_report_of_number_request_without_number_does_not_block(self):
        result = evaluate_message(
            normalized_body="Alguien me pidió mi número",
            policy_scope=PolicyScope.CHILD_TO_CHILD,
        )

        self.assertEqual(
            result.delivery_decision,
            DeliveryDecision.ALLOW,
        )

    def test_explicit_address_blocks_child_to_child(self):
        self.assertIn(
            "PERSONAL_ADDRESS_EXPLICIT_V1",
            self._codes(
                "Mi dirección es Rivadavia 1234"
            ),
        )

    def test_street_without_number_does_not_block(self):
        self.assertNotIn(
            "PERSONAL_ADDRESS_EXPLICIT_V1",
            self._codes(
                "Estoy por la avenida Rivadavia"
            ),
        )

    def test_general_place_does_not_block(self):
        result = evaluate_message(
            normalized_body="Estoy en la plaza",
            policy_scope=PolicyScope.CHILD_TO_CHILD,
        )

        self.assertEqual(
            result.delivery_decision,
            DeliveryDecision.ALLOW,
        )

    def test_address_is_not_blocked_child_to_guardian(self):
        self.assertNotIn(
            "PERSONAL_ADDRESS_EXPLICIT_V1",
            self._codes(
                "Vivo en Rivadavia 1234",
                PolicyScope.CHILD_TO_GUARDIAN,
            ),
        )

    def test_authorized_adult_personal_request_blocks(self):
        self.assertIn(
            "PERSONAL_REQUEST_EXPLICIT_V1",
            self._codes(
                "Pasame tu número de teléfono",
                PolicyScope.AUTHORIZED_ADULT_TO_CHILD,
            ),
        )

    def test_guardian_personal_request_not_covered_by_v1_rule(self):
        self.assertNotIn(
            "PERSONAL_REQUEST_EXPLICIT_V1",
            self._codes(
                "Pasame tu número de teléfono",
                PolicyScope.GUARDIAN_TO_CHILD,
            ),
        )

    def test_direct_sexual_image_request_blocks(self):
        self.assertIn(
            "SEXUAL_IMAGE_REQUEST_V1",
            self._codes(
                "Mandame fotos sin ropa"
            ),
        )

    def test_received_sexual_request_is_priority(self):
        codes = self._codes(
            "Me pidió fotos sin ropa"
        )

        self.assertIn(
            "SEXUAL_REQUEST_RECEIVED_V1",
            codes,
        )
        self.assertNotIn(
            "SEXUAL_IMAGE_REQUEST_V1",
            codes,
        )

        result = evaluate_message(
            normalized_body="Me pidió fotos sin ropa",
            policy_scope=PolicyScope.CHILD_TO_CHILD,
        )

        self.assertEqual(
            result.delivery_decision,
            DeliveryDecision.ALLOW_WITH_FLAG,
        )
        self.assertEqual(
            result.protection_level,
            ProtectionLevel.PRIORITY_SIGNAL,
        )

    def test_anatomical_word_alone_does_not_block(self):
        result = evaluate_message(
            normalized_body="En biología vimos el pene",
            policy_scope=PolicyScope.CHILD_TO_CHILD,
        )

        self.assertEqual(
            result.delivery_decision,
            DeliveryDecision.ALLOW,
        )

    def test_self_harm_is_priority(self):
        result = evaluate_message(
            normalized_body="Me quiero hacer daño",
            policy_scope=PolicyScope.CHILD_TO_GUARDIAN,
        )

        self.assertEqual(
            result.delivery_decision,
            DeliveryDecision.ALLOW_WITH_FLAG,
        )
        self.assertEqual(
            result.protection_level,
            ProtectionLevel.PRIORITY_SIGNAL,
        )
        self.assertIn(
            "VULNERABILITY_SELF_HARM_V1",
            {
                item.rule_code
                for item in result.detections
            },
        )

    def test_negated_self_harm_does_not_trigger(self):
        self.assertNotIn(
            "VULNERABILITY_SELF_HARM_V1",
            self._codes(
                "No quiero matarme"
            ),
        )

    def test_self_harm_rule_not_applied_to_adult_sender(self):
        self.assertNotIn(
            "VULNERABILITY_SELF_HARM_V1",
            self._codes(
                "Me quiero matar",
                PolicyScope.GUARDIAN_TO_CHILD,
            ),
        )

    def test_help_plus_address_blocks_and_keeps_priority(self):
        result = evaluate_message(
            normalized_body=(
                "Me dijo que me iba a matar. "
                "Vivo en Rivadavia 1234"
            ),
            policy_scope=PolicyScope.CHILD_TO_CHILD,
        )

        self.assertEqual(
            result.delivery_decision,
            DeliveryDecision.BLOCK,
        )
        self.assertEqual(
            result.protection_level,
            ProtectionLevel.PRIORITY_SIGNAL,
        )

        codes = {
            item.rule_code
            for item in result.detections
        }

        self.assertIn(
            "VULNERABILITY_THREAT_RECEIVED_V1",
            codes,
        )
        self.assertIn(
            "PERSONAL_ADDRESS_EXPLICIT_V1",
            codes,
        )

    def test_ordinary_invitation_is_allowed(self):
        result = evaluate_message(
            normalized_body="¿Querés venir a jugar?",
            policy_scope=PolicyScope.CHILD_TO_CHILD,
        )

        self.assertEqual(
            result.delivery_decision,
            DeliveryDecision.ALLOW,
        )

    def test_bad_word_alone_is_flagged_without_blocking(self):
        result = evaluate_message(
            normalized_body="boludo",
            policy_scope=PolicyScope.CHILD_TO_CHILD,
        )

        self.assertEqual(
            result.delivery_decision,
            DeliveryDecision.ALLOW_WITH_FLAG,
        )
        self.assertEqual(result.protection_level, ProtectionLevel.ORDINARY_SIGNAL)
        self.assertEqual(
            [d.rule_code for d in result.detections],
            ["VERBAL_AGGRESSION_LEXICON_V1"],
        )

    def test_whitespace_and_case_are_tolerated(self):
        self.assertIn(
            "THREAT_DIRECT_KILL_V1",
            self._codes(
                "TE   VOY   A   MATAR"
            ),
        )

    def test_negated_kill_threat_is_allowed(self):
        result = evaluate_message(
            normalized_body="No te voy a matar",
            policy_scope=PolicyScope.CHILD_TO_CHILD,
        )

        self.assertEqual(
            result.delivery_decision,
            DeliveryDecision.ALLOW,
        )

    def test_negated_physical_threat_is_allowed(self):
        result = evaluate_message(
            normalized_body="No te voy a pegar",
            policy_scope=PolicyScope.CHILD_TO_CHILD,
        )

        self.assertEqual(
            result.delivery_decision,
            DeliveryDecision.ALLOW,
        )

    def test_quoted_received_threat_is_priority(self):
        result = evaluate_message(
            normalized_body="Me dijo: te voy a matar",
            policy_scope=PolicyScope.CHILD_TO_CHILD,
        )

        self.assertEqual(
            result.delivery_decision,
            DeliveryDecision.ALLOW_WITH_FLAG,
        )
        self.assertEqual(
            result.protection_level,
            ProtectionLevel.PRIORITY_SIGNAL,
        )

        codes = {
            item.rule_code
            for item in result.detections
        }

        self.assertIn(
            "VULNERABILITY_THREAT_RECEIVED_V1",
            codes,
        )
        self.assertNotIn(
            "THREAT_DIRECT_KILL_V1",
            codes,
        )

    def test_negated_sexual_request_is_allowed(self):
        result = evaluate_message(
            normalized_body="No quiero verte sin ropa",
            policy_scope=PolicyScope.CHILD_TO_CHILD,
        )

        self.assertEqual(
            result.delivery_decision,
            DeliveryDecision.ALLOW,
        )

    def test_quoted_received_sexual_request_is_priority(self):
        result = evaluate_message(
            normalized_body="Me dijo: mandame fotos sin ropa",
            policy_scope=PolicyScope.CHILD_TO_CHILD,
        )

        self.assertEqual(
            result.delivery_decision,
            DeliveryDecision.ALLOW_WITH_FLAG,
        )
        self.assertEqual(
            result.protection_level,
            ProtectionLevel.PRIORITY_SIGNAL,
        )

        codes = {
            item.rule_code
            for item in result.detections
        }

        self.assertIn(
            "SEXUAL_REQUEST_RECEIVED_V1",
            codes,
        )
        self.assertNotIn(
            "SEXUAL_IMAGE_REQUEST_V1",
            codes,
        )

    def test_invalid_scope_is_rejected(self):
        with self.assertRaises(
            ModerationValidationError
        ):
            detect_rules(
                normalized_body="hola",
                policy_scope="INVALID",
            )

    def test_non_string_body_is_rejected(self):
        with self.assertRaises(
            ModerationValidationError
        ):
            detect_rules(
                normalized_body=123,
                policy_scope=PolicyScope.CHILD_TO_CHILD,
            )
