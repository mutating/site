"""Public UDP endpoint used by both Compute peers and the API edge."""

import asyncio
import runpy
import socket
import struct
from pathlib import Path
from unittest.mock import Mock

import pytest
import yaml

from throng_api import stun

ROOT = Path(__file__).resolve().parents[4]
REQUEST = bytes.fromhex("0001 0000 2112a442  b7e7a701bc34d686fa87dfae")


def test_binding_vector_and_invalid_packets():
    """Check the RFC 5769 IPv4 mapping and never echo arbitrary datagrams."""
    server = stun.BindingServer()
    transport = Mock()
    server.connection_made(transport)
    sender = ("192.0.2.1", 32853)
    for data in (
        b"",
        REQUEST[:-1],
        b"\x00\x02" + REQUEST[2:],
        REQUEST[:4] + bytes(4) + REQUEST[8:],
        REQUEST + bytes(2048),
    ):
        server.datagram_received(data, sender)
    server.datagram_received(REQUEST, (sender[0], 0))
    transport.sendto.assert_not_called()
    server.datagram_received(REQUEST, sender)
    transport.sendto.assert_called_once_with(
        bytes.fromhex("0101 000c 2112a442 b7e7a701bc34d686fa87dfae 0020 0008 0001 a147 e112a643"),
        sender,
    )


def test_rates_bound_memory_and_reset(monkeypatch):
    """Changing the source port does not bypass the per-host response budget."""
    server = stun.BindingServer()
    transport = Mock()
    server.connection_made(transport)
    monkeypatch.setattr(stun, "_MAX_PER_IP", 1)
    monkeypatch.setattr(stun, "_MAX_TOTAL", 2)
    monkeypatch.setattr(stun.time, "monotonic", lambda: 100.5)
    server.datagram_received(REQUEST, ("192.0.2.1", 1234))
    server.datagram_received(REQUEST, ("192.0.2.1", 1235))
    server.datagram_received(REQUEST, ("192.0.2.2", 1234))
    server.datagram_received(REQUEST, ("192.0.2.3", 1234))
    assert server.counts == {"192.0.2.1": 1, "192.0.2.2": 1}
    assert transport.sendto.call_count == 2
    monkeypatch.setattr(stun.time, "monotonic", lambda: 101.0)
    server.datagram_received(REQUEST, ("192.0.2.1", 1234))
    assert server.counts == {"192.0.2.1": 1}
    assert transport.sendto.call_count == 3


@pytest.mark.anyio
@pytest.mark.parametrize("settings", [{"stun_port": 0}], indirect=True)
async def test_real_binding_during_api_lifespan(app):
    """Use the real listener and verify the observed address, cookie and transaction."""
    async with app.router.lifespan_context(app):
        target = app.state.stun_address
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as client:
            client.setblocking(False)
            client.bind(("127.0.0.1", 0))
            loop = asyncio.get_running_loop()
            await loop.sock_sendto(client, REQUEST, target)
            async with asyncio.timeout(2):
                data, origin = await loop.sock_recvfrom(client, 1024)
            assert origin == target
            assert data[:20] == b"\x01\x01\x00\x0c" + REQUEST[4:]
            attribute, length, family, port, address = struct.unpack("!HHHHI", data[20:])
            assert (attribute, length, family) == (32, 8, 1)
            assert port ^ 0x2112 == client.getsockname()[1]
            assert address ^ 0x2112A442 == int.from_bytes(socket.inet_aton("127.0.0.1"), "big")
    await asyncio.sleep(0)
    async with stun.listener(*target) as rebound:
        assert rebound == target


@pytest.mark.anyio
async def test_disabled_listener():
    """Unit tests and local API processes do not compete for a UDP port by default."""
    async with stun.listener("127.0.0.1", None) as target:
        assert target is None


def test_standalone_edge_module(monkeypatch):
    """Run the exact edge entry point with its never-ending event already signalled."""
    original = asyncio.run

    def run_until_bound(coro):
        async def start():
            loop = asyncio.get_running_loop()
            transport = Mock()

            async def bind(protocol, local_addr, family):
                assert local_addr == ("0.0.0.0", 3478)
                assert family == socket.AF_INET
                return transport, protocol()

            event = asyncio.Event()
            event.set()
            monkeypatch.setattr(loop, "create_datagram_endpoint", bind)
            with monkeypatch.context() as local:
                local.setattr(asyncio, "Event", lambda: event)
                await coro
            transport.abort.assert_called_once_with()

        original(start())

    monkeypatch.setattr(asyncio, "run", run_until_bound)
    runpy.run_path(stun.__file__, run_name="__main__")


def test_deployments_serve_binding_at_both_public_addresses():
    """Both A records need a listener. Container operators need the same API proxy
    directives as managed hosts so a full relay frame reaches FastAPI.
    """
    playbooks = ROOT / "infra/playbooks"
    (origin,) = yaml.safe_load((playbooks / "setup-platform.yml").read_text())
    (proxy,) = yaml.safe_load((playbooks / "setup-proxy.yml").read_text())
    env = next(
        item["ansible.builtin.copy"]["content"]
        for item in origin["tasks"]
        if item.get("ansible.builtin.copy", {}).get("dest") == "/etc/throng/throng.env"
    )
    for template in (env, (ROOT / "deploy/server.env.example").read_text()):
        assert "THRONG_STUN_HOST=0.0.0.0" in template
        assert "THRONG_STUN_PORT=3478" in template
    assert "platform/api/throng_api/stun.py" in str(proxy["tasks"])
    for play in (origin, proxy):
        assert "tasks/compute-stun-firewall.yml" in str(play["tasks"])
    config = (ROOT / "deploy/nginx.conf.j2").read_text()
    guide = (ROOT / "platform/api/README.md").read_text().split("docker compose up --build", 1)[1]
    for directive in ("client_max_body_size 0", "proxy_request_buffering off"):
        assert f"{directive};" in config
        assert directive in guide.split("uv run throng-api migrate", 1)[0]
    assert "client_max_body_size 3m;" in config
    assert "client_max_body_size 100m;" not in config


def test_first_proxy_check_skips_uninstalled_service():
    """A dry run predicts unit installation without creating the file for systemd."""
    (play,) = yaml.safe_load((ROOT / "infra/playbooks/setup-proxy.yml").read_text())
    (start,) = (
        task
        for group in play["tasks"]
        for task in group.get("block", [])
        if task.get("ansible.builtin.systemd_service", {}).get("name") == "compute-stun.service"
    )
    assert start.get("when") == "not ansible_check_mode or not proxy_stun_unit.changed"


@pytest.mark.anyio
@pytest.mark.parametrize("recover", [True, False])
async def test_stalled_socket_bounds_buffer_and_releases_port(monkeypatch, recover):
    """A local UDP write stall must not grow the queue or block shutdown.

    Lower the transport's watermark, stall its socket and either let the
    queue drain before shutdown or close it while datagrams remain pending.
    """
    loop = asyncio.get_running_loop()
    create = loop.create_datagram_endpoint
    send = socket.socket.sendto
    pending = None
    paused = True

    async def capture(*args, **kwargs):
        nonlocal pending
        pending = await create(*args, **kwargs)
        return pending

    def blocked(sock, *args):
        if paused and sock.fileno() == listener.fileno():
            raise BlockingIOError
        return send(sock, *args)

    monkeypatch.setattr(loop, "create_datagram_endpoint", capture)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as client:
        client.bind(("127.0.0.1", 0))
        client.setblocking(False)
        try:
            async with stun.listener("127.0.0.1", 0) as target:
                transport, server = pending
                listener = transport.get_extra_info("socket")
                transport.set_write_buffer_limits(high=1, low=0)
                monkeypatch.setattr(socket.socket, "sendto", blocked)
                for _ in range(3):
                    server.datagram_received(REQUEST, client.getsockname())
                size = transport.get_write_buffer_size()
                assert size > 0
                if recover:
                    server.datagram_received(REQUEST, client.getsockname())
                    assert transport.get_write_buffer_size() == size
                    paused = False
                    async with asyncio.timeout(2):
                        while transport.get_write_buffer_size():
                            await loop.sock_recvfrom(client, 1024)
                    probe = REQUEST[:8] + b"x" * 12
                    server.datagram_received(probe, client.getsockname())
                    async with asyncio.timeout(2):
                        while True:
                            data, _ = await loop.sock_recvfrom(client, 1024)
                            if data[8:20] == probe[8:]:
                                break
            await asyncio.sleep(0)
            assert listener.fileno() == -1
            async with stun.listener(*target) as rebound:
                assert rebound == target
        finally:
            transport.abort()
