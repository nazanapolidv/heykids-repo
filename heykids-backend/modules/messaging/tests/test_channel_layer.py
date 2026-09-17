import asyncio
import uuid

from asgiref.sync import async_to_sync

from django.conf import settings
from django.test import SimpleTestCase

from channels.exceptions import ChannelFull
from channels.layers import get_channel_layer
from channels_redis.core import RedisChannelLayer

from redis import Redis


class MessagingChannelLayerConfigurationTests(
    SimpleTestCase
):
    def test_channel_001_configuration_matches_m4(
        self,
    ):
        config = settings.CHANNEL_LAYERS[
            "default"
        ]

        self.assertEqual(
            settings.ASGI_APPLICATION,
            "config.asgi.application",
        )
        self.assertEqual(
            config["BACKEND"],
            (
                "channels_redis.core."
                "RedisChannelLayer"
            ),
        )

        layer_config = config["CONFIG"]

        self.assertEqual(
            layer_config["capacity"],
            100,
        )
        self.assertEqual(
            layer_config["expiry"],
            60,
        )
        self.assertEqual(
            layer_config["group_expiry"],
            120,
        )

        redis_host = layer_config[
            "hosts"
        ][0]

        self.assertEqual(
            redis_host["address"],
            settings.CHANNEL_LAYER_REDIS_URL,
        )
        self.assertEqual(
            redis_host["socket_timeout"],
            10,
        )
        self.assertEqual(
            redis_host["socket_connect_timeout"],
            1,
        )

        self.assertTrue(
            settings.CHANNEL_LAYER_REDIS_URL.endswith(
                "/0"
            )
        )

    def test_channel_002_default_layer_is_redis(
        self,
    ):
        layer = get_channel_layer()

        self.assertIsInstance(
            layer,
            RedisChannelLayer,
        )


class MessagingChannelLayerRedisTests(
    SimpleTestCase
):
    def setUp(self):
        self.prefix = (
            "heykids:channels:test:"
            f"{uuid.uuid4().hex}"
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
            self.redis.close
        )
        self.addCleanup(
            self._cleanup_test_keys
        )

    def _cleanup_test_keys(self):
        keys = list(
            self.redis.scan_iter(
                match=f"{self.prefix}*"
            )
        )

        if keys:
            self.redis.delete(*keys)

    def _layer(
        self,
        *,
        capacity=100,
    ):
        return RedisChannelLayer(
            hosts=[
                {
                    "address": (
                        settings.CHANNEL_LAYER_REDIS_URL
                    ),
                    "socket_timeout": 10,
                    "socket_connect_timeout": 1,
                },
            ],
            prefix=self.prefix,
            capacity=capacity,
            expiry=60,
            group_expiry=120,
        )

    def test_channel_003_send_receive_real_redis(
        self,
    ):
        async def scenario():
            layer = self._layer()

            try:
                channel = await layer.new_channel(
                    "m4.test"
                )

                event = {
                    "type": (
                        "internal.message_created"
                    ),
                    "message_id": str(
                        uuid.uuid4()
                    ),
                    "conversation_id": str(
                        uuid.uuid4()
                    ),
                }

                await layer.send(
                    channel,
                    event,
                )

                received = await asyncio.wait_for(
                    layer.receive(channel),
                    timeout=3,
                )

                self.assertEqual(
                    received,
                    event,
                )
            finally:
                await layer.flush()

        async_to_sync(scenario)()

    def test_channel_004_group_fanout_real_redis(
        self,
    ):
        async def scenario():
            layer = self._layer()

            try:
                channel_a = (
                    await layer.new_channel(
                        "m4.a"
                    )
                )
                channel_b = (
                    await layer.new_channel(
                        "m4.b"
                    )
                )

                group = "messaging.user.test"

                await layer.group_add(
                    group,
                    channel_a,
                )
                await layer.group_add(
                    group,
                    channel_b,
                )

                event = {
                    "type": (
                        "internal.message_created"
                    ),
                    "message_id": str(
                        uuid.uuid4()
                    ),
                    "conversation_id": str(
                        uuid.uuid4()
                    ),
                }

                await layer.group_send(
                    group,
                    event,
                )

                result_a = await asyncio.wait_for(
                    layer.receive(channel_a),
                    timeout=3,
                )
                result_b = await asyncio.wait_for(
                    layer.receive(channel_b),
                    timeout=3,
                )

                self.assertEqual(
                    result_a,
                    event,
                )
                self.assertEqual(
                    result_b,
                    event,
                )
            finally:
                await layer.flush()

        async_to_sync(scenario)()

    def test_channel_005_capacity_is_enforced(
        self,
    ):
        async def scenario():
            layer = self._layer(
                capacity=1
            )

            try:
                channel = await layer.new_channel(
                    "m4.capacity"
                )

                await layer.send(
                    channel,
                    {
                        "type": "m4.test",
                        "value": 1,
                    },
                )

                with self.assertRaises(
                    ChannelFull
                ):
                    await layer.send(
                        channel,
                        {
                            "type": "m4.test",
                            "value": 2,
                        },
                    )
            finally:
                await layer.flush()

        async_to_sync(scenario)()

    def test_channel_006_receive_survives_redis8_idle_cycle(
        self,
    ):
        """
        Compatibilidad explícita con redis-py 8.x.

        RedisChannelLayer usa un blocking receive interno
        con ciclos de aproximadamente cinco segundos.
        Esperamos más que ese ciclo antes de publicar.
        """

        async def scenario():
            layer = self._layer()

            try:
                channel = await layer.new_channel(
                    "m4.redis8"
                )

                event = {
                    "type": "m4.redis8.probe",
                    "value": 1,
                }

                async def delayed_send():
                    await asyncio.sleep(6)
                    await layer.send(
                        channel,
                        event,
                    )

                sender = asyncio.create_task(
                    delayed_send()
                )

                received = await asyncio.wait_for(
                    layer.receive(channel),
                    timeout=10,
                )

                await sender

                self.assertEqual(
                    received,
                    event,
                )
            finally:
                await layer.flush()

        async_to_sync(scenario)()
