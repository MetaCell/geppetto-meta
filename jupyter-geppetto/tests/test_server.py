"""The server extension mounted on a real Jupyter server."""
import json

import pytest
from tornado.httpclient import HTTPClientError

from web_client import BUNDLE_CONTENT, HOME_PAGE_CONTENT


async def test_extension_is_loaded(jp_serverapp):
    extension = jp_serverapp.extension_manager.extensions["jupyter_geppetto"]
    assert extension.enabled
    assert "jupyter_geppetto" in jp_serverapp.extension_manager.extension_points


async def test_home_page(jp_fetch):
    response = await jp_fetch("geppetto")
    assert response.code == 200
    assert response.body.decode() == HOME_PAGE_CONTENT


async def test_home_page_with_trailing_slash(jp_fetch):
    response = await jp_fetch("geppetto/")
    assert response.body.decode() == HOME_PAGE_CONTENT


async def test_web_client_files(jp_fetch):
    response = await jp_fetch("geppetto", "build", "main.bundle.js")
    assert response.code == 200
    assert response.body.decode() == BUNDLE_CONTENT


async def test_web_client_files_under_the_frontend_context_path(jp_fetch):
    """The frontend build loads its images, fonts and code chunks from <contextPath>/geppetto/build."""
    response = await jp_fetch("org.geppetto.frontend", "geppetto", "build", "main.bundle.js")
    assert response.code == 200
    assert response.body.decode() == BUNDLE_CONTENT


async def test_application_route(jp_fetch):
    response = await jp_fetch("api", "echo", params={"text": "hi", "times": "3"})
    assert response.body.decode() == "hi hi hi"


async def test_application_route_default_arguments(jp_fetch):
    response = await jp_fetch("api", "echo", params={"text": "hi", "unused_local": "x"})
    assert response.body.decode() == "hi"


async def test_application_route_headers_and_binary_body(jp_fetch):
    response = await jp_fetch("api", "data")
    assert response.headers["Content-Type"] == "application/octet-stream"
    assert response.body == b"\x00\x01\x02"


async def test_application_post_route(jp_fetch):
    response = await jp_fetch("api", "submit", method="POST", body="value=42")
    assert json.loads(response.body) == {"received": "42"}


async def test_routes_are_mounted_under_the_base_url(jp_serverapp, jp_base_url, jp_fetch):
    assert jp_base_url != "/"  # pytest-jupyter serves under a base url, as JupyterHub does
    response = await jp_fetch("api", "whoami")
    assert json.loads(response.body) == {"authenticated": True}


async def test_routes_require_authentication(jp_serverapp, jp_base_url, http_server_client):
    for path in ("geppetto", "api/whoami"):
        with pytest.raises(HTTPClientError) as error:
            await http_server_client.fetch(jp_base_url + path, follow_redirects=False)
        # Browsers are redirected to the login page, other clients are refused
        assert error.value.code in (302, 403), path
        if error.value.code == 302:
            assert "/login" in error.value.response.headers["Location"]


async def test_web_client_files_are_public(jp_serverapp, jp_base_url, http_server_client):
    response = await http_server_client.fetch(jp_base_url + "geppetto/build/main.bundle.js")
    assert response.body.decode() == BUNDLE_CONTENT
