from pathlib import Path

from app.tools.html_text import extract_page_text
from app.tools.text import canonical_url, normalize_text, url_hash

FIXTURES = Path(__file__).parent / "fixtures" / "pages"
CRITERIA_URL = "https://www.doecgb.gov.pk/nominations/general/criteria"


def criteria_page():
    return extract_page_text((FIXTURES / "doecgb_general_criteria.html").read_bytes(), CRITERIA_URL)


def test_real_doec_criteria_page_yields_the_official_criteria_section() -> None:
    page = criteria_page()

    section = next(s for s in page.sections if s.heading == "Eligibility Criteria for Nominations Against BS General Seats")
    lines = section.text.splitlines()
    assert "Applicant must be a citizen of Gilgit-Baltistan" in lines
    assert "Eligibility criteria will be same as set by the relevant universities." in lines
    assert any(line.startswith("Form processing fee Rs. 100.") for line in lines)
    assert page.title == "Directorate of Education Colleges GB | Nominations Criteria"


def test_list_wrapping_h6_is_treated_as_content_not_heading() -> None:
    headings = [s.heading for s in criteria_page().sections]
    assert not any(h and h.startswith("Applicant must") for h in headings)


def test_footer_and_navigation_text_are_excluded_from_sections() -> None:
    text = " ".join(s.text for s in criteria_page().sections)
    assert "All Rights are reserved" not in text
    assert "Newsletter" not in text


def test_navigation_links_are_kept_absolute_and_deduplicated() -> None:
    links = {link.url for link in criteria_page().links}

    assert "https://www.doecgb.gov.pk/nominations/engineering/criteria" in links
    assert "https://www.doecgb.gov.pk/newsandnotices" in links
    assert len(links) == len({canonical_url(u) for u in links})


def test_hec_homepage_parses() -> None:
    page = extract_page_text((FIXTURES / "hec_home.html").read_bytes(), "https://www.hec.gov.pk/english/Pages/default.aspx")

    assert any("Welcome to HEC Pakistan" in (s.heading or "") or "Welcome to HEC Pakistan" in s.text for s in page.sections)
    assert all(link.url.startswith(("http://", "https://")) for link in page.links)


def test_page_wrapped_in_a_single_form_keeps_its_content() -> None:
    html = b"""<html><body><form id="aspnetForm"><input name="__VIEWSTATE" value="x">
        <h2>Scholarships</h2><p>Need-based scholarship applications are open.</p></form></body></html>"""

    page = extract_page_text(html, "https://www.hec.gov.pk/")

    assert [(s.heading, s.text) for s in page.sections] == [("Scholarships", "Need-based scholarship applications are open.")]


def test_pdf_links_flagged_and_unsafe_schemes_dropped() -> None:
    html = b"""<html><body><main>
        <a href="/docs/Advert 2026.PDF">Advertisement</a>
        <a href="javascript:alert(1)">x</a><a href="mailto:a@b.pk">mail</a><a href="#top">top</a>
        <a href="ftp://host/file">ftp</a></main></body></html>"""

    page = extract_page_text(html, "https://www.hec.gov.pk/english/")

    assert [(link.url, link.is_pdf) for link in page.links] == [("https://www.hec.gov.pk/docs/Advert 2026.PDF", True)]


def test_text_and_url_normalization() -> None:
    assert normalize_text("Eligibility criteria \n  will") == "Eligibility criteria will"
    assert canonical_url("HTTPS://WWW.HEC.GOV.PK:443/a/b/#frag") == "https://www.hec.gov.pk/a/b"
    assert canonical_url("https://www.hec.gov.pk") == "https://www.hec.gov.pk/"
    assert url_hash("https://www.hec.gov.pk/a/") == url_hash("https://WWW.hec.gov.pk/a")
    assert canonical_url("https://www.hec.gov.pk/a?x=1") != canonical_url("https://www.hec.gov.pk/a?x=2")
    assert canonical_url("https://www.hec.gov.pk//english/Pages/x.aspx") == "https://www.hec.gov.pk/english/Pages/x.aspx"
