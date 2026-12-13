# netcap output format

**format_version: 1**

This document describes everything netcap writes, so other tools can read a capture without looking at netcap's code.

## Conventions

- Each run creates one folder: `<out>/<domain>-<YYYYMMDD-HHMMSS>/`. `<domain>` is the hostname of the requested URL without a leading `www.`. `<out>` defaults to `out`.
- All files are UTF-8. JSON files are pretty-printed.
- **Times** are Unix timestamps in seconds (float), taken from the machine running netcap, unless a field says otherwise.
- **`null`** means "not known" or "didn't happen". Readers must handle `null` for every field marked *or null*.
- Every JSON file listed as **always** is written on every run, even when the visit failed. An empty capture is `[]` instead of having no file at all.
- this tool only records the network traffic of a site it never does any analysis, it's the readers job to use the output.

## Versioning

- `format_version` (in `meta.json`) changes only when an existing field is renamed, removed, or changes meaning. Readers should refuse or warn on a version they don't know.
- New fields can be added without changing `format_version`. Readers must ignore fields they don't recognise.
- `netcap_version` is the tool version and can change without any format change.

## Files

| File | Written | Contents |
|---|---|---|
| `meta.json` | always | What was captured, how, when, and whether navigation failed |
| `records.json` | always | One entry per HTTP request |
| `websockets.json` | always | One entry per WebSocket, with its frames |
| `console.json` | always | Console messages and uncaught JavaScript errors |
| `cookies.json` | always | All cookies in the browser at the end of the run |
| `storage.json` | always | `localStorage` and `sessionStorage`, per frame |
| `frames.json` | always | Every frame: the main page and all iframes |
| `page.html` | normally | Final rendered HTML (the DOM after JavaScript ran). Missing if it couldn't be read. |
| `page.png` | `--screenshot` | Full-page screenshot. Missing if the screenshot failed. |
| `capture.har` | `--har` | HAR 1.2 file with response bodies embedded |
| `bodies/<sha256>` | `--bodies` | Raw response bodies, one file per unique body |

Check `meta.json` → `files` for what a given run actually contains.

---

## meta.json

One object.

| Field | Type | Meaning |
|---|---|---|
| `format_version` | int | Version of this format |
| `netcap_version` | string | Version of netcap that wrote the run |
| `url` | string | URL requested. `https://` is added if no scheme was given. |
| `final_url` | string | URL of the page at the end of the run, after redirects. Can be `about:blank` or an error page URL if navigation failed. |
| `started_at` | string | Local start time, ISO 8601 without timezone, e.g. `2026-12-12T00:52:08` |
| `duration_s` | float | Total run time in seconds |
| `nav_error` | string or null | First line of the navigation error, e.g. `Page.goto: net::ERR_CERT_DATE_INVALID at ...`. `null` if the page loaded or only timed out. |
| `options` | object | The flags used for this run (below) |
| `counts` | object | Quick totals (below) |
| `files` | list of strings | Names of the files and folders in the run folder, sorted. Does not include `meta.json`. |

`options`:

| Field | Type | Meaning |
|---|---|---|
| `out` | string | Base output folder given with `--out` (default `out`). The run folder is inside it. |
| `seconds` | int | Extra recording time after load (and after scrolling) |
| `har` | bool | `capture.har` was requested |
| `bodies` | bool | Response bodies were saved |
| `scroll` | bool | The page was scrolled. Scrolling is skipped when `nav_error` is set. |
| `screenshot` | bool | A screenshot was requested |
| `headed` | bool | The browser ran with a visible window instead of headless |
| `chrome` | bool | The installed Google Chrome was used instead of Playwright's bundled Chromium |
| `session` | bool | The capture started from a saved login session, so the site may show a logged in view |

`counts`:

| Field | Type | Meaning |
|---|---|---|
| `requests` | int | Entries in `records.json` |
| `failed` | int | Records with a non-null `failure` |
| `websockets` | int | Entries in `websockets.json` |
| `console` | int | Entries in `console.json` |

A navigation timeout is **not** recorded in `nav_error`: netcap keeps recording and the capture is usable. Look for records that never finished instead.

---

## records.json

A list. One object per HTTP request made by any page in the browser context, including iframes, popups and service workers. Order is the order requests started.

Each redirect hop is its own record. See the redirect fields.

### Request

| Field | Type | Meaning |
|---|---|---|
| `method` | string | HTTP method: `GET`, `POST`, ... |
| `url` | string | Full request URL |
| `host` | string or null | Hostname of `url` |
| `start` | float | When the request started |
| `resource_type` | string | Playwright resource type: `document`, `script`, `stylesheet`, `image`, `font`, `xhr`, `fetch`, `media`, `websocket`, `manifest`, `other`, ... |
| `request_headers` | object | Request headers, names in lower case |
| `post_data` | string or null | Request body, if any |

### Response

| Field | Type | Meaning |
|---|---|---|
| `status` | int or null | HTTP status code. `null` if no response arrived. |
| `response_headers` | object or null | Response headers, names in lower case |
| `server_ip` | string or null | IP address of the server that answered |
| `server_port` | int or null | Port of the server that answered |
| `tls` | object or null | Certificate details for HTTPS responses (below). `null` for plain HTTP, cache or service-worker responses. |

`tls`:

| Field | Type | Meaning |
|---|---|---|
| `protocol` | string or null | e.g. `TLS 1.3` |
| `issuer` | string or null | Certificate issuer common name |
| `subject` | string or null | Certificate subject, e.g. `*.wikipedia.org` |
| `valid_from` | number or null | Unix timestamp, seconds |
| `valid_to` | number or null | Unix timestamp, seconds |

### Outcome

A request ends in exactly one of three states:

| State | How to tell |
|---|---|
| Finished | `finished` is `true` |
| Failed | `failure` is not `null` |
| Still pending when the run ended | `finished` is `false` and `failure` is `null` |

| Field | Type | Meaning |
|---|---|---|
| `finished` | bool | The whole response was received |
| `failure` | string or null | Browser error text, e.g. `net::ERR_NAME_NOT_RESOLVED`, `net::ERR_ABORTED` |

A request can have a `status` and still fail, for example a download (`200` then `net::ERR_ABORTED`).

### Timing and size

Only filled for finished requests.

| Field | Type | Meaning |
|---|---|---|
| `duration_ms` | int or null | Milliseconds from start to the last byte of the response |
| `timing` | object or null | Browser timing (below) |
| `sizes` | object or null | Byte counts (below). `null` if the browser no longer had them. |
| `bytes` | int | `responseHeadersSize + responseBodySize`. `0` when `sizes` is `null`. |

`timing` (from Playwright `request.timing`). All values except `startTime` are milliseconds **relative to `startTime`**. `-1` means the phase didn't happen, for example DNS and connect are `-1` when a connection was reused.

| Field | Meaning |
|---|---|
| `startTime` | Request start, Unix time in **milliseconds** |
| `domainLookupStart`, `domainLookupEnd` | DNS lookup |
| `connectStart`, `connectEnd` | TCP connection (includes TLS) |
| `secureConnectionStart` | TLS handshake start |
| `requestStart` | Request sent |
| `responseStart` | First byte of the response |
| `responseEnd` | Last byte of the response |

`sizes` (from Playwright `request.sizes()`), all in bytes:

| Field | Meaning |
|---|---|
| `requestHeadersSize` | Request headers sent |
| `requestBodySize` | Request body sent |
| `responseHeadersSize` | Response headers received. Can be `0` over HTTP/2 and HTTP/3. |
| `responseBodySize` | Response body received, encoded size as transferred (compressed) |

### Redirects

| Field | Type | Meaning |
|---|---|---|
| `redirected_from` | string or null | URL of the previous hop, if this request is the result of a redirect |
| `redirect_chain` | list of strings or null | Every URL from the first hop to this one, in order. `null` if this request isn't a redirect target. |
| `redirected` | bool | `true` if this request was itself redirected somewhere else |

To list complete chains, take records where `redirect_chain` is not `null` and `redirected` is `false`.

### Bodies

Only filled with `--bodies`, and only for `resource_type` `document`, `xhr`, `fetch` and `script`.

| Field | Type | Meaning |
|---|---|---|
| `body_path` | string or null | Path relative to the run folder, e.g. `bodies/3a7bd3e2...` |
| `body_sha256` | string or null | SHA-256 of the body, hex. Same as the file name. |
| `body_size` | int or null | Decoded body size in bytes |
| `body_err` | string or null | Why the body couldn't be read, e.g. redirects have no body |

Identical bodies share one file. Several records can have the same `body_path`.

---

## bodies/

Present with `--bodies`. Each file is named by the SHA-256 of its content and has no extension. Contents are raw, decoded bytes exactly as the page received them. Use the record's `content-type` response header to know the type.

---

## websockets.json

A list. One object per WebSocket opened by the main page. Sockets opened by popups are not recorded.

| Field | Type | Meaning |
|---|---|---|
| `url` | string | Socket URL, `wss://` or `ws://` |
| `opened` | float | When the socket was seen |
| `closed` | float or null | When it closed. `null` if still open at the end of the run. |
| `error` | string or null | Socket error, if any |
| `frames` | list | Messages, in order (below) |

`frames`:

| Field | Type | Meaning |
|---|---|---|
| `time` | float | When the frame was sent or received |
| `direction` | string | `sent` (page to server) or `received` (server to page) |
| `type` | string | `text` or `binary` |
| `data` | string | The message. For `binary`, base64-encoded bytes. |

---

## console.json

A list, in the order events happened. Each entry is either a console message or an uncaught error, told apart by `kind`. Only the main page is recorded.

Fields in every entry:

| Field | Type | Meaning |
|---|---|---|
| `kind` | string | `console` or `pageerror` |
| `time` | float | When it happened |
| `type` | string | For `console`: `log`, `info`, `warning`, `error`, `debug`, ... For `pageerror`: the error name, e.g. `TypeError`. |
| `text` | string | The message |

Only when `kind` is `console`:

| Field | Type | Meaning |
|---|---|---|
| `url` | string or null | Script that wrote the message |
| `line` | int or null | Line number |
| `column` | int or null | Column number |

Only when `kind` is `pageerror`:

| Field | Type | Meaning |
|---|---|---|
| `stack` | string or null | Stack trace, multi-line |

---

## cookies.json

Normally a list of every cookie in the browser context at the end of the run, from all sites. Each object comes from Playwright `context.cookies()`:

| Field | Type | Meaning |
|---|---|---|
| `name` | string | Cookie name |
| `value` | string | Cookie value |
| `domain` | string | Domain it belongs to. A leading `.` means it also applies to subdomains. |
| `path` | string | Path it applies to |
| `expires` | float | Unix timestamp, seconds. `-1` for a session cookie. |
| `httpOnly` | bool | Hidden from JavaScript |
| `secure` | bool | Only sent over HTTPS |
| `sameSite` | string | `Strict`, `Lax` or `None` |

If reading cookies failed, the file holds a single object instead: `{"error": "<message>"}`. Readers should check whether the top level is a list.

---

## storage.json

A list. One entry per frame, in the same order as `frames.json`.

| Field | Type | Meaning |
|---|---|---|
| `origin` | string | Origin the storage belongs to, e.g. `https://en.wikipedia.org` |
| `local` | object | `localStorage` as `{key: value}`. Values are strings. |
| `session` | object | `sessionStorage` as `{key: value}`. Values are strings. |
| `error` | string | Only present if the frame couldn't be read. Then `local` and `session` are missing, and `origin` holds the frame URL. |

Several frames can share an origin and so show the same storage.

---

## frames.json

A list. The main frame comes first.

| Field | Type | Meaning |
|---|---|---|
| `url` | string | Frame URL. Can be `about:blank`. |
| `name` | string | The iframe's `name` attribute, often empty |
| `parent_url` | string or null | URL of the containing frame. `null` for the main frame. |

---

## page.html

The page's final DOM as HTML, after scripts ran. This differs from the original document in `bodies/`, which is what the server sent.

## page.png

Full-page PNG screenshot taken at the end of the run.

## capture.har

Standard HAR 1.2 file recorded by Playwright, with response bodies embedded (binary bodies as base64). It opens in Chrome DevTools (Network → Import HAR) and most HTTP tools.

---

# Crawl folders

`netcap crawl` writes one folder per crawl, named like a capture: `<out>/<domain>-<YYYYMMDD-HHMMSS>/`.

| File | Written | Contents |
|---|---|---|
| `meta.json` | always | The crawl's settings and totals (below). Has `"kind": "crawl"`. |
| `routes.json` | always | Every route found, visited or not |
| `api_routes.json` | always | Same-site `fetch`/`xhr` requests made by the pages, grouped |
| `progress.json` | always | Internal crawl state for `--resume`. Readers should ignore it. |
| `pages/NNNN/` | one per visited page | A full capture folder (every file above, with its own `meta.json`) plus `page.json` |

Folders are numbered (`0001`, `0002`, ...) in visiting order instead of being named after their URL, because URLs can be long and contain characters that aren't allowed in file names. `page.json` says which URL a folder holds.

Two URLs are treated as the same route when they only differ by `http`/`https`, a leading `www.`, a `#fragment`, or tracking parameters (`utm_*`, `at_*`, `fbclid`, `gclid`).

## Crawl meta.json

| Field | Type | Meaning |
|---|---|---|
| `format_version`, `netcap_version` | | As for a capture |
| `kind` | string | Always `"crawl"`. Missing in a capture's `meta.json`. |
| `url` | string | Start URL |
| `started_at` | string | Local start time of the first run, ISO 8601 |
| `duration_s` | float | Crawl time in seconds, summed over resumed runs |
| `finished` | bool | `false` if the crawl was stopped early and can be resumed |
| `options` | object | The capture options (as for a capture) plus `max_pages`, `delay`, `sitemap`, `robots` |
| `counts` | object | `pages`, `routes`, `api_routes`, `failed_pages` (pages with a `nav_error`), `skipped_robots`, `skipped_dangerous` |

## page.json

One object in each `pages/NNNN/` folder.

| Field | Type | Meaning |
|---|---|---|
| `url` | string | URL that was visited |
| `final_url` | string | URL after redirects |
| `status` | int or null | HTTP status of the main document |
| `title` | string or null | Page title. `null` if navigation failed. |
| `nav_error` | string or null | As in a capture's `meta.json` |
| `depth` | int | Clicks from the start page. Sitemap routes have depth 1. |
| `found_on` | string or null | URL of the page that linked here. `null` for the start page and sitemap routes. |
| `links` | list of strings | Same-site page links found on this page |

## routes.json

A list, one entry per route.

| Field | Type | Meaning |
|---|---|---|
| `url` | string | The route's URL, as first found |
| `source` | string | `"start"`, `"sitemap"` or `"link"` |
| `depth` | int | As in `page.json` |
| `found_on` | string or null | As in `page.json` |
| `visited` | bool | `false` if it was never captured (page limit, robots.txt, or an unsafe link) |
| `page_dir` | string or null | Folder holding the capture, e.g. `pages/0002`. `null` if not visited. |

## api_routes.json

A list, one entry per method and address. Number, UUID and long hex path segments are replaced by `{id}`, so `/api/article/123` and `/api/article/456` share one entry. The query string is left out of `url`.

| Field | Type | Meaning |
|---|---|---|
| `method` | string | HTTP method |
| `url` | string | Address with ids replaced, e.g. `https://site.com/api/article/{id}` |
| `examples` | list of strings | Up to 5 real URLs that matched, with their query strings |
| `statuses` | list of int or null | Every status seen. `null` means no response arrived. |
| `called_by` | list of strings | Page folders whose page made this call, e.g. `pages/0002` |
