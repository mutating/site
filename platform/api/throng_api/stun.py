"""STUN Binding for IPv4 Compute peers (RFC 8489, sections 6 and 14.2).

The API process and its public DNS edge both run this dependency-free responder.
The edge must see and answer its own UDP packets to report the peer's real mapping.
"""

import asyncio
import socket
import struct
import time
from contextlib import asynccontextmanager

_COOKIE = 0x2112A442
_REQUEST = struct.pack("!HHI", 0x0001, 0, _COOKIE)
_SUCCESS = struct.pack("!HHI", 0x0101, 12, _COOKIE)
_MAX_PER_IP = 64
_MAX_TOTAL = 2048


def binding_response(request: bytes, address: tuple[str, int]) -> bytes:
    """Build one fixed-size XOR-MAPPED-ADDRESS response for a validated request."""
    host, port = address
    ip = int.from_bytes(socket.inet_aton(host), "big")
    mapped = struct.pack("!HHHHI", 0x0020, 8, 1, port ^ (_COOKIE >> 16), ip ^ _COOKIE)
    return _SUCCESS + request[8:] + mapped


class BindingServer(asyncio.DatagramProtocol):
    """Bound both reflected traffic and memory even with many distinct addresses."""

    def __init__(self):
        self.paused = False
        self.second = -1
        self.counts: dict[str, int] = {}
        self.total = 0

    def connection_made(self, transport):
        self.transport = transport

    def pause_writing(self):
        self.paused = True

    def resume_writing(self):
        self.paused = False

    def datagram_received(self, data, addr):
        # Compute sends a bare Binding request. Ignore all other packets without
        # sending errors, accepting destination overrides or echoing attributes.
        if self.paused or len(data) != 20 or not data.startswith(_REQUEST) or not addr[1]:
            return
        now = int(time.monotonic())
        if self.second != now:
            self.second = now
            self.total = 0
            self.counts.clear()
        host = addr[0]
        count = self.counts.get(host, 0)
        if self.total >= _MAX_TOTAL or count >= _MAX_PER_IP:
            return
        self.total += 1
        self.counts[host] = count + 1
        self.transport.sendto(binding_response(data, addr), addr)


@asynccontextmanager
async def listener(host: str, port: int | None):
    """Bind during application startup. A configured but busy port fails startup."""
    if port is None:
        yield None
        return
    transport, _ = await asyncio.get_running_loop().create_datagram_endpoint(
        BindingServer, local_addr=(host, port), family=socket.AF_INET
    )
    try:
        yield transport.get_extra_info("sockname")
    finally:
        transport.abort()  # No pending reply is useful after the listener stops.


async def serve_edge():
    async with listener("0.0.0.0", 3478):
        await asyncio.Event().wait()


if __name__ == "__main__":
    asyncio.run(serve_edge())
