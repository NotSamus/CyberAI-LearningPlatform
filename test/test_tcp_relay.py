"""The relay ./dev.sh --lan puts in front of JupyterHub (deploy/scripts/tcp_relay.py), no database:
bytes go through unchanged both ways, also a large answer and after the sender is done sending."""
import asyncio
import importlib.util
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "deploy" / "scripts" / "tcp_relay.py"
spec = importlib.util.spec_from_file_location("tcp_relay", SCRIPT)
tcp_relay = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tcp_relay)


async def check():
    async def answer(reader, writer):           # stands in for the hub: reads everything, answers big
        request = await reader.read()           # until the client is done sending
        writer.write(request.upper() * 100_000)
        await writer.drain()
        writer.close()

    target = await asyncio.start_server(answer, "127.0.0.1", 0)
    target_port = target.sockets[0].getsockname()[1]
    relay = await tcp_relay.relay("127.0.0.1", 0, "127.0.0.1", target_port)
    relay_port = relay.sockets[0].getsockname()[1]

    for _ in range(3):
        reader, writer = await asyncio.open_connection("127.0.0.1", relay_port)
        writer.write(b"hello")
        writer.write_eof()
        assert await asyncio.wait_for(reader.read(), 5) == b"HELLO" * 100_000
        writer.close()

    target.close()                              # nothing behind the relay: the connection just closes
    await target.wait_closed()
    reader, writer = await asyncio.open_connection("127.0.0.1", relay_port)
    assert await asyncio.wait_for(reader.read(), 5) == b""
    relay.close()


def test_relay_passes_bytes_both_ways():
    asyncio.run(check())
