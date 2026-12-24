# Copyright 2022 Google Inc.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
"""
Internal utils tests.
"""

import datetime as _dt
import logging
from os import environ, path

import firebase_admin
import pytest
from flask import Flask

import firebase_functions.private.util as _util
from firebase_functions.private.util import (
    _on_call_valid_body,
    _unsafe_decode_id_token,
    deep_merge,
    ensure_default_app,
    firebase_config,
    normalize_path,
    timestamp_conversion,
)

test_bucket = "python-functions-testing.appspot.com"
test_config_file = path.join(path.dirname(path.realpath(__file__)), "firebase_config_test.json")


def test_firebase_config_loads_from_env_json():
    """
    Testing firebase_config can be read from the
    FIREBASE_CONFIG env var as a JSON string.
    """
    environ["FIREBASE_CONFIG"] = f'{{"storageBucket": "{test_bucket}"}}'
    assert firebase_config().storage_bucket == test_bucket, (
        "Failure, firebase_config did not load from env variable."
    )


def test_firebase_config_loads_from_env_file():
    """
    Testing firebase_config can be read from the
    FIREBASE_CONFIG env var as a file path.
    """
    environ["FIREBASE_CONFIG"] = test_config_file
    assert firebase_config().storage_bucket == test_bucket, (
        "Failure, firebase_config did not load from env variable."
    )


def test_timestamp_conversion_supported_formats():
    """
    Testing shared timestamp conversion handles supported RTDB and CloudEvent formats.
    """
    timestamps = [
        (
            "2024-04-10T12:00:00.000Z",
            _dt.datetime(2024, 4, 10, 12, 0, tzinfo=_dt.timezone.utc),
        ),
        (
            "2024-04-10T12:00:00.123456Z",
            _dt.datetime(2024, 4, 10, 12, 0, 0, 123456, tzinfo=_dt.timezone.utc),
        ),
        (
            "2024-04-10T12:00:00.123456+05:30",
            _dt.datetime(
                2024,
                4,
                10,
                12,
                0,
                0,
                123456,
                tzinfo=_dt.timezone(_dt.timedelta(hours=5, minutes=30)),
            ),
        ),
        (
            "2024-04-10T12:00:00.123456-0700",
            _dt.datetime(
                2024,
                4,
                10,
                12,
                0,
                0,
                123456,
                tzinfo=_dt.timezone(-_dt.timedelta(hours=7)),
            ),
        ),
        (
            "2023-01-01T12:34:56.123456789Z",
            _dt.datetime(2023, 1, 1, 12, 34, 56, 123456, tzinfo=_dt.timezone.utc),
        ),
        (
            "2023-01-01T12:34:56.123456789+05:30",
            _dt.datetime(
                2023,
                1,
                1,
                12,
                34,
                56,
                123456,
                tzinfo=_dt.timezone(_dt.timedelta(hours=5, minutes=30)),
            ),
        ),
        (
            "2025-10-30T21:15:51Z",
            _dt.datetime(2025, 10, 30, 21, 15, 51, tzinfo=_dt.timezone.utc),
        ),
    ]

    for input_timestamp, expected_datetime in timestamps:
        assert timestamp_conversion(input_timestamp) == expected_datetime


def test_normalize_document_path():
    """
    Testing "document" path passed to Firestore event listener
    is normalized.
    """
    test_path = "/test/document/"
    assert normalize_path(test_path) == "test/document", "Failure, path was not normalized."

    test_path1 = "//////test/document//////////"
    assert normalize_path(test_path1) == "test/document", "Failure, path was not normalized."

    test_path2 = "test/document"
    assert normalize_path(test_path2) == "test/document", (
        "Failure, path should not be changed if it is already normalized."
    )


def test_toplevel_keys():
    dict1 = {"baz": {"answer": 42, "qux": "quux"}, "foo": "bar"}
    dict2 = {"baz": {"answer": 33}}
    result = deep_merge(dict1, dict2)
    assert "foo" in result
    assert "baz" in result


def test_nested_merge():
    dict1 = {"baz": {"answer": 42, "qux": "quux"}, "foo": "bar"}
    dict2 = {"baz": {"answer": 33}}
    result = deep_merge(dict1, dict2)
    assert result["baz"]["answer"] == 33
    assert result["baz"]["qux"] == "quux"


def test_does_not_modify_originals():
    dict1 = {"baz": {"answer": 42, "qux": "quux"}, "foo": "bar"}
    dict2 = {"baz": {"answer": 33}}
    deep_merge(dict1, dict2)
    assert dict1["baz"]["answer"] == 42
    assert dict2["baz"]["answer"] == 33


def test_unsafe_decode_token():
    # pylint: disable=line-too-long
    test_token = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiJmaXJlYmFzZSIsIm5hbWUiOiJKb2huIERvZSJ9.74A24Y821E7CZx8aYCsCKo0Y-W0qXwqME-14QlEMcB0"
    result = _unsafe_decode_id_token(test_token)
    assert result["sub"] == "firebase"
    assert result["name"] == "John Doe"


def _valid_body(body: str) -> bool:
    with Flask(__name__).test_request_context(
        method="POST", data=body, content_type="application/json"
    ) as ctx:
        return _on_call_valid_body(ctx.request)


def test_on_call_valid_body_logs_extra_field_keys_without_values(caplog):
    with caplog.at_level(logging.WARNING):
        assert not _valid_body('{"data": {}, "extraKey": "secretValue"}')
    assert "Request body has extra fields: ['extraKey']" in caplog.text
    assert "secretValue" not in caplog.text


def test_on_call_valid_body_escapes_newlines_in_extra_field_keys(caplog):
    with caplog.at_level(logging.WARNING):
        assert not _valid_body('{"data": {}, "a\\nFAKE LOG LINE": 1}')
    assert "\n" not in caplog.text.rstrip("\n")


def test_on_call_valid_body_logs_only_key_names_when_data_is_missing(caplog):
    with caplog.at_level(logging.WARNING):
        assert not _valid_body('{"secretKey": "secretValue"}')
    assert "Request body is missing data. Fields: ['secretKey']" in caplog.text
    assert "secretValue" not in caplog.text


def test_on_call_valid_body_does_not_log_non_object_body_when_data_is_missing(caplog):
    for body in (
        '["secretValue"]',
        '["data", "secretValue"]',
        '"data secretValue"',
        "123",
    ):
        caplog.clear()
        with caplog.at_level(logging.WARNING):
            assert not _valid_body(body)
        assert "Request body is missing data." in caplog.text
        assert "secretValue" not in caplog.text


def test_on_call_valid_body_rejects_empty_body(caplog):
    with caplog.at_level(logging.WARNING):
        assert not _valid_body("")
    assert "Request is missing body." in caplog.text


def test_on_call_valid_body_rejects_malformed_json_without_logging_it(caplog):
    with caplog.at_level(logging.WARNING):
        assert not _valid_body("{secretValue")
    assert "Request body is not valid JSON." in caplog.text
    assert "Request is missing body." not in caplog.text
    assert "secretValue" not in caplog.text


def test_on_call_valid_body_accepts_any_data_value_without_logging(caplog):
    for body in (
        '{"data": {}}',
        '{"data": "value"}',
        '{"data": 123}',
        '{"data": null}',
        '{"data": [1, 2, 3]}',
    ):
        caplog.clear()
        with caplog.at_level(logging.WARNING):
            assert _valid_body(body), body
        assert caplog.text == ""


@pytest.mark.usefixtures("slow_default_app_init")
def test_ensure_default_app_initializes_once_under_concurrent_calls(run_concurrently):
    errors = run_concurrently(ensure_default_app)

    assert errors == []
    assert firebase_admin._DEFAULT_APP_NAME in firebase_admin._apps


@pytest.mark.usefixtures("slow_default_app_init")
def test_ensure_default_app_accepts_default_app_registered_concurrently(monkeypatch):
    def initialize_elsewhere_then_lose():
        firebase_admin.initialize_app()
        firebase_admin.initialize_app()

    monkeypatch.setattr(_util, "initialize_app", initialize_elsewhere_then_lose)

    ensure_default_app()

    assert firebase_admin._DEFAULT_APP_NAME in firebase_admin._apps


@pytest.mark.usefixtures("slow_default_app_init")
def test_ensure_default_app_propagates_initialization_errors(monkeypatch):
    def invalid_config():
        raise ValueError("Invalid FIREBASE_CONFIG")

    monkeypatch.setattr(_util, "initialize_app", invalid_config)

    with pytest.raises(ValueError, match="Invalid FIREBASE_CONFIG"):
        ensure_default_app()


@pytest.mark.usefixtures("slow_default_app_init")
def test_ensure_default_app_keeps_existing_default_app():
    app = firebase_admin.initialize_app(options={"projectId": "user-project"})

    ensure_default_app()

    assert firebase_admin.get_app() is app
