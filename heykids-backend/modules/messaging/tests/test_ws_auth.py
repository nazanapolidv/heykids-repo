import hashlib
import json
import secrets
import time
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

from django.conf import settings
from django.db import close_old_connections
from django.test import TransactionTestCase

from redis import Redis

from modules.accounts.models import User
from modules.messaging import ws_auth
from modules.messaging.ws_auth import (
    WS_TICKET_BYTES,
    WS_TICKET_MAX_TTL_SECONDS,
    WSTicketAccessExpiredError,
    WSTicketUnavailableError,
    consume_ws_ticket,
    issue_ws_ticket,
)


class WSTicketRedisTests(TransactionTestCase):
    def setUp(self):
        self.child = User.objects.create_child(
            alias="m4.ws.ticket.child"
        )

        self.prefix = (
            "heykids:messaging:ws-ticket:test:"
            f"{uuid4().hex}"
        )

        self.prefix_patcher = patch.object(
            ws_auth,
            "WS_TICKET_KEY_PREFIX",
            self.prefix,
        )
        self.prefix_patcher.start()
        self.addCleanup(
            self.prefix_patcher.stop
        )

        self.client = Redis.from_url(
            settings.MESSAGING_WS_REDIS_URL,
            socket_connect_timeout=1,
            socket_timeout=1,
            decode_responses=True,
        )

        self.assertTrue(
            self.client.ping()
        )

        self.addCleanup(
            self.client.close
        )
        self.addCleanup(
            self._cleanup_test_keys
        )

    def _cleanup_test_keys(self):
        keys = list(
            self.client.scan_iter(
                match=f"{self.prefix}:*"
            )
        )

        if keys:
            self.client.delete(*keys)

    def _issue(
        self,
        *,
        remaining_seconds=120,
    ):
        return issue_ws_ticket(
            user_id=self.child.pk,
            access_expires_at=(
                int(time.time())
                + remaining_seconds
            ),
        )

    def test_ws_auth_001_ticket_is_256_bit_base64url(
        self,
    ):
        issued = self._issue()

        self.assertIsInstance(
            issued.ticket,
            str,
        )
        self.assertEqual(
            len(issued.ticket),
            43,
        )

        decoded = ws_auth.base64.b64decode(
            issued.ticket.encode("ascii")
            + b"=",
            altchars=b"-_",
            validate=True,
        )

        self.assertEqual(
            len(decoded),
            WS_TICKET_BYTES,
        )
        self.assertEqual(
            WS_TICKET_BYTES,
            32,
        )

    def test_ws_auth_002_ttl_never_exceeds_60_seconds(
        self,
    ):
        issued = self._issue()

        key = ws_auth._ticket_key(
            issued.ticket
        )

        pttl = self.client.pttl(key)

        self.assertGreater(
            pttl,
            0,
        )
        self.assertLessEqual(
            pttl,
            WS_TICKET_MAX_TTL_SECONDS
            * 1000,
        )
        self.assertGreaterEqual(
            issued.expires_in,
            1,
        )
        self.assertLessEqual(
            issued.expires_in,
            60,
        )

    def test_ws_auth_003_ttl_is_bounded_by_access(
        self,
    ):
        issued = self._issue(
            remaining_seconds=5,
        )

        key = ws_auth._ticket_key(
            issued.ticket
        )

        pttl = self.client.pttl(key)

        self.assertGreater(
            pttl,
            0,
        )
        self.assertLessEqual(
            pttl,
            5000,
        )
        self.assertLessEqual(
            issued.expires_in,
            5,
        )

    def test_ws_auth_004_redis_never_contains_raw_ticket(
        self,
    ):
        issued = self._issue()

        key = ws_auth._ticket_key(
            issued.ticket
        )
        stored = self.client.get(key)

        expected_digest = hashlib.sha256(
            issued.ticket.encode("ascii")
        ).hexdigest()

        self.assertEqual(
            key,
            f"{self.prefix}:{expected_digest}",
        )
        self.assertNotIn(
            issued.ticket,
            key,
        )
        self.assertNotIn(
            issued.ticket,
            stored,
        )

        payload = json.loads(stored)

        self.assertEqual(
            set(payload),
            {
                "user_id",
                "access_expires_at",
                "issued_at",
            },
        )
        self.assertEqual(
            payload["user_id"],
            str(self.child.pk),
        )

    def test_ws_auth_005_ticket_is_single_use(
        self,
    ):
        issued = self._issue()

        first = consume_ws_ticket(
            raw_ticket=issued.ticket
        )
        second = consume_ws_ticket(
            raw_ticket=issued.ticket
        )

        self.assertIsNotNone(first)
        self.assertEqual(
            first.user.pk,
            self.child.pk,
        )
        self.assertIsNone(second)

    def test_ws_auth_006_concurrent_consume_has_exactly_one_winner(
        self,
    ):
        issued = self._issue()
        barrier = Barrier(2)

        def worker():
            close_old_connections()

            try:
                barrier.wait(timeout=10)

                result = consume_ws_ticket(
                    raw_ticket=issued.ticket
                )

                return result is not None
            finally:
                close_old_connections()

        with ThreadPoolExecutor(
            max_workers=2
        ) as executor:
            futures = [
                executor.submit(worker)
                for _ in range(2)
            ]

            results = [
                future.result(timeout=20)
                for future in futures
            ]

        self.assertEqual(
            results.count(True),
            1,
        )
        self.assertEqual(
            results.count(False),
            1,
        )

    def test_ws_auth_007_expired_ticket_is_rejected(
        self,
    ):
        with patch.object(
            ws_auth,
            "WS_TICKET_MAX_TTL_SECONDS",
            1,
        ):
            issued = self._issue()

        time.sleep(1.2)

        result = consume_ws_ticket(
            raw_ticket=issued.ticket
        )

        self.assertIsNone(result)

    def test_ws_auth_008_inactive_child_is_rejected_after_issue(
        self,
    ):
        issued = self._issue()

        self.child.is_active = False
        self.child.save(
            update_fields=[
                "is_active",
                "updated_at",
            ]
        )

        first = consume_ws_ticket(
            raw_ticket=issued.ticket
        )

        self.assertIsNone(first)

        # El ticket ya fue consumido por GETDEL incluso aunque
        # el User actual no haya superado la revalidación.
        self.child.is_active = True
        self.child.save(
            update_fields=[
                "is_active",
                "updated_at",
            ]
        )

        second = consume_ws_ticket(
            raw_ticket=issued.ticket
        )

        self.assertIsNone(second)

    def test_ws_auth_009_malformed_ticket_is_rejected(
        self,
    ):
        for candidate in (
            "",
            "not-base64%%%!",
            "short",
            None,
        ):
            with self.subTest(
                candidate=candidate
            ):
                self.assertIsNone(
                    consume_ws_ticket(
                        raw_ticket=candidate
                    )
                )

    def test_ws_auth_010_expired_access_cannot_issue(
        self,
    ):
        with self.assertRaises(
            WSTicketAccessExpiredError
        ):
            issue_ws_ticket(
                user_id=self.child.pk,
                access_expires_at=int(
                    time.time()
                ),
            )

    def test_ws_auth_011_corrupt_redis_payload_fails_closed(
        self,
    ):
        raw_ticket = secrets.token_urlsafe(
            WS_TICKET_BYTES
        )
        key = ws_auth._ticket_key(
            raw_ticket
        )

        self.client.set(
            key,
            "{not-json",
            ex=30,
        )

        with self.assertRaises(
            WSTicketUnavailableError
        ):
            consume_ws_ticket(
                raw_ticket=raw_ticket
            )

        self.assertFalse(
            self.client.exists(key)
        )

    def test_ws_auth_012_redis_down_fails_closed_on_issue(
        self,
    ):
        unavailable = Redis.from_url(
            "redis://127.0.0.1:1/1",
            socket_connect_timeout=0.2,
            socket_timeout=0.2,
            decode_responses=True,
        )

        try:
            with patch.object(
                ws_auth,
                "_redis_client",
                return_value=unavailable,
            ):
                with self.assertRaises(
                    WSTicketUnavailableError
                ):
                    self._issue()
        finally:
            unavailable.close()

    def test_ws_auth_013_redis_down_fails_closed_on_consume(
        self,
    ):
        raw_ticket = secrets.token_urlsafe(
            WS_TICKET_BYTES
        )

        unavailable = Redis.from_url(
            "redis://127.0.0.1:1/1",
            socket_connect_timeout=0.2,
            socket_timeout=0.2,
            decode_responses=True,
        )

        try:
            with patch.object(
                ws_auth,
                "_redis_client",
                return_value=unavailable,
            ):
                with self.assertRaises(
                    WSTicketUnavailableError
                ):
                    consume_ws_ticket(
                        raw_ticket=raw_ticket
                    )
        finally:
            unavailable.close()
