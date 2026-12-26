"""币安公共行情本地转发（仅用于出站必须走 HTTP 代理的环境）。

应用内 web/binance_spot.py 的 httpx 客户端设置了 trust_env=False（刻意不读系统代理），
在没有直连出口的机器上会 ConnectError。本脚本在本机起一个只走 GET 的转发口，
把请求经代理转给币安公共行情域名；应用侧只需设置：

    BINANCE_API_BASE=http://127.0.0.1:8899

用法：
    python deploy/binance_relay.py [port]
环境变量：
    BINANCE_UPSTREAM  上游，默认 https://data-api.binance.vision
    BINANCE_PROXY     上游代理，默认 http://127.0.0.1:18080

直连正常的机器不需要本脚本，直接跑 start.sh 即可。
"""
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx

UPSTREAM = os.environ.get("BINANCE_UPSTREAM", "https://data-api.binance.vision").rstrip("/")
PROXY = os.environ.get("BINANCE_PROXY", "http://127.0.0.1:18080")
_client = httpx.Client(proxy=PROXY, timeout=20, trust_env=False)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_GET(self):
        try:
            r = _client.get(UPSTREAM + self.path)
        except httpx.HTTPError as exc:
            body = ('{"code":-1,"msg":"relay error %s"}' % type(exc).__name__).encode()
            self.send_response(502)
        else:
            body = r.content
            self.send_response(r.status_code)
            self.send_header("content-type", r.headers.get("content-type", "application/json"))
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8899
    print(f"binance relay: http://127.0.0.1:{port} -> {UPSTREAM} via {PROXY}", flush=True)
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
