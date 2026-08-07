import ipaddress
import socket
from collections import deque
from dataclasses import dataclass
from urllib.parse import urldefrag, urljoin, urlparse
from urllib.robotparser import RobotFileParser

import httpx
from bs4 import BeautifulSoup


@dataclass(frozen=True)
class CrawledPage:
    url: str
    title: str
    text: str


def validate_public_url(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("Only public HTTP(S) URLs are allowed")
    try:
        addresses = socket.getaddrinfo(parsed.hostname, parsed.port or 443, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise ValueError("Unable to resolve URL host") from exc
    for address in addresses:
        ip = ipaddress.ip_address(address[4][0])
        if not ip.is_global:
            raise ValueError("Private or reserved network targets are blocked")


async def crawl(start_url: str, *, max_pages: int, max_depth: int) -> list[CrawledPage]:
    validate_public_url(start_url)
    origin = urlparse(start_url)
    robot_url = f"{origin.scheme}://{origin.netloc}/robots.txt"
    robot = RobotFileParser(robot_url)
    async with httpx.AsyncClient(
        timeout=20, headers={"User-Agent": "RAGScaffoldingBot/0.1"}
    ) as client:
        try:
            robots_response = await client.get(robot_url)
            robot.parse(robots_response.text.splitlines() if robots_response.is_success else [])
        except httpx.HTTPError:
            robot.parse([])
        queue: deque[tuple[str, int]] = deque([(start_url, 0)])
        seen: set[str] = set()
        pages: list[CrawledPage] = []
        while queue and len(pages) < max_pages:
            url, depth = queue.popleft()
            url = urldefrag(url)[0]
            if url in seen or not robot.can_fetch("RAGScaffoldingBot", url):
                continue
            seen.add(url)
            validate_public_url(url)
            response = await client.get(url, follow_redirects=False)
            if response.is_redirect:
                redirected = urljoin(url, response.headers["location"])
                validate_public_url(redirected)
                if urlparse(redirected).netloc == origin.netloc:
                    queue.appendleft((redirected, depth))
                continue
            response.raise_for_status()
            if "text/html" not in response.headers.get("content-type", ""):
                continue
            soup = BeautifulSoup(response.text, "html.parser")
            for node in soup(["script", "style", "nav", "noscript"]):
                node.decompose()
            title = soup.title.string.strip() if soup.title and soup.title.string else url
            text = "\n\n".join(
                line.strip() for line in soup.get_text("\n").splitlines() if line.strip()
            )
            pages.append(CrawledPage(url, title, text))
            if depth < max_depth:
                for link in soup.select("a[href]"):
                    child = urldefrag(urljoin(url, str(link["href"])))[0]
                    parsed = urlparse(child)
                    if parsed.scheme in {"http", "https"} and parsed.netloc == origin.netloc:
                        queue.append((child, depth + 1))
    return pages
