from playwright.sync_api import sync_playwright, Error as PlaywrightError
import typer
from .console import console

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