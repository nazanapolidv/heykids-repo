import io
import json
import logging
import unittest

from contextlib import redirect_stderr

from config.logging_privacy import (
    SafeFrameworkFormatter,
    SafeStreamHandler,
    django_logging_config,
    uvicorn_logging_config,
)


CANARY = "QA_SYNTHETIC_FRAMEWORK_SECRET"


class Unformattable:

    def __str__(self):
        raise RuntimeError(CANARY)

    def __repr__(self):
        raise RuntimeError(CANARY)


class BrokenStream:

    def write(self, value):
        raise OSError(CANARY)

    def flush(self):
        pass


def record(
    name="uvicorn.error",
    level=logging.ERROR,
    msg=CANARY,
    args=(),
    exc_info=None,
):

    return logging.LogRecord(
        name,
        level,
        "/synthetic/" + CANARY,
        1,
        msg,
        args,
        exc_info,
    )


class FrameworkPrivacyTests(unittest.TestCase):

    def setUp(self):

        self.formatter = SafeFrameworkFormatter()

    def format(self, value):

        raw = self.formatter.format(value)

        self.assertNotIn(CANARY, raw)
        self.assertNotIn("Traceback", raw)

        return json.loads(raw)

    def test_message_and_arguments_are_never_formatted(self):

        value = record(
            msg=Unformattable(),
            args=(Unformattable(),),
        )

        result = self.format(value)

        self.assertEqual(
            result["component"],
            "uvicorn.error",
        )

    def test_nested_exception_and_traceback_are_omitted(self):

        import sys

        try:

            try:
                raise ValueError(CANARY)

            except ValueError as exc:
                raise RuntimeError(CANARY) from exc

        except RuntimeError:

            value = record(
                exc_info=sys.exc_info()
            )

            value.stack_info = CANARY
            value.exc_text = CANARY

            result = self.format(value)

        self.assertTrue(result["exception"])

        self.assertEqual(
            result["event"], "exception"
        )

    def test_http_status_preserved_without_request_data(self):

        value = record(
            name="uvicorn.access",
            level=logging.INFO,
            args=(
                CANARY,
                "GET",
                "/path?token=" + CANARY,
                "1.1",
                200,
            ),
        )

        result = self.format(value)

        self.assertEqual(
            result["status_code"], 200
        )

        self.assertEqual(
            result["event"], "http_access"
        )

    def test_invalid_http_status_is_omitted(self):

        for invalid in (
            True, -1, 600, CANARY,
        ):

            with self.subTest(value=invalid):

                value = record(
                    name="uvicorn.access",
                    args=(
                        "client",
                        "GET",
                        "/",
                        "1.1",
                        invalid,
                    ),
                )

                result = self.format(value)

                self.assertNotIn(
                    "status_code", result
                )

    def test_django_status_and_request_object(self):

        value = record(
            name="django.request"
        )

        value.status_code = 500
        value.request = Unformattable()

        result = self.format(value)

        self.assertEqual(
            result["status_code"], 500
        )

        self.assertEqual(
            result["component"],
            "django.request",
        )

    def test_logger_name_and_level_are_allowlisted(self):

        value = record(
            name="django.security." + CANARY
        )

        value.levelname = CANARY

        result = self.format(value)

        self.assertEqual(
            result["component"],
            "django.security",
        )

        self.assertEqual(
            result["level"], "ERROR"
        )

        unknown = self.format(
            record(name=CANARY)
        )

        self.assertEqual(
            unknown["component"],
            "framework",
        )

    def test_sink_failure_does_not_print_original_record(self):

        handler = SafeStreamHandler(
            BrokenStream()
        )

        handler.setFormatter(
            self.formatter
        )

        captured = io.StringIO()

        with redirect_stderr(captured):

            handler.emit(
                record(
                    args=(CANARY,)
                )
            )

        self.assertEqual(
            captured.getvalue(), ""
        )

    def test_configuration_scope_and_propagation(self):

        django = django_logging_config()
        uvicorn = uvicorn_logging_config()

        self.assertFalse(
            django["disable_existing_loggers"]
        )

        self.assertFalse(
            uvicorn["disable_existing_loggers"]
        )

        for config in (django, uvicorn):

            self.assertNotIn(
                "root", config
            )

            for name, logger in config["loggers"].items():

                self.assertFalse(
                    logger["propagate"]
                )

                self.assertFalse(
                    name.startswith("modules.")
                )

        self.assertNotIn(
            "uvicorn.access",
            django["loggers"],
        )

        self.assertIn(
            "uvicorn.access",
            uvicorn["loggers"],
        )


if __name__ == "__main__":
    unittest.main()
