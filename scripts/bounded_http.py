"""
The one exchange of the lease scenario transport (ADR 0114).

A redirect is an answer like any other and is never followed, and no proxy is used. The host
must be an IP address, so no name is looked up. Connecting, writing the request and reading the
answer, from the status line to the last byte, are bounded by one total time, so an answer that
arrives a few bytes at a time is cut off wherever it is. At most a cap of bytes is read from an
answer. An answer that is shorter than its declared length, or that declares no length and is
not chunked, is a failure too, because a cut cannot be told from the end. A failure is the
status 0 with a fixed text that holds the name of the error class and nothing else, because the
message of an error from the HTTP library can hold a header value, and the key is one.
"""

from __future__ import annotations

import ipaddress
import socket
import time
import urllib.request
from collections.abc import Callable
from http.client import HTTPConnection, HTTPException, HTTPResponse, IncompleteRead
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from _typeshed import ReadableBuffer, WriteableBuffer

# One read asks for no more than this many bytes.
CHUNK_BYTES = 4096


class ResponseTooLargeError(Exception):
    """An answer holds more bytes than its cap."""


class ResponseTooSlowError(Exception):
    """The total time of an exchange passed before it ended."""


class ResponseLengthUnknownError(Exception):
    """An answer has no declared length and is not chunked, so a cut looks like the end."""


def _time_left(deadline: float) -> float:
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise ResponseTooSlowError
    return remaining


def _check_expired(deadline: float) -> None:
    if time.monotonic() >= deadline:
        raise ResponseTooSlowError


class _DeadlineSocket(socket.socket):
    """
    A connected socket that stops waiting at a deadline.

    Before every receive and every send the time left is worked out and the wait is cut to the
    shorter of that and the time of one operation. http.client reads through a file object
    that calls recv_into on this socket, so the status line and the header lines are bounded
    too, and it writes the request with sendall, whose timeout is the total for the call.
    """

    def __init__(self, fileno: int, deadline: float, timeout: float) -> None:
        super().__init__(fileno=fileno)
        self._deadline = deadline
        self._limit = timeout

    def _arm(self) -> None:
        self.settimeout(min(self._limit, _time_left(self._deadline)))

    def recv_into(self, buffer: WriteableBuffer, nbytes: int = 0, flags: int = 0) -> int:
        self._arm()
        try:
            return super().recv_into(buffer, nbytes, flags)
        except TimeoutError:
            _check_expired(self._deadline)
            raise

    def sendall(self, data: ReadableBuffer, flags: int = 0, /) -> None:
        self._arm()
        try:
            super().sendall(data, flags)
        except TimeoutError:
            _check_expired(self._deadline)
            raise


def _connection_class(deadline: float, timeout: float) -> type[HTTPConnection]:
    class BoundedConnection(HTTPConnection):
        def connect(self) -> None:
            # A name raises ValueError here, before any lookup.
            ipaddress.ip_address(self.host)
            self.timeout = min(timeout, _time_left(deadline))
            try:
                super().connect()
            except TimeoutError:
                _check_expired(deadline)
                raise
            self.sock = _DeadlineSocket(self.sock.detach(), deadline, timeout)

    return BoundedConnection


class _BoundedHandler(urllib.request.HTTPHandler):
    def __init__(self, deadline: float, timeout: float) -> None:
        super().__init__()
        self._connection = _connection_class(deadline, timeout)

    def http_open(self, req: urllib.request.Request) -> HTTPResponse:
        return self.do_open(self._connection, req)


_FAILURES = (
    OSError,
    ValueError,
    HTTPException,
    ResponseTooLargeError,
    ResponseTooSlowError,
    ResponseLengthUnknownError,
)


def _failure(error: Exception) -> tuple[int, str]:
    return 0, f"transport error: {type(error).__name__}"


def _read_text(read1: Callable[[int], bytes], cap: int) -> str:
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = read1(min(CHUNK_BYTES, cap + 1 - total))
        if not chunk:
            return b"".join(chunks).decode("utf-8")
        total += len(chunk)
        if total > cap:
            raise ResponseTooLargeError
        chunks.append(chunk)


def _opener(deadline: float, timeout: float) -> urllib.request.OpenerDirector:
    """
    An opener with only the handlers an exchange needs: plain http bounded by the deadline.
    There is no redirect handler, so a redirect comes back as an answer like any other, and no
    error processor, so every status comes back the same way. There is no proxy handler and no
    handler for any other scheme, so another scheme fails as a URLError and no environment
    setting is read.
    """
    opener = urllib.request.OpenerDirector()
    for handler in (
        _BoundedHandler(deadline, timeout),
        urllib.request.UnknownHandler(),
    ):
        opener.add_handler(handler)
    return opener


def send(
    request: urllib.request.Request,
    *,
    timeout: float,
    total_timeout: float,
    cap: int,
) -> tuple[int, str]:
    deadline = time.monotonic() + total_timeout
    opener = _opener(deadline, timeout)
    try:
        with opener.open(request) as response:
            text = _read_text(response.read1, cap)
            # read1 never compares the bytes read with the declared length. A length still
            # owed at the end of the read means the answer was cut.
            if response.length:
                raise IncompleteRead(b"")
            if response.length is None and not response.chunked:
                raise ResponseLengthUnknownError
            return int(response.status), text
    except _FAILURES as error:
        return _failure(error)
