# Copyright 2026 Google Inc.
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
Pytest configuration and shared fixtures for the test suite.
"""

import pytest

from firebase_functions import params

# pylint: disable=protected-access


@pytest.fixture(autouse=True)
def _cleanup_params():
    """Clear the global params registry so each test runs with a clean state."""
    params._params.clear()
    yield
    params._params.clear()


@pytest.fixture
def slow_default_app_init(monkeypatch):
    """Start with no default Firebase app and make creating one slow enough for
    concurrent callers to overlap inside ``initialize_app()``."""
    # pylint: disable=import-outside-toplevel
    import time

    import firebase_admin

    existing = firebase_admin._apps.pop(firebase_admin._DEFAULT_APP_NAME, None)
    original_init = firebase_admin.App.__init__

    def slow_init(self, *args, **kwargs):
        time.sleep(0.05)
        original_init(self, *args, **kwargs)

    monkeypatch.setattr(firebase_admin.App, "__init__", slow_init)
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "test-project")
    yield
    firebase_admin._apps.pop(firebase_admin._DEFAULT_APP_NAME, None)
    if existing is not None:
        firebase_admin._apps[firebase_admin._DEFAULT_APP_NAME] = existing


@pytest.fixture
def run_concurrently():
    """Run a callable on several threads released together; return raised exceptions."""
    return _run_concurrently


def _run_concurrently(target, count=8):
    # pylint: disable=import-outside-toplevel
    import threading

    barrier = threading.Barrier(count)
    errors = []

    def worker():
        barrier.wait()
        try:
            target()
        except Exception as e:  # pylint: disable=broad-except
            errors.append(e)

    threads = [threading.Thread(target=worker) for _ in range(count)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    return errors
