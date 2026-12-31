"""HTTP surface for the relay service layer.

Endpoints: GET /health probes Postgres, Redis, and the
channel; GET /stats returns the channel report with ledger
totals; POST /publish, /poll, /ack, /nack, /cancel, and
/advance accept JSON bodies and drive the service core.
"""

from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from relay_service.config import ServiceConfig
from relay_service.core import RelayService


def make_handler(service: RelayService) -> type[BaseHTTPRequestHandler]:
    """Build a request handler class bound to one service."""

    class RelayHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:
            return None

        def _send(self, payload: dict[str, Any], status: int = 200) -> None:
            body = json.dumps(payload, sort_keys=True).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _body(self) -> dict[str, Any]:
            length = int(self.headers.get("Content-Length") or 0)
            if length == 0:
                return {}
            return json.loads(self.rfile.read(length).decode("utf-8"))

        def do_GET(self) -> None:
            if self.path == "/health":
                self._send(service.health())
            elif self.path == "/stats":
                self._send(service.stats())
            else:
                self._send({"error": "unknown path"}, status=404)

        def do_POST(self) -> None:
            data = self._body()
            try:
                if self.path == "/publish":
                    chosen = service.publish(
                        str(data["topic"]),
                        str(data.get("payload", "")),
                        float(data.get("deliver_after", 0.0)),
                        data.get("message_id"),
                    )
                    self._send({"message_id": chosen})
                elif self.path == "/poll":
                    rows = service.poll(int(data.get("max_messages", 10)))
                    self._send({"deliveries": rows})
                elif self.path == "/ack":
                    self._send({"done": service.ack(str(data["message_id"]))})
                elif self.path == "/nack":
                    self._send({"done": service.nack(str(data["message_id"]))})
                elif self.path == "/cancel":
                    done = service.cancel(str(data["message_id"]))
                    self._send({"done": done})
                elif self.path == "/advance":
                    moment = service.advance(float(data["seconds"]))
                    self._send({"now": moment})
                else:
                    self._send({"error": "unknown path"}, status=404)
            except (KeyError, ValueError) as exc:
                self._send({"error": str(exc)}, status=400)

    return RelayHandler


def serve(config: ServiceConfig | None = None) -> None:
    """Run the HTTP service until interrupted."""
    settings = config or ServiceConfig.from_env()
    service = RelayService(settings)
    server = ThreadingHTTPServer(
        (settings.api_host, settings.api_port), make_handler(service)
    )
    try:
        server.serve_forever()
    finally:
        service.close()
