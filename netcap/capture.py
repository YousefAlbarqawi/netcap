import json
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

import typer
from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeout, Error as PlaywrightError

from .config import NETCAP_VERSION, FORMAT_VERSION
from .console import console
from .login import save_login
from .page_actions import scroll_page, wiggle_mouse, snapshot
from .recorder import Recorder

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
    bodies_dir = run_dir / "bodies"
    if bodies:
        bodies_dir.mkdir()


    recorder = Recorder(run_dir, save_bodies=bodies)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=not headed, channel="chrome" if chrome else None)
        context_options = {}
        if har:
            context_options["record_har_path"] = run_dir / "capture.har"
            context_options["record_har_content"] = "embed"
        if session:
            context_options["storage_state"] = session
        context = browser.new_context(**context_options) 
        page = context.new_page()
        recorder.attach(context, page)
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
        snapshot(page, context, run_dir, screenshot)
        final_url = page.url
        context.close()
        browser.close()
        recorder.write_files()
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
                "requests": len(recorder.records),
                "failed": recorder.failed_count(),
                "websockets": len(recorder.websockets),
                "console": len(recorder.console_log)
            },
            "files": sorted(p.name for p in run_dir.iterdir())
        }
        with open(run_dir / "meta.json", "w") as f:
            json.dump(meta, f, indent=2)
        failed = recorder.failed_count()
        console.print(f"Captured [green]{len(recorder.records)}[/green] requests, [green]{len(recorder.websockets)}[/green] websockets ([red] {failed}[/red] failed requests) in {time.time() - t0:.1f}s -> [cyan]{run_dir}[/cyan]")