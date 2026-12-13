from urllib.parse import urlparse, urljoin, parse_qsl, urlencode
from urllib.robotparser import RobotFileParser
from xml.etree import ElementTree

# Query parameters that only track where a visitor came from.
# They don't change the page, so we drop them.
TRACKING_PREFIXES = ("utm_", "at_")
TRACKING_PARAMS = {"fbclid", "gclid"}

# Links to files, not web pages
SKIP_EXTENSIONS = (".jpg", ".jpeg", ".png", ".gif", ".svg", ".webp", ".pdf",
                   ".zip", ".mp4", ".mp3", ".css", ".js")

# Visiting these while logged in can log you out or delete something
DANGEROUS_WORDS = ("logout", "log-out", "signout", "sign-out", "delete")


def clean_url(url):
    """Return one standard spelling of a page URL, or None if it isn't a web page."""
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return None  # mailto:, tel:, javascript:, ...
    if parsed.path.lower().endswith(SKIP_EXTENSIONS):
        return None

    query = [(k, v) for k, v in parse_qsl(parsed.query, keep_blank_values=True)
             if not k.lower().startswith(TRACKING_PREFIXES) and k.lower() not in TRACKING_PARAMS]

    netloc = parsed.netloc.lower()
    return parsed._replace(
        netloc=netloc,
        path=parsed.path or "/",
        query=urlencode(query),
        fragment="",
    ).geturl()


def route_key(url):
    """What makes two URLs the same page: ignores http/https and a leading www."""
    parsed = urlparse(url)
    host = parsed.netloc.removeprefix("www.")
    return host + parsed._replace(scheme="", netloc="").geturl()


def same_site(url, start_url):
    a = str(urlparse(url).hostname).removeprefix("www.")
    b = str(urlparse(start_url).hostname).removeprefix("www.")
    return a == b


def is_dangerous(url):
    lower = url.lower()
    return any(word in lower for word in DANGEROUS_WORDS)


def load_robots(request_context, start_url):
    """Read /robots.txt. Returns a parser, or None if the site has none."""
    robots_url = urljoin(start_url, "/robots.txt")
    try:
        response = request_context.get(robots_url)
    except Exception:
        return None
    if not response.ok:
        return None
    parser = RobotFileParser()
    parser.parse(response.text().splitlines())
    return parser


def find_links(page):
    hrefs = page.eval_on_selector_all("a[href]", "list => list.map(e => e.href)")

    base_url = page.url
    links = set()

    for href in hrefs:
        full = clean_url(urljoin(base_url, href))
        if full is None or not same_site(full, base_url):
            continue
        links.add(full)

    return links


def crawl(page, start_url, max_pages = 200):
    to_visit = [clean_url(start_url)]
    seen = set()

    while to_visit and len(seen) < max_pages:
        url = to_visit.pop(0)

        if url in seen:
            continue

        try:
            page.goto(url)
        except Exception:
            print(f"Couldn't open {url}")
            seen.add(url)
            continue

        seen.add(url)

        for link in find_links(page):
            if link not in seen and link not in to_visit:
                to_visit.append(link)

    # Pages we visited + links we found but didn't have time to visit
    return seen | set(to_visit)


def read_sitemap(page, start_url, max_sitemaps=20):
    # The sitemap usually lives at https://site.com/sitemap.xml
    sitemaps_to_read = [urljoin(start_url, "/sitemap.xml")]
    sitemaps_read = 0
    routes = set()

    while sitemaps_to_read and sitemaps_read < max_sitemaps:
        sitemap_url = sitemaps_to_read.pop(0)
        sitemaps_read += 1

        try:
            response = page.request.get(sitemap_url)
        except Exception:
            print(f"Couldn't download {sitemap_url}")
            continue

        if not response.ok:
            print(f"No sitemap at {sitemap_url} (status {response.status})")
            continue

        try:
            root = ElementTree.fromstring(response.body())
        except ElementTree.ParseError:
            print(f"{sitemap_url} isn't valid XML")
            continue

        # Every address in a sitemap sits inside a <loc> tag
        for tag in root.iter():
            if not tag.tag.endswith("loc") or not tag.text:
                continue
            url = tag.text.strip()

            # Big sites split their sitemap into smaller sitemaps.
            # If this address is another sitemap, read it later.
            if url.endswith(".xml") or url.endswith(".xml.gz"):
                sitemaps_to_read.append(url)
            else:
                cleaned = clean_url(url)
                if cleaned is not None:
                    routes.add(cleaned)

    return routes
