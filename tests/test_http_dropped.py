"""A browser that closes its tab drops its connection: that is normal and logs nothing."""
from __future__ import annotations

import io
import logging

import pytest

from scrimmage.assembler import http_handler
from scrimmage.assembler.http_handler import _Handler, _Server


class _Dropping(io.RawIOBase):
    def __init__(self, exc):
        self.exc = exc

    def writable(self):
        return True

    def write(self, b):
        raise self.exc


def _handler(exc) -> _Handler:
    h = _Handler.__new__(_Handler)
    h.path = "/api/part/state?since=11"
    h.command = "GET"
    h.request_version = "HTTP/1.1"
    h.requestline = "GET /api/part/state?since=11 HTTP/1.1"
    h.wfile = _Dropping(exc)
    h._api = lambda method, url: (200, {"ok": True})
    h._authorized = lambda: True
    return h


@pytest.mark.parametrize("exc", [ConnectionAbortedError(10053, "aborted"), ConnectionResetError(),
                                 BrokenPipeError()])
def test_dropped_connection_is_not_an_error(exc, caplog):
    with caplog.at_level(logging.DEBUG, logger="scrimmage.assembler"):
        _handler(exc)._handle("GET")
    assert not [r for r in caplog.records if r.levelno >= logging.WARNING]


def test_other_errors_still_logged(caplog):
    h = _handler(ConnectionAbortedError())

    def boom(method, url):
        raise ValueError("real bug")
    h._api = boom
    h.wfile = io.BytesIO()
    with caplog.at_level(logging.ERROR, logger="scrimmage.assembler"):
        h._handle("GET")
    assert any("unexpected error" in r.getMessage() for r in caplog.records)


def test_server_quiet_about_dropped_connection(capsys):
    srv = _Server.__new__(_Server)
    try:
        raise ConnectionAbortedError(10053, "aborted")
    except ConnectionAbortedError:
        srv.handle_error(None, ("127.0.0.1", 1))
    assert capsys.readouterr().err == ""


def test_server_still_reports_other_errors(capsys):
    srv = _Server.__new__(_Server)
    try:
        raise ValueError("real bug")
    except ValueError:
        srv.handle_error(None, ("127.0.0.1", 1))
    assert "real bug" in capsys.readouterr().err


def test_server_used_by_app():
    from scrimmage.assembler import server
    assert server._Server is http_handler._Server
