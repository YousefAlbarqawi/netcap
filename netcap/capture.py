import json
import time
import typer
from rich.console import Console
from urllib.parse import urlparse
from pathlib import Path
from datetime import datetime
import hashlib
import base64
from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeout, Error as PlaywrightError

console = Console()
app = typer.Typer()
NETCAP_VERSION = "0.1.0"
FORMAT_VERSION = 1
MAX_SCROLLS = 30
BODY_TYPES = {"document", "xhr", "fetch", "script"}
STORAGE_JS = """() => {
    const dump = (store) => {
        const out = {};
        for (let i = 0; i < store.length; i++) {
            const key = store.key(i);
            out[key] = store.getItem(key);
        }
        return out;
    };
    return {
        origin: location.origin,
        local: dump(localStorage),
        session: dump(sessionStorage),
    };
}"""
def save_login(url, path, chrome):
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False, channel="chrome" if chrome else None)
        context = browser.new_context()
        page = context.new_page()
        try:
            page.goto(url)
        except PlaywrightError as e:
            console.print(f"[red]Navigation failed:[/red] {str(e).splitlines()[0]}")
            raise typer.Exit(code=1)
        console.print("[cyan]Log in inside the browser window, then come back here and press 'Enter'[/cyan]")
        input()
        context.storage_state(path=path)
        browser.close()
    console.print(f"Session saved to [cyan]{path}[/cyan]")
@app.command()
def capture(url: str, seconds: int = 0, out: str = "out", har: bool = False, bodies: bool = False, scroll: bool = False, screenshot: bool = False, headed: bool = False, login: str | None = None, chrome: bool = False, session: str | None = None):
    t0 = time.time()
    started_at = datetime.now().isoformat(timespec="seconds")
    if not url.startswith("https://") and not url.startswith("http://"):
        url = f"https://{url}"
    hostname = urlparse(url).hostname
    if hostname is None:
        console.print("[red]Url is not valid[/red] [yellow]hint: https://example.com[/yellow]")
        raise typer.Exit(code=1)
    if login:
        save_login(url, login, chrome)
        raise typer.Exit()
        
    if session and not Path(session).exists():
        console.print(f"[red]Session file not found:[/red] {session}")
        raise typer.Exit(code=1)
   
    domain = hostname.removeprefix("www.")
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    run_dir = Path(out) / f"{domain}-{timestamp}"
    run_dir.mkdir(parents=True, exist_ok=False)
    bodies_dir = run_dir / "bodies"
    if bodies:
        bodies_dir.mkdir()


    records = {}
    websockets = []
    console_log = []

    def on_request(request):
        records[request] = {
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
            prev_rec = records.get(prev)
            if prev_rec is not None:
                prev_rec["redirected"] = True
                chain = prev_rec["redirect_chain"] or [prev_rec["url"]]
                rec = records[request]
                rec["redirected_from"] = prev_rec["url"]
                rec["redirect_chain"] = chain + [request.url]

    def on_response(response):
        rec = records.get(response.request)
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

    def on_failed(request):
        rec = records.get(request)
        if rec is not None:
            rec["failure"] = request.failure

    def save_body(request, rec):
        response = request.response()
        if response is None:
            return
        try:
            data = response.body()
        except Exception as e:
            rec["body_err"] = str(e)
            return

        digest = hashlib.sha256(data).hexdigest()
        path = bodies_dir / digest
        if not path.exists():
            path.write_bytes(data)

        rec["body_sha256"] = digest
        rec["body_size"] = len(data)
        rec["body_path"] = str(path.relative_to(run_dir))

    def on_finished(request):
        rec = records.get(request)
        if rec is None:
            return
        rec["finished"] = True
        timing = request.timing
        rec["timing"] = timing
        if timing["responseEnd"] >= 0:
            rec["duration_ms"] = round(timing["responseEnd"])
        else:
            rec["duration_ms"] = round((time.time() - rec["start"]) * 1000)

        if bodies and rec["resource_type"] in BODY_TYPES:
            save_body(request, rec)

        try:
            sizes = request.sizes()
        except Exception:
            return
        rec["sizes"] = sizes
        rec["bytes"] = sizes["responseHeadersSize"] + sizes["responseBodySize"]

    def on_websocket(ws):
        socket = {
            "url": ws.url,
            "opened": time.time(),
            "closed": None,
            "error": None,
            "frames": []
        }
        websockets.append(socket)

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

    def scroll_page(page): 
        steps = 0
        for _ in range(MAX_SCROLLS):
            before = page.evaluate("document.documentElement.scrollHeight")
            page.mouse.wheel(0, 800)
            page.wait_for_timeout(700)
            steps += 1

            at_bottom = page.evaluate(
                "window.scrollY + window.innerHeight >= document.documentElement.scrollHeight - 5"
            )
            after = page.evaluate("document.documentElement.scrollHeight")
            if at_bottom and after == before:
                break
        return steps

    def wiggle_mouse(page):
        page.mouse.move(100, 100)
        page.mouse.move(400, 300, steps=10)
        page.mouse.move(700, 200, steps=10)

    def snapshot(page, context):
        try:
            cookies = context.cookies()
        except Exception as e:
            cookies = {"error": str(e)}
        with open(run_dir / "cookies.json", "w") as f:
            json.dump(cookies, f, indent=2)

        frames = []
        storage = []
        for frame in page.frames:
            parent = frame.parent_frame
            frames.append({
                "url": frame.url,
                "name": frame.name,
                "parent_url": parent.url if parent else None
            })
            try:
                storage.append(frame.evaluate(STORAGE_JS))
            except Exception as e:
                storage.append({"origin": frame.url, "error": str(e)})
        with open(run_dir / "frames.json", "w") as f:
            json.dump(frames, f, indent=2)
        with open(run_dir / "storage.json", "w") as f:
            json.dump(storage, f, indent=2)

        try:
            (run_dir / "page.html").write_text(page.content(), encoding="utf-8")
        except Exception as e:
            console.print(f"[yellow]Couldn't save HTML: {e}[/yellow]")

        if screenshot:
            try:
                page.screenshot(path=run_dir / "page.png", full_page=True)
            except Exception as e:
                console.print(f"[yellow]Couldn't take screenshot: {e}[/yellow]")

    def on_console(msg):
        location = msg.location
        console_log.append({
            "kind": "console",
            "time": time.time(),
            "type": msg.type,
            "text": msg.text,
            "url": location.get("url"),
            "line": location.get("lineNumber"),
            "column": location.get("columnNumber")
        })

    def on_pageerror(error):
        console_log.append({
            "kind": "pageerror",
            "time": time.time(),
            "type": error.name,
            "text": error.message,
            "stack": error.stack
        })

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=not headed, channel="chrome" if chrome else None)
        context_options = {}
        if har:
            context_options["record_har_path"] = run_dir / "capture.har"
            context_options["record_har_content"] = "embed"
        if session:
            context_options["storage_state"] = session
        context = browser.new_context(**context_options) 
        context.on("request", on_request)
        context.on("response", on_response)
        context.on("requestfailed", on_failed)
        context.on("requestfinished", on_finished)
        page = context.new_page()
        page.on("websocket", on_websocket)
        page.on("console", on_console)
        page.on("pageerror", on_pageerror)
        nav_error = None
        try:
            page.goto(url, wait_until="load", timeout=30000)
        except PlaywrightTimeout:
            console.print("[yellow]Page never finished loading, using what we captured[/yellow]")
        except PlaywrightError as e:
            nav_error = str(e).splitlines()[0]
            console.print(f"[red]Navigation failed:[/red] {nav_error}")
        if seconds > 0:
            console.print(f"Recording for {seconds}s more")
        if scroll and nav_error is None:
            wiggle_mouse(page)
            try:
                steps = scroll_page(page)
                console.print(f"Scrolled {steps} steps")
            except PlaywrightError as e:
                console.print(f"[yellow]Scrolling stopped: {str(e).splitlines()[0]}[/yellow]")
        page.wait_for_timeout(seconds * 1000)
        snapshot(page, context)
        final_url = page.url
        context.close()
        browser.close()
        with open(run_dir / "records.json", "w") as f:
            json.dump(list(records.values()), f, indent=2)
        with open(run_dir / "websockets.json", "w") as f:
            json.dump(websockets, f, indent=2)
        with open(run_dir / "console.json", "w") as f:
            json.dump(console_log, f, indent=2)
        meta = {
            "format_version": FORMAT_VERSION,
            "netcap_version": NETCAP_VERSION,
            "url": url,
            "final_url": final_url,
            "started_at": started_at,
            "nav_error": nav_error,
            "duration_s": round(time.time() - t0, 1) ,
            "options": {
                "out": out,
                "seconds": seconds,
                "har": har,
                "bodies": bodies,
                "scroll": scroll,
                "screenshot": screenshot,
                "headed": headed,
                "session": session is not None,
                "chrome": chrome
            },
            "counts": {
                "requests": len(records),
                "failed": sum(1 for r in records.values() if r["failure"]),
                "websockets": len(websockets),
                "console": len(console_log)
            },
            "files": sorted(p.name for p in run_dir.iterdir())
        }
        with open(run_dir / "meta.json", "w") as f:
            json.dump(meta, f, indent=2)
        failed = sum(1 for r in records.values() if r["failure"])
        console.print(f"Captured [green]{len(records)}[/green] requests, [green]{len(websockets)}[/green] websockets ([red] {failed}[/red] failed requests) in {time.time() - t0:.1f}s -> [cyan]{run_dir}[/cyan]")