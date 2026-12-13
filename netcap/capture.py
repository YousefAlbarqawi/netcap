import json
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

import typer
from playwright.sync_api import sync_playwright

from .console import console
from .login import save_login
from .visit import capture_page

app = typer.Typer()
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
    options = {
        "out": out,
        "seconds": seconds,
        "har": har,
        "bodies": bodies,
        "scroll": scroll,
        "screenshot": screenshot,
        "headed": headed,
        "session": session is not None,
        "chrome": chrome
    }

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=not headed, channel="chrome" if chrome else None)
        context_options = {}
        if har:
            context_options["record_har_path"] = run_dir / "capture.har"
            context_options["record_har_content"] = "embed"
        if session:
            context_options["storage_state"] = session
        context = browser.new_context(**context_options)
        result = capture_page(context, url, run_dir, options)
        context.close()
        browser.close()

    # The HAR file only appears once the context is closed, so list files again
    meta_path = run_dir / "meta.json"
    meta = json.loads(meta_path.read_text())
    meta["files"] = sorted(p.name for p in run_dir.iterdir() if p.name != "meta.json")
    meta["duration_s"] = round(time.time() - t0, 1)
    meta["started_at"] = started_at
    meta_path.write_text(json.dumps(meta, indent=2))

    console.print(f"Captured [green]{result['requests']}[/green] requests, [green]{result['websockets']}[/green] websockets ([red] {result['failed']}[/red] failed requests) in {time.time() - t0:.1f}s -> [cyan]{run_dir}[/cyan]")
