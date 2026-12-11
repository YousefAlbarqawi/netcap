# netcap

netcap opens a web page in a real browser (chromium) and records everything it does. Every request and response, WebSocket messages, console logs, cookies, storage, iframes and the final HTML all get saved to one folder you can look through later.

It only records. It doesn't tell you what's good or bad about a site, because i wanted that to live in separate tools that read netcap's output. So if you want to build your own analyzer on top of it, the format is documented in [FORMAT.md](FORMAT.md).

## Install

This tool was built and tested on Python 3.14.6 i haven't tested it on older versions.

```bash
git clone https://github.com/YousefAlbarqawi/netcap.git
cd netcap
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
playwright install chromium
```

The last line downloads the browser Playwright uses (chromium). You only run it once on a machine.

## Usage

```bash
python -m netcap bbc.com
```

If you leave out `https://` netcap adds it for you. When it's done it prints one line telling you how many requests it caught and where it saved them:

```
Captured 142 requests, 0 websockets (3 failed requests) in 8.2s -> out/bbc.com-20261212-143000
```

### Options

| Flag | What it does |
|---|---|
| `--seconds N` | Keep recording for N more seconds after the page loads. Live sites like crypto tickers and chats keep sending data so you need this to catch it. |
| `--scroll` | Moves the mouse and scrolls to the bottom of the page so lazy loaded images, ads and trackers actually load. It stops after 30 scrolls on pages that never end. |
| `--bodies` | Saves the content of HTML, JavaScript and API (xhr/fetch) responses into a `bodies/` folder |
| `--har` | Also writes a standard `capture.har` file that opens in Chrome DevTools |
| `--screenshot` | Takes a full page screenshot |
| `--out DIR` | Where run folders go. Default is `out` |

A full capture of a live site looks like this:

```bash
python -m netcap https://www.binance.com/en/trade/BTC_USDT --seconds=10 --scroll --bodies --har --screenshot
```

## What you get

Each run gets its own folder named after the domain and the time, for example `out/bbc.com-20261212-143000/`:

```
meta.json         what was captured, when, with which flags, and if the visit failed
records.json      every HTTP request with headers, status, timing, size, server IP and TLS info
websockets.json   every WebSocket and all its messages
console.json      console messages and JavaScript errors
cookies.json      all cookies at the end of the visit, from every site
storage.json      localStorage and sessionStorage for each frame
frames.json       the main page and every iframe inside it
page.html         the page after JavaScript changed it
page.png          screenshot (with --screenshot)
capture.har       HAR file (with --har)
bodies/           response bodies named by their sha256 hash (with --bodies)
```

Every field is explained in [FORMAT.md](FORMAT.md).

If a site fails to load because of a bad certificate or a domain that doesn't exist, netcap still writes the folder and records why it failed. You'll see the reason in `meta.json` under `nav_error` and in the `failure` field of the request.

## Things to know

Some sites with strong bot protection (Cloudflare for example) will notice the headless browser and show you a block page instead of the real site. netcap still records that page correctly but it's not what a normal visitor would see. Check the status of the first request in `records.json` if a capture looks too small.

Run folders contain real cookies and tokens from the sites you visited, so treat them like passwords. Don't commit them or share them. The `.gitignore` already skips `out/`.

Only capture sites you're allowed to test.

## Built with

[Playwright](https://playwright.dev/python/) for the browser, [Typer](https://typer.tiangolo.com/) for the command line and [Rich](https://rich.readthedocs.io/) for the terminal output.


## License

MIT. See [LICENSE](LICENSE).
