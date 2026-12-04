"""The end to end tests run their own server process and drive a browser with Playwright's
synchronous API, which keeps an event loop running in the test thread. The per-test event loop
and in-process server clean up of pytest-jupyter must stay out of the way."""
import pytest


@pytest.fixture(autouse=True)
def jp_asyncio_loop():
    yield None


@pytest.fixture(autouse=True)
def jp_server_cleanup():
    yield
