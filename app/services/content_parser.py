import httpx
from bs4 import BeautifulSoup


BOILERPLATE_TAGS = ["nav", "footer", "header", "script", "style", "aside"]


def fetch_html(url: str) -> str:
    try:
        resp = httpx.get(url, timeout=10, follow_redirects=True)
        resp.raise_for_status()
        return resp.text
    except Exception as e:
        raise ValueError(f"url_fetch_failed: {e}")


def strip_boilerplate(soup: BeautifulSoup) -> BeautifulSoup:
    for tag in BOILERPLATE_TAGS:
        for el in soup.find_all(tag):
            el.decompose()
    return soup


def get_plain_text(html: str) -> str:
    soup = BeautifulSoup(html, "html.parser")
    soup = strip_boilerplate(soup)
    return soup.get_text(separator=" ", strip=True)


def get_first_paragraph(html: str) -> str:
    soup = BeautifulSoup(html, "html.parser")
    p = soup.find("p")
    if p:
        return p.get_text(strip=True)
    # fallback: first non-empty line of plain text
    lines = [l.strip() for l in html.splitlines() if l.strip()]
    return lines[0] if lines else ""


def parse_content(input_type: str, input_value: str) -> str:
    if input_type == "url":
        return fetch_html(input_value)
    elif input_type == "text":
        return input_value
    else:
        raise ValueError(f"Unknown input_type: {input_type}")
