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
python -m netcap capture bbc.com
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
| `--headed` | Shows the browser window so you can watch what it does |
| `--chrome` | Uses the Google Chrome installed on your machine instead of Playwright's Chromium |
| `--login FILE` | Opens a browser so you can log in by hand, then saves the session to FILE. Captures nothing. |
| `--session FILE` | Starts the capture already logged in, using a file saved with `--login` |

A full capture of a live site looks like this:

```bash
python -m netcap capture https://www.binance.com/en/trade/BTC_USDT --seconds=10 --scroll --bodies --har --screenshot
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

## Crawling a whole site

`crawl` visits every page it can find on a site and captures each one:

```bash
python -m netcap crawl bbc.com --max-pages 500
```

It starts at the URL you give, adds everything in `/sitemap.xml`, then keeps following links that stay on the same site. Each page is captured exactly like `netcap capture` does it, into `pages/0001/`, `pages/0002/`, and so on. One browser is used for the whole crawl, so a `--session` login stays active on every page.

| Flag | What it does |
|---|---|
| `--max-pages N` | Stop after N pages (default 100). Big sites have hundreds of thousands of pages, so always set this. |
| `--delay S` | Seconds to wait between pages (default 1). Going faster gets you blocked. |
| `--no-sitemap` | Only follow links, don't read the sitemap |
| `--no-robots` | Ignore `robots.txt`. Only do this on your own site. |
| `--resume DIR` | Continue a crawl that was stopped. Give it the crawl folder. |
| `--bodies` | Saves the content of HTML, JavaScript and API (xhr/fetch) responses for every page, like `capture --bodies`. Off by default because it makes a crawl several times bigger, but turn it on when you're looking for vulnerabilities: JavaScript and API responses are where most findings are. |
| `--session`, `--headed`, `--chrome`, `--scroll`, `--screenshot`, `--seconds`, `--out` | Same as for `capture`, applied to every page |

Press Ctrl+C at any time. netcap saves what it has, and `--resume` carries on from where it stopped without visiting any page twice:

```bash
python -m netcap crawl --resume out/bbc.com-20261213-150000 --max-pages 1000
```

The crawler only *visits* links. It never clicks buttons or submits forms, and it skips links containing `logout`, `signout` or `delete` so a logged-in crawl can't log you out or delete anything. Pages nothing links to, and content that only appears after clicking, won't be found.

The crawl folder looks like this:

```
meta.json         what was crawled, how, when, and totals
routes.json       every route found (visited or not) and where it came from
api_routes.json   API calls (fetch/xhr) the pages made, grouped like /api/article/{id}
progress.json     the crawl's state, used by --resume
pages/0001/       one normal capture per page, plus page.json saying which URL it is
```

## Capturing while logged in

Most interesting traffic only happens after you log in, so netcap can save a login and reuse it.

```bash
python -m netcap capture github.com --login=sessions/github.json --chrome
```

A Chrome window opens. Log in like you normally would, then go back to the terminal and press Enter. Your cookies and localStorage get saved to `sessions/github.json`. After that every capture can start logged in:

```bash
python -m netcap capture github.com --session=sessions/github.json --chrome
```

Log in once and keep reusing the file. Login pages are watched closely for bots, so logging in again and again is the fastest way to get your account flagged. Use the same `--chrome` setting for logging in and capturing so the site sees the same browser both times. If a strict site still kicks you out add `--headed` too.

### Why --chrome and --headed

Sites can tell when a browser is being controlled by a script, and they watch login pages the closest. Playwright's own Chromium sets `navigator.webdriver` to true and has a slightly different fingerprint from the Chrome people actually use, so a login from it can get blocked with something like "We detected unusual activity from your device or network". `--chrome` uses the real Google Chrome installed on your machine instead, which looks like a normal visitor and gets flagged a lot less.

`--headed` matters for the capture step. `--login` always opens a visible window because you need to see it to log in. But a normal capture runs headless, and headless Chrome tells every site it's `HeadlessChrome`. Some sites tie your login to the browser that made it, so when the same session suddenly comes back from a headless browser they treat it like a stolen session and log you out. Running the capture with `--headed` makes it look like the exact same browser you logged in with.

So if a site is strict, use both for both steps:

```bash
python -m netcap capture github.com --login=sessions/github.json --chrome
python -m netcap capture github.com --session=sessions/github.json --chrome --headed
```

Sessions expire. If a capture shows the login page instead of your account, run `--login` again. netcap won't warn you about this so check the screenshot.

A session file is basically your password. Keep it in `sessions/` (already in `.gitignore`) and never share it. Only use this with your own accounts or ones you're allowed to test.

## Things to know

Some sites with strong bot protection (Cloudflare for example) will notice the headless browser and show you a block page instead of the real site. netcap still records that page correctly but it's not what a normal visitor would see. Check the status of the first request in `records.json` if a capture looks too small.

Run folders contain real cookies and tokens from the sites you visited, so treat them like passwords. Don't commit them or share them. The `.gitignore` already skips `out/`.

Only capture sites you're allowed to test.

## Built with

[Playwright](https://playwright.dev/python/) for the browser, [Typer](https://typer.tiangolo.com/) for the command line and [Rich](https://rich.readthedocs.io/) for the terminal output.


## License

MIT. See [LICENSE](LICENSE).
