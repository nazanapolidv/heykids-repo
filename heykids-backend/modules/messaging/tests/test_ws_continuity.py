from concurrent.futures import (
    ThreadPoolExecutor,
)
from unittest.mock import patch
from uuid import uuid4

from django.conf import settings
from django.test import SimpleTestCase

from redis import Redis

from modules.messaging import ws_continuity
from modules.messaging.ws_continuity import (
    WSContinuitySnapshot,
    WSContinuityUnavailableError,
    check_ws_continuity,
    establish_ws_continuity,
)


class WSContinuityTests(
    SimpleTestCase
):
    def setUp(self):
        self.epoch_key = (
            "heykids:messaging:"
            "ws-continuity:test:"
            f"{uuid4().hex}:epoch"
        )

        self.epoch_patch = patch.object(
            ws_continuity,
            "WS_CONTINUITY_EPOCH_KEY",
            self.epoch_key,
        )

        self.epoch_patch.start()
        self.addCleanup(
            self.epoch_patch.stop
        )

        self.redis = Redis.from_url(
            settings.CHANNEL_LAYER_REDIS_URL,
            socket_connect_timeout=1,
            socket_timeout=1,
            decode_responses=True,
        )

        self.assertTrue(
            self.redis.ping()
        )

        self.addCleanup(
            self._cleanup_redis
        )
        self.addCleanup(
            self.redis.close
        )

    def _cleanup_redis(self):
        self.redis.delete(
            self.epoch_key
        )

    def test_ws_continuity_001_establish_creates_epoch(
        self,
    ):
        snapshot = establish_ws_continuity()

        self.assertIsInstance(
            snapshot,
            WSContinuitySnapshot,
        )

        self.assertTrue(
            snapshot.run_id
        )
        self.assertTrue(
            snapshot.epoch
        )

        self.assertEqual(
            self.redis.get(
                self.epoch_key
            ),
            snapshot.epoch,
        )

    def test_ws_continuity_002_new_connections_share_generation(
        self,
    ):
        first = establish_ws_continuity()
        second = establish_ws_continuity()

        self.assertEqual(
            first,
            second,
        )

    def test_ws_continuity_003_current_snapshot_is_valid(
        self,
    ):
        snapshot = establish_ws_continuity()

        self.assertTrue(
            check_ws_continuity(
                snapshot=snapshot
            )
        )

    def test_ws_continuity_004_missing_epoch_invalidates_without_recreating(
        self,
    ):
        snapshot = establish_ws_continuity()

        self.redis.delete(
            self.epoch_key
        )

        self.assertFalse(
            check_ws_continuity(
                snapshot=snapshot
            )
        )

        self.assertIsNone(
            self.redis.get(
                self.epoch_key
            )
        )

    def test_ws_continuity_005_changed_epoch_invalidates_snapshot(
        self,
    ):
        snapshot = establish_ws_continuity()

        self.redis.set(
            self.epoch_key,
            "different-generation",
        )

        self.assertFalse(
            check_ws_continuity(
                snapshot=snapshot
            )
        )

        self.assertEqual(
            self.redis.get(
                self.epoch_key
            ),
            "different-generation",
        )

    def test_ws_continuity_006_changed_run_id_invalidates_snapshot(
        self,
    ):
        current = establish_ws_continuity()

        stale = WSContinuitySnapshot(
            run_id=(
                "definitely-not-current-run-id"
            ),
            epoch=current.epoch,
        )

        self.assertFalse(
            check_ws_continuity(
                snapshot=stale
            )
        )

    def test_ws_continuity_007_concurrent_establish_uses_single_epoch(
        self,
    ):
        with ThreadPoolExecutor(
            max_workers=8
        ) as executor:
            futures = [
                executor.submit(
                    establish_ws_continuity
                )
                for _ in range(16)
            ]

            snapshots = [
                future.result(
                    timeout=10
                )
                for future in futures
            ]

        run_ids = {
            snapshot.run_id
            for snapshot in snapshots
        }
        epochs = {
            snapshot.epoch
            for snapshot in snapshots
        }

        self.assertEqual(
            len(run_ids),
            1,
        )
        self.assertEqual(
            len(epochs),
            1,
        )

        self.assertEqual(
            self.redis.get(
                self.epoch_key
            ),
            snapshots[0].epoch,
        )

    def test_ws_continuity_008_redis_unavailable_fails_closed(
        self,
    ):
        unavailable = Redis.from_url(
            "redis://127.0.0.1:1/0",
            socket_connect_timeout=0.2,
            socket_timeout=0.2,
            decode_responses=True,
        )

        try:
            with patch.object(
                ws_continuity,
                "_redis_client",
                return_value=unavailable,
            ):
                with self.assertRaises(
                    WSContinuityUnavailableError
                ):
                    establish_ws_continuity()

                with self.assertRaises(
                    WSContinuityUnavailableError
                ):
                    check_ws_continuity(
                        snapshot=(
                            WSContinuitySnapshot(
                                run_id="run-id",
                                epoch="epoch",
                            )
                        )
                    )
        finally:
            unavailable.close()
