# Plan: crawl a whole site and capture every page

## The goal

```bash
python -m netcap crawl bbc.com --max-pages 500
```

When that command finishes, `out/` should contain:

```
out/bbc.com-20261213-150000/
├── meta.json          what was crawled, how, when, totals
├── routes.json        every route found, and where it came from
├── api_routes.json    API calls the pages made behind the scenes
├── progress.json      what's done, so an interrupted crawl can resume
└── pages/
    ├── 0001/          one folder per page, with the same files
    │   ├── page.json  as a normal capture (records.json, page.html,
    │   ├── page.html  cookies.json, ...) plus page.json
    │   └── ...
    ├── 0002/
    └── ...
```

Every page folder has exactly the same files a normal `netcap capture` run
writes. That means anything that can read one capture can read every page.

## What we already have

| Piece | Where | Status |
|---|---|---|
| Find links on a page | `routes.py` → `find_links` | ✅ works |
| Visit pages in a loop | `routes.py` → `crawl` | ✅ works |
| Read sitemap | `routes.py` → `read_sitemap` | ✅ works |
| Record network, cookies, HTML, ... for ONE page | `capture.py`, `recorder.py`, `page_actions.py` | ✅ works |

The plan is mostly about **joining these together**. There are 8 steps, and
each ends with something you can run and check before moving on.

---

## Step 1: Clean up URLs (so each route appears once)

**Problem:** `https://www.bbc.com` and `https://www.bbc.com/` are counted
twice, and tracking codes (`?at_medium=...`) create fake "new" routes.
On a full crawl this could double or triple the number of pages visited.

**Do:** write `clean_url(url)` in `routes.py` and use it everywhere a URL
is added to a set or list. It should:
- lowercase the hostname
- remove the `#...` part (already done, move it here)
- treat an empty path as `/`
- remove tracking parameters: anything starting with `utm_` or `at_`, plus `fbclid`, `gclid`
- keep other `?` parameters (`?page=2` can be a real, different page)
- skip links that aren't web pages: `.jpg .png .pdf .zip .mp4 .css .js`, and `mailto:` and `tel:` links

**Check:** run `test_routes.py` on bbc.com again. The duplicates you saw are gone.

**New Python ideas:** `urlparse(...)._replace(...)`, `parse_qsl`, `urlencode`, list comprehensions.

---

## Step 2: Be polite (and avoid getting blocked)

A full crawl sends hundreds of requests. Sites block crawlers that go too fast.

**Do:**
- **Delay:** wait between pages (`page.wait_for_timeout(1000)`, which is one second). Make it a `delay` setting.
- **robots.txt:** sites publish rules for crawlers at `/robots.txt`.
  Python has a reader built in (`urllib.robotparser`). Skip URLs it says not
  to visit, and print how many were skipped.
- **Stay on site:** already done in `find_links`.
- **Never click or submit anything.** We only *visit* links. Visiting a
  "logout" or "delete" link while logged in can still do damage, so skip
  URLs containing `logout`, `signout`, or `delete`.

**Check:** crawl a site with a robots.txt and see the "skipped" count.

---

## Step 3: Turn `capture.py`'s one-page code into a reusable function

**Problem:** the code that records a page (start the recorder, `goto`,
scroll, snapshot, write files, write meta) is all inside the `capture`
command. The crawler needs to do the same thing for every page.

**Do:** move it into a new function, e.g. in `netcap/visit.py`:

```python
def capture_page(context, url, page_dir, options):
    # create recorder, open page, goto, scroll, snapshot,
    # write files, return a small summary dict
    # (final_url, nav_error, number of requests, links found)
```

Then make `capture` call `capture_page` once. **Nothing should change** for
someone using `netcap capture`. This kind of change is called a *refactor*.

**Important detail:** use **one browser and one context for the whole crawl**
(so cookies and logins carry between pages), but a **new page (tab) and
a new Recorder for each URL**, so each page's traffic is saved separately.

**Check:** run `python -m netcap capture example.com` before and after. The
output folder should contain the same files.

---

## Step 4: The `crawl` command

**Do:** add a second command next to `capture`:

```python
@app.command()
def crawl(url: str, max_pages: int = 100, delay: float = 1.0,
          sitemap: bool = True, out: str = "out", session: str | None = None,
          headed: bool = False, scroll: bool = False, screenshot: bool = False):
```

What it does, in order:
1. Create `out/<domain>-<timestamp>/` and `pages/` inside it.
2. Start the browser and context, loading `session` if one was given (logged-in crawls).
3. Fill `to_visit` with the start URL, plus the sitemap URLs if `sitemap` is on.
4. Loop, using the same idea as `routes.crawl`:
   - take the next URL and clean it (Step 1)
   - skip it if already seen or blocked (Step 2)
   - `capture_page(...)` into `pages/0001/`, `pages/0002/`, ...
   - add the new links it found to `to_visit`
   - wait `delay` seconds
5. Write `routes.json` and `meta.json`.

Note: `typer` changes command names, so `max_pages` becomes `--max-pages`.
Once there are two commands, you run them as `python -m netcap capture ...`
and `python -m netcap crawl ...`.

**Check:** `python -m netcap crawl example.com --max-pages 5` creates 5 page folders.

---

## Step 5: Save what we know about each page and route

**Do:**
- `pages/0001/page.json`: `url`, `final_url`, `status`, `title`,
  `nav_error`, `depth` (how many clicks from the start page), `found_on`
  (which page linked here), and `links` (links found on it).
- `routes.json` at the top: one entry per route found, **including ones
  not visited** because of the limit:

```json
[
  {"url": "https://www.bbc.com/news", "source": "link", "visited": true,  "page_dir": "pages/0002"},
  {"url": "https://www.bbc.com/arts", "source": "sitemap", "visited": false, "page_dir": null}
]
```

**Why folders are numbered and not named after the URL:** URLs contain
characters that aren't allowed in file names (`?`, `/`, `:`) and can be very long.
`page.json` says which URL each folder belongs to.

**Check:** open `routes.json` and pick a visited route. Its `page_dir` folder exists and holds that page.

---

## Step 6: Hidden API routes

Many sites load data from addresses that never appear as links,
such as `/api/articles?id=123`. Each page's `records.json` already captures
these requests, so we only need to collect them.

**Do:** after each page, look through the Recorder's records and collect
requests that are on the same site and are API calls (resource type `fetch`
or `xhr`). Write `api_routes.json` with `method`, `url`, `status`, and
which pages called it. Group the same address with different numbers
together, e.g. `/api/article/123` and `/api/article/456` → `/api/article/{id}`.

**Check:** crawl a modern site and see entries in `api_routes.json`.

---

## Step 7: Survive being stopped (resume)

A crawl of 1,000 pages can take an hour. If it crashes or you press
Ctrl+C at page 600, you shouldn't lose everything.

**Do:**
- after every page, write `progress.json` with `to_visit`, `seen`, and the next folder number
- add a `--resume out/bbc.com-...` option that loads it and continues
- catch `KeyboardInterrupt` (Ctrl+C) so `routes.json` and `meta.json` are still written

**Check:** start a crawl, press Ctrl+C, resume it. Folder numbers continue and no page is visited twice.

---

## Step 8: Progress display and documentation

**Do:**
- show a progress line with `rich` (you already use it): `[143/500] https://www.bbc.com/news (12 new links)`
- print a summary at the end: pages visited, routes found, API routes, failures, time taken
- update `FORMAT.md` with the crawl folder layout, `page.json`, `routes.json`, and `api_routes.json`
- update `README.md` with an example `crawl` command

---

## Order and size

| Step | Size | Depends on |
|---|---|---|
| 1. Clean URLs | small | — |
| 2. Politeness | small | 1 |
| 3. Refactor `capture_page` | **medium, most important** | — |
| 4. `crawl` command | medium | 1, 2, 3 |
| 5. page.json / routes.json | small | 4 |
| 6. API routes | medium | 4 |
| 7. Resume | medium | 4, 5 |
| 8. Progress + docs | small | everything |

After Step 5 you have the core of what you asked for: run one command,
visit the whole site, and get every page's data in `out/`. Steps 6–8 make it
more complete and practical on big sites.

## Limits to know

- **"Every page" has limits.** Pages that nothing links to, pages behind
  logins (unless you use `--session`), and content that appears only after
  clicking buttons won't be found. Sitemap + links + API traffic gets close.
- **Big sites are big.** BBC has hundreds of thousands of pages. Always use `--max-pages`.
- **Disk space:** each page with `--screenshot` or `--bodies` can be several MB.
- **Permission:** only crawl sites you own or are allowed to test,
  and respect robots.txt.
