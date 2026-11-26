"""HTML → structured text (sections + links). Pure function of the bytes: no network, deterministic, testable on fixtures."""

import re
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup, Tag

from app.schemas.tools import LinkInfo, PageSection, PageText
from app.tools.text import canonical_url, normalize_text

# Form *controls* are dropped, never <form> itself: ASP.NET WebForms/SharePoint sites (e.g. HEC) wrap the whole page in one <form>.
_DROP_TAGS = ["script", "style", "noscript", "svg", "iframe", "template", "input", "select", "button", "textarea"]
_BOILERPLATE_TAGS = ["nav", "footer", "header", "aside"]
_HEADINGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
_BLOCKS = {"p", "li", "td", "th", "dd", "dt", "blockquote", "pre", "caption"} | _HEADINGS
_CONTAINERS = {"ul", "ol", "p", "div", "table", "section", "article"}
_TOKEN_SPLIT = re.compile(r"[-_\s]+")
_BOILERPLATE_TOKENS = {
    "nav", "navbar", "navigation", "menu", "megamenu", "footer", "breadcrumb", "breadcrumbs",
    "sitemap", "social", "newsletter", "cookie", "skip", "topbar", "header",
}
_MAX_HEADING_CHARS = 150
_MAX_LINKS = 300


def _content_root(soup: BeautifulSoup) -> Tag:
    """Semantic main content if the page declares it, otherwise <body>. Boilerplate is then removed by subtraction,
    which is more robust on CMS pages than guessing which of many 'content' boxes is the real one."""
    body = soup.body or soup
    body_chars = len(body.get_text(" ", strip=True))
    for candidate in (soup.find("main"), soup.find(attrs={"role": "main"}), soup.find("article")):
        # Declared regions are trusted only if they hold a real share of the text (HEC declares an empty role="main" box).
        if isinstance(candidate, Tag) and len(candidate.get_text(" ", strip=True)) >= max(200, body_chars * 0.2):
            return candidate
    return body


def _is_boilerplate_container(el: Tag) -> bool:
    if el.name in _BOILERPLATE_TAGS:
        return True
    if el.get("role") in ("navigation", "banner", "contentinfo"):
        return True
    names = " ".join(el.get("class", [])) + " " + (el.get("id") or "")
    tokens = {t for t in _TOKEN_SPLIT.split(names.lower()) if t}
    return bool(tokens & _BOILERPLATE_TOKENS)


def _is_heading(el: Tag) -> bool:
    # Some CMS pages wrap whole lists in <h6>; such elements are content, not headings.
    return (
        el.name in _HEADINGS
        and el.find(list(_CONTAINERS)) is None
        and len(normalize_text(el.get_text(" "))) <= _MAX_HEADING_CHARS
    )


def _is_leaf_block(el: Tag) -> bool:
    # Innermost text-bearing blocks. Plain <div>s count too: many CMS pages put body text directly in divs.
    if el.name not in _BLOCKS and el.name != "div":
        return False
    return el.find(list(_BLOCKS | {"div", "ul", "ol", "table"})) is None


def _links(soup: BeautifulSoup, base_url: str) -> list[LinkInfo]:
    seen: set[str] = set()
    links: list[LinkInfo] = []
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if not href or href.startswith(("#", "javascript:", "mailto:", "tel:")):
            continue
        absolute = urljoin(base_url, href)
        if urlsplit(absolute).scheme not in ("http", "https"):
            continue
        key = canonical_url(absolute)
        if key in seen:
            continue
        seen.add(key)
        links.append(LinkInfo(url=absolute, text=normalize_text(a.get_text(" "))[:300],
                              is_pdf=urlsplit(absolute).path.lower().endswith(".pdf")))
        if len(links) >= _MAX_LINKS:
            break
    return links


def extract_page_text(html: bytes | str, url: str) -> PageText:
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(_DROP_TAGS):
        tag.decompose()

    title = normalize_text(soup.title.get_text(" ")) if soup.title else None
    # Links come from the whole page (navigation menus are how discovery finds pages); text only from the content root.
    links = _links(soup, url)

    root = _content_root(soup)
    for tag in [el for el in root.find_all(True) if _is_boilerplate_container(el)]:
        if not tag.decomposed:
            tag.decompose()

    sections: list[PageSection] = []
    heading: str | None = None
    lines: list[str] = []

    def flush() -> None:
        if lines:
            sections.append(PageSection(heading=heading, text="\n".join(lines)))

    for el in root.find_all(True):
        if _is_heading(el):
            flush()
            heading, lines = normalize_text(el.get_text(" ")) or None, []
        elif _is_leaf_block(el):
            text = normalize_text(el.get_text(" "))
            if text and (not lines or lines[-1] != text):
                lines.append(text)
    flush()

    return PageText(url=url, title=title or None, sections=sections, links=links)
