import json

from .config import MAX_SCROLLS, STORAGE_JS
from .console import console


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


def snapshot(page, context, run_dir, screenshot):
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
