import json
import time
from datetime import datetime

from playwright.sync_api import TimeoutError as PlaywrightTimeout, Error as PlaywrightError

from .config import NETCAP_VERSION, FORMAT_VERSION
from .console import console
from .page_actions import scroll_page, wiggle_mouse, snapshot
from .recorder import Recorder
from .routes import find_links


def capture_page(context, url, page_dir, options, quiet=False):
    """Record one page into page_dir: the same files `netcap capture` writes.

    Opens a new tab in `context` with its own Recorder, so cookies and logins
    carry over between calls but each page's traffic is saved separately.
    Returns a summary dict.
    """
    t0 = time.time()
    started_at = datetime.now().isoformat(timespec="seconds")
    seconds = options.get("seconds", 0)

    if options.get("bodies"):
        (page_dir / "bodies").mkdir(exist_ok=True)
    recorder = Recorder(page_dir, save_bodies=options.get("bodies", False))

    page = context.new_page()
    recorder.attach(context, page)

    nav_error = None
    status = None
    try:
        response = page.goto(url, wait_until="load", timeout=30000)
        if response is not None:
            status = response.status
    except PlaywrightTimeout:
        if not quiet:
            console.print("[yellow]Page never finished loading, using what we captured[/yellow]")
    except PlaywrightError as e:
        nav_error = str(e).splitlines()[0]
        if not quiet:
            console.print(f"[red]Navigation failed:[/red] {nav_error}")

    if seconds > 0 and not quiet:
        console.print(f"Recording for {seconds}s more")
    if options.get("scroll") and nav_error is None:
        wiggle_mouse(page)
        try:
            steps = scroll_page(page)
            if not quiet:
                console.print(f"Scrolled {steps} steps")
        except PlaywrightError as e:
            if not quiet:
                console.print(f"[yellow]Scrolling stopped: {str(e).splitlines()[0]}[/yellow]")
    page.wait_for_timeout(seconds * 1000)
    snapshot(page, context, page_dir, options.get("screenshot", False))

    final_url = page.url
    title = None
    links = set()
    if nav_error is None:
        try:
            title = page.title()
            links = find_links(page)
        except PlaywrightError:
            pass

    recorder.detach()
    page.close()
    recorder.write_files()

    meta = {
        "format_version": FORMAT_VERSION,
        "netcap_version": NETCAP_VERSION,
        "url": url,
        "final_url": final_url,
        "started_at": started_at,
        "nav_error": nav_error,
        "duration_s": round(time.time() - t0, 1),
        "options": options,
        "counts": {
            "requests": len(recorder.records),
            "failed": recorder.failed_count(),
            "websockets": len(recorder.websockets),
            "console": len(recorder.console_log)
        },
        "files": sorted(p.name for p in page_dir.iterdir() if p.name != "meta.json")
    }
    with open(page_dir / "meta.json", "w") as f:
        json.dump(meta, f, indent=2)

    return {
        "final_url": final_url,
        "status": status,
        "title": title,
        "nav_error": nav_error,
        "links": links,
        "records": list(recorder.records.values()),
        "requests": len(recorder.records),
        "failed": recorder.failed_count(),
        "websockets": len(recorder.websockets),
    }
