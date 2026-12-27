"""Python H5 workload with per-response checks. Historical sources stay unchanged."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import http.client
import http.server
import os
from pathlib import Path
import socket
import struct
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "python/tests"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "comparison/harness/python"))

import common
import echo_owner
import http_echo
import ncp

HOST = "127.0.0.1"


def reference(n):
    # Independent packing; the owners use their own cached generator.
    body = bytearray(n * 12)
    state = 0x2545F4914F6CDD1D
    for i in range(n):
        state = (state * 6364136223846793005 + 1442695040888963407) & ((1 << 64) - 1)
        struct.pack_into("<I", body, i * 4, 1 + (state >> 33) % 1000)
        struct.pack_into("<d", body, n * 4 + i * 8, (state >> 20) % 100 / 10.0 + 0.1)
    return bytes(body)


def check_sdk(reply, n, senders, times):
    if not n:
        return reply.body == {"count": 13} and type(reply.body["count"]) is int and not reply.arrays
    if type(reply.body) is not dict or set(reply.body) != {"senders", "times"} or len(reply.arrays) != 2:
        return False
    for name, dtype, expected in (("senders", "u32", senders), ("times", "f64", times)):
        a = reply.body[name]
        if not isinstance(a, ncp.Array) or a.dtype != dtype or tuple(a.shape) != (n,) or a.data != expected:
            return False
    return True


def serve(job):
    carrier, layer = job["carrier"], job["layer"]
    with tempfile.TemporaryDirectory(dir="/tmp") as tmp:
        path = os.path.join(tmp, "s")
        if layer == "sdk":
            if carrier == "pipe":
                # Only frames on stdout. The supervisor passes both fds to the client.
                if ncp.serve_stdio(echo_owner.make_owner()) != "closed":
                    raise RuntimeError("incomplete session")
                return
            if carrier == "unix":
                server = ncp.UnixServer(echo_owner.make_owner, path).start()
                endpoint = path
            else:
                server = ncp.TcpServer(echo_owner.make_owner).start()
                endpoint = server.address[1]
            try:
                print(endpoint, flush=True)
                sys.stdin.read()
            finally:
                server.stop()
        elif layer.startswith("http"):
            with http.server.HTTPServer((HOST, 0), http_echo.Echo) as server:
                print(server.server_address[1], flush=True)
                # Exactly one persistent connection. Completion closes the client socket.
                server.handle_request()
        else:
            import grpc
            import grpc_echo

            respond = common.Responder()
            handler = grpc.unary_unary_rpc_method_handler(lambda data, context: respond(data))
            with ThreadPoolExecutor(max_workers=1) as pool:
                server = grpc.server(pool, options=grpc_echo.OPTIONS)
                server.add_generic_rpc_handlers(
                    (grpc.method_handlers_generic_handler("bench.Echo", {"Call": handler}),)
                )
                if carrier == "unix":
                    address = f"unix:{path}"
                    server.add_insecure_port(address)
                else:
                    port = server.add_insecure_port(f"{HOST}:0")
                    address = f"{HOST}:{port}"
                server.start()
                print(address, flush=True)
                sys.stdin.read()
                server.stop(None).wait()


@contextmanager
def caller(job, endpoint):
    carrier, layer, n = job["carrier"], job["layer"], job["outputs"]
    expected = reference(n)
    senders, times = expected[: 4 * n], expected[4 * n :]
    if layer == "sdk":
        if carrier == "pipe":
            channel = ncp.StreamChannel.from_fds(*map(int, endpoint.split(":")))
        elif carrier == "unix":
            channel = ncp.connect_unix(endpoint)
        else:
            channel = ncp.connect_tcp(HOST, int(endpoint))
        with ncp.Client(channel, echo_owner.CONTRACT) as client:

            def call(req):
                tick, count = req
                reply = client.call("spikes", {"step": tick, "n": count})
                if reply.seq != tick + 1 or not check_sdk(reply, n, senders, times):
                    raise ValueError(f"SDK response {tick}")
                return [tick, count]

            yield call
        return

    def checked(exchange):
        def call(req):
            tick, count = req
            header = common.request(tick, count)
            response = common.incoming(exchange(common.outgoing(header)))
            if response[:16] != header or response[16:] != expected:
                raise ValueError(f"control response {tick}")
            return [tick, count]

        return call

    if layer.startswith("http"):
        connection = http.client.HTTPConnection(HOST, int(endpoint))
        connection.connect()
        connection.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        try:

            def exchange(data):
                connection.request(
                    "POST", "/echo", body=data, headers={"Content-Type": "application/octet-stream"}
                )
                response = connection.getresponse()
                if response.status != 200:
                    raise RuntimeError("HTTP status")
                return response.read()

            yield checked(exchange)
        finally:
            connection.close()
    else:
        import grpc
        import grpc_echo

        with grpc.insecure_channel(endpoint, options=grpc_echo.OPTIONS) as channel:
            stub = channel.unary_unary(grpc_echo.METHOD)
            yield checked(lambda data: stub(data, wait_for_ready=True))
