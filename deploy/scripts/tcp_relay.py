"""Passes every TCP connection made to one address on to another, both ways, unchanged.

./dev.sh --lan runs it for JupyterHub:  python3 tcp_relay.py <this computer's address> 8081 127.0.0.1 8081
The hub's container is published on 127.0.0.1 only, and this plain program takes port 8081 on the network
address: some servers (trucyber8) drop the traffic Docker forwards into containers, but let other
computers reach programs running on the server itself, like the site on 3000."""
import asyncio
import sys


async def pipe(reader, writer):
    try:
        while data := await reader.read(65536):
            writer.write(data)
            await writer.drain()
        if writer.can_write_eof():
            writer.write_eof()          # this side is done sending; answers can still come the other way
    except OSError:
        writer.close()                  # a reset: drop the other side too, so its pipe ends as well


async def relay(listen_host, listen_port, target_host, target_port):
    async def handle(client_reader, client_writer):
        try:
            target_reader, target_writer = await asyncio.open_connection(target_host, target_port)
        except OSError:
            client_writer.close()
            return
        await asyncio.gather(pipe(client_reader, target_writer), pipe(target_reader, client_writer))
        target_writer.close()
        client_writer.close()

    return await asyncio.start_server(handle, listen_host, listen_port)


async def main(listen_host, listen_port, target_host, target_port):
    server = await relay(listen_host, int(listen_port), target_host, int(target_port))
    await server.serve_forever()


if __name__ == "__main__":
    try:
        asyncio.run(main(*sys.argv[1:5]))
    except OSError as error:
        sys.exit(f"   The relay from {sys.argv[1]}:{sys.argv[2]} to {sys.argv[3]}:{sys.argv[4]} failed: {error}")
    except KeyboardInterrupt:
        pass
