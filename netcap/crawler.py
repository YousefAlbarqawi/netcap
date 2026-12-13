import json
import re
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

import typer
from playwright.sync_api import sync_playwright

from .capture import app
from .config import NETCAP_VERSION, FORMAT_VERSION
from .console import console
from .routes import route_key, clean_url, same_site, is_dangerous, load_robots, read_sitemap
from .visit import capture_page

# A path segment that is an id: 123, a uuid, or a long hex hash
ID_SEGMENT = re.compile(r"^(\d+|[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}|[0-9a-f]{16,})$", re.I)


def api_template(url):
    """/api/article/123?x=1 -> https://site/api/article/{id}"""
    parsed = urlparse(url)
    parts = ["{id}" if ID_SEGMENT.match(seg) else seg for seg in parsed.path.split("/")]
    return f"{parsed.scheme}://{parsed.netloc}{'/'.join(parts)}"


def collect_api_routes(api_routes, records, start_url, page_dir):
    for rec in records:
        if rec["resource_type"] not in ("fetch", "xhr"):
            continue
        if not same_site(rec["url"], start_url):
            continue
        template = api_template(rec["url"])
        key = f"{rec['method']} {template}"
        entry = api_routes.setdefault(key, {
            "method": rec["method"],
            "url": template,
            "examples": [],
            "statuses": [],
            "called_by": [],
        })
        if rec["url"] not in entry["examples"] and len(entry["examples"]) < 5:
            entry["examples"].append(rec["url"])
        if rec["status"] not in entry["statuses"]:
            entry["statuses"].append(rec["status"])
        if page_dir not in entry["called_by"]:
            entry["called_by"].append(page_dir)


def write_json(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2))
    tmp.replace(path)  # never leaves a half-written file if we're stopped mid-write


@app.command()
def crawl(url: str = typer.Argument(None), max_pages: int = 100, delay: float = 1.0,
          sitemap: bool = True, robots: bool = True, out: str = "out",
          session: str | None = None, headed: bool = False, chrome: bool = False,
          scroll: bool = False, screenshot: bool = False, bodies: bool = False,
          seconds: int = 0, resume: str | None = None):
    t0 = time.time()

    if resume:
        run_dir = Path(resume)
        progress_path = run_dir / "progress.json"
        if not progress_path.exists():
            console.print(f"[red]No progress.json in[/red] {run_dir}")
            raise typer.Exit(code=1)
        state = json.loads(progress_path.read_text())
        start_url = state["start_url"]
        console.print(f"Resuming [cyan]{start_url}[/cyan]: {len(state['seen'])} done, {len(state['to_visit'])} queued")
    else:
        if not url:
            console.print("[red]Give a URL, or --resume a crawl folder[/red]")
            raise typer.Exit(code=1)
        if not url.startswith(("https://", "http://")):
            url = f"https://{url}"
        start_url = clean_url(url)
        if start_url is None:
            console.print("[red]Url is not valid[/red] [yellow]hint: https://example.com[/yellow]")
            raise typer.Exit(code=1)
        domain = urlparse(start_url).hostname.removeprefix("www.")
        run_dir = Path(out) / f"{domain}-{datetime.now().strftime('%Y%m%d-%H%M%S')}"
        (run_dir / "pages").mkdir(parents=True, exist_ok=False)
        state = {
            "start_url": start_url,
            "started_at": datetime.now().isoformat(timespec="seconds"),
            "to_visit": [],
            "seen": [],
            "next_number": 1,
            "routes": {},      # route_key(url) -> route entry (see routes.json)
            "api_routes": {},  # "METHOD template" -> entry
            "skipped": {"robots": 0, "dangerous": 0},
            "failures": 0,
            "duration_s": 0,
        }

    if session and not Path(session).exists():
        console.print(f"[red]Session file not found:[/red] {session}")
        raise typer.Exit(code=1)

    options = {
        "out": out, "seconds": seconds, "har": False, "bodies": bodies,
        "scroll": scroll, "screenshot": screenshot, "headed": headed,
        "session": session is not None, "chrome": chrome,
    }
    routes = state["routes"]
    seen = set(state["seen"])
    to_visit = state["to_visit"]
    pages_dir = run_dir / "pages"

    def add_route(link, source, depth, found_on):
        key = route_key(link)
        if key in routes:
            return
        routes[key] = {"url": link, "source": source, "depth": depth, "found_on": found_on,
                        "visited": False, "page_dir": None}
        to_visit.append(key)

    def save_progress():
        state["seen"] = sorted(seen)
        write_json(run_dir / "progress.json", state)

    interrupted = False
    run_start = time.time()
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=not headed, channel="chrome" if chrome else None)
        context = browser.new_context(**({"storage_state": session} if session else {}))

        parser = load_robots(context.request, start_url) if robots else None
        if parser is None and robots:
            console.print("No robots.txt found, every URL is allowed")

        if not resume:
            add_route(start_url, "start", 0, None)
            if sitemap:
                tmp = context.new_page()
                for link in sorted(read_sitemap(tmp, start_url)):
                    if same_site(link, start_url):
                        add_route(link, "sitemap", 1, None)
                tmp.close()
                console.print(f"Sitemap gave [green]{len(routes) - 1}[/green] routes")
            save_progress()

        try:
            while to_visit and len(seen) < max_pages:
                key = to_visit.pop(0)
                if key in seen:
                    continue
                route = routes[key]
                link = route["url"]
                if is_dangerous(link):
                    state["skipped"]["dangerous"] += 1
                    seen.add(key)
                    continue
                if parser is not None and not parser.can_fetch("*", link):
                    state["skipped"]["robots"] += 1
                    seen.add(key)
                    continue

                number = state["next_number"]
                page_dir_name = f"pages/{number:04d}"
                page_dir = pages_dir / f"{number:04d}"
                page_dir.mkdir(exist_ok=True)

                result = capture_page(context, link, page_dir, options, quiet=True)

                new_links = 0
                for found in sorted(result["links"]):
                    if route_key(found) not in routes:
                        new_links += 1
                    add_route(found, "link", route["depth"] + 1, link)
                collect_api_routes(state["api_routes"], result["records"], start_url, page_dir_name)

                page_info = {
                    "url": link,
                    "final_url": result["final_url"],
                    "status": result["status"],
                    "title": result["title"],
                    "nav_error": result["nav_error"],
                    "depth": route["depth"],
                    "found_on": route["found_on"],
                    "links": sorted(result["links"]),
                }
                write_json(page_dir / "page.json", page_info)

                route["visited"] = True
                route["page_dir"] = page_dir_name
                seen.add(key)
                state["next_number"] = number + 1
                if result["nav_error"]:
                    state["failures"] += 1
                save_progress()

                note = f"[red]{result['nav_error']}[/red]" if result["nav_error"] else f"({new_links} new links)"
                console.print(f"[dim][{len(seen)}/{max_pages}][/dim] {link} {note}")

                if to_visit and delay > 0:
                    time.sleep(delay)
        except KeyboardInterrupt:
            interrupted = True
            console.print("\n[yellow]Stopped. Saving what we have; continue with[/yellow] "
                          f"[cyan]--resume {run_dir}[/cyan]")
        finally:
            try:
                context.close()
                browser.close()
            except Exception:
                pass

    state["duration_s"] = round(state["duration_s"] + time.time() - run_start, 1)
    save_progress()

    write_json(run_dir / "routes.json", list(routes.values()))
    write_json(run_dir / "api_routes.json", list(state["api_routes"].values()))
    visited = sum(1 for r in routes.values() if r["visited"])
    meta = {
        "format_version": FORMAT_VERSION,
        "netcap_version": NETCAP_VERSION,
        "kind": "crawl",
        "url": start_url,
        "started_at": state["started_at"],
        "duration_s": state["duration_s"],
        "finished": not interrupted and (not to_visit or len(seen) >= max_pages),
        "options": {**options, "max_pages": max_pages, "delay": delay,
                    "sitemap": sitemap, "robots": robots},
        "counts": {
            "pages": visited,
            "routes": len(routes),
            "api_routes": len(state["api_routes"]),
            "failed_pages": state["failures"],
            "skipped_robots": state["skipped"]["robots"],
            "skipped_dangerous": state["skipped"]["dangerous"],
        },
    }
    write_json(run_dir / "meta.json", meta)

    console.print(
        f"\nVisited [green]{visited}[/green] pages, found [green]{len(routes)}[/green] routes "
        f"and [green]{len(state['api_routes'])}[/green] API routes "
        f"([red]{state['failures']}[/red] failed, {state['skipped']['robots']} blocked by robots.txt, "
        f"{state['skipped']['dangerous']} unsafe) in {time.time() - t0:.1f}s -> [cyan]{run_dir}[/cyan]"
    )
