import base64
import hashlib
import json
import time
from urllib.parse import urlparse

from .config import BODY_TYPES


class Recorder:

    def __init__(self, run_dir, save_bodies):
        self.run_dir = run_dir
        self.bodies_dir = run_dir / "bodies"
        self.save_bodies = save_bodies
        self.records = {}
        self.websockets = []
        self.console_log = []

    def attach(self, context, page):
        context.on("request", self.on_request)
        context.on("response", self.on_response)
        context.on("requestfailed", self.on_failed)
        context.on("requestfinished", self.on_finished)
        page.on("websocket", self.on_websocket)
        page.on("console", self.on_console)
        page.on("pageerror", self.on_pageerror)
        self._attached = (context, page)

    def detach(self):
        # The crawler reuses one context for many pages, so each page's
        # Recorder must stop listening before the next one starts.
        context, page = self._attached
        context.remove_listener("request", self.on_request)
        context.remove_listener("response", self.on_response)
        context.remove_listener("requestfailed", self.on_failed)
        context.remove_listener("requestfinished", self.on_finished)
        page.remove_listener("websocket", self.on_websocket)
        page.remove_listener("console", self.on_console)
        page.remove_listener("pageerror", self.on_pageerror)

    def failed_count(self):
        return sum(1 for r in self.records.values() if r["failure"])

    def write_files(self):
        with open(self.run_dir / "records.json", "w") as f:
            json.dump(list(self.records.values()), f, indent=2)
        with open(self.run_dir / "websockets.json", "w") as f:
            json.dump(self.websockets, f, indent=2)
        with open(self.run_dir / "console.json", "w") as f:
            json.dump(self.console_log, f, indent=2)

    # ---- network ---------------------------------------------------------

    def on_request(self, request):
        self.records[request] = {
            "method": request.method,
            "url": request.url,
            "start": time.time(),
            "resource_type": request.resource_type,
            "request_headers": request.headers,
            "post_data": request.post_data,
            "host": urlparse(request.url).hostname,
            "status": None,
            "duration_ms": None,
            "response_headers": None,
            "failure": None,
            "finished": False,
            "timing": None,
            "sizes": None,
            "bytes": 0,
            "server_ip": None,
            "server_port": None,
            "tls": None,
            "redirected_from": None,
            "redirect_chain": None,
            "redirected": False,
            "body_path": None,
            "body_sha256": None,
            "body_size": None,
            "body_err": None
        }
        prev = request.redirected_from
        if prev is not None:
            prev_rec = self.records.get(prev)
            if prev_rec is not None:
                prev_rec["redirected"] = True
                chain = prev_rec["redirect_chain"] or [prev_rec["url"]]
                rec = self.records[request]
                rec["redirected_from"] = prev_rec["url"]
                rec["redirect_chain"] = chain + [request.url]

    def on_response(self, response):
        rec = self.records.get(response.request)
        if rec is not None:
            addr = response.server_addr()
            if addr is not None:
                rec["server_ip"] = addr["ipAddress"]
                rec["server_port"] = addr["port"]
            sec = response.security_details()
            if sec is not None:
                rec["tls"] = {
                    "protocol": sec.get("protocol"),
                    "issuer": sec.get("issuer"),
                    "subject": sec.get("subjectName"),
                    "valid_from": sec.get("validFrom"),
                    "valid_to": sec.get("validTo")
                }
            rec["status"] = response.status
            rec["response_headers"] = response.headers

    def on_failed(self, request):
        rec = self.records.get(request)
        if rec is not None:
            rec["failure"] = request.failure

    def save_body(self, request, rec):
        response = request.response()
        if response is None:
            return
        try:
            data = response.body()
        except Exception as e:
            rec["body_err"] = str(e)
            return

        digest = hashlib.sha256(data).hexdigest()
        path = self.bodies_dir / digest
        if not path.exists():
            path.write_bytes(data)

        rec["body_sha256"] = digest
        rec["body_size"] = len(data)
        rec["body_path"] = str(path.relative_to(self.run_dir))

    def on_finished(self, request):
        rec = self.records.get(request)
        if rec is None:
            return
        rec["finished"] = True
        timing = request.timing
        rec["timing"] = timing
        if timing["responseEnd"] >= 0:
            rec["duration_ms"] = round(timing["responseEnd"])
        else:
            rec["duration_ms"] = round((time.time() - rec["start"]) * 1000)

        if self.save_bodies and rec["resource_type"] in BODY_TYPES:
            self.save_body(request, rec)

        try:
            sizes = request.sizes()
        except Exception:
            return
        rec["sizes"] = sizes
        rec["bytes"] = sizes["responseHeadersSize"] + sizes["responseBodySize"]

    # ---- websockets ------------------------------------------------------

    def on_websocket(self, ws):
        socket = {
            "url": ws.url,
            "opened": time.time(),
            "closed": None,
            "error": None,
            "frames": []
        }
        self.websockets.append(socket)

        # These stay nested on purpose: each websocket gets its own `socket`
        # dict, and a closure is the simplest way to remember which one.
        def add_frame(direction, payload):
            if isinstance(payload, bytes):
                data = base64.b64encode(payload).decode()
                kind = "binary"
            else:
                data = payload
                kind = "text"
            socket["frames"].append({
                "time": time.time(),
                "direction": direction,
                "type": kind,
                "data": data
            })

        def on_close(_ws):
            socket["closed"] = time.time()

        def on_error(error):
            socket["error"] = str(error)

        ws.on("framesent", lambda payload: add_frame("sent", payload))
        ws.on("framereceived", lambda payload: add_frame("received", payload))
        ws.on("close", on_close)
        ws.on("socketerror", on_error)

    # ---- page console ----------------------------------------------------

    def on_console(self, msg):
        location = msg.location
        self.console_log.append({
            "kind": "console",
            "time": time.time(),
            "type": msg.type,
            "text": msg.text,
            "url": location.get("url"),
            "line": location.get("lineNumber"),
            "column": location.get("columnNumber")
        })

    def on_pageerror(self, error):
        self.console_log.append({
            "kind": "pageerror",
            "time": time.time(),
            "type": error.name,
            "text": error.message,
            "stack": error.stack
        })
