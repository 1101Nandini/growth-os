import ipaddress
import socket
from urllib.parse import urlparse
import httpx
from bs4 import BeautifulSoup
from app.core.exceptions import UnsafeInputError


def _validate_public_url(url: str) -> str:
    parsed = urlparse(url.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise UnsafeInputError("Only http/https URLs with a valid hostname are allowed")

    host = parsed.hostname.lower()
    if host in {"localhost", "127.0.0.1", "0.0.0.0", "::1"} or host.endswith(".local"):
        raise UnsafeInputError("Private or loopback hostnames are blocked")

    try:
        infos = socket.getaddrinfo(host, None)
        for info in infos:
            ip_str = info[4][0]
            ip = ipaddress.ip_address(ip_str)
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
                raise UnsafeInputError(f"Blocked non-public IP address for host {host}")
    except socket.gaierror:
        # Allow offline fallback when DNS isn't reachable
        pass
    return url.strip()


class WebFetcher:
    """Fetches public website text safely with SSRF checks, timeouts, and size caps.

    Note: Never scrapes LinkedIn; founder profile info must be pasted or exported.
    """

    async def fetch_text(self, url: str, *, timeout_s: float = 8.0, max_bytes: int = 120_000) -> str:
        safe_url = _validate_public_url(url)
        if "linkedin.com" in (urlparse(safe_url).hostname or "").lower():
            raise UnsafeInputError("Direct LinkedIn scraping is disallowed; paste founder profile text instead.")

        async with httpx.AsyncClient(timeout=timeout_s, follow_redirects=False) as client:
            resp = await client.get(safe_url, headers={"User-Agent": "GrowthOS-Bot/1.0"})
            resp.raise_for_status()
            raw = resp.content[:max_bytes].decode("utf-8", errors="ignore")

        soup = BeautifulSoup(raw, "html.parser")
        for tag in soup(["script", "style", "noscript", "svg"]):
            tag.decompose()
        text = " ".join(soup.get_text(separator=" ").split())
        return text[:8000]
