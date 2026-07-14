"""Bing Web Search MCP Server.

Performs web searches via Bing HTML scraping (no API key needed).
Exposes a `web_search` tool for the brain to perform web searches.

Requirements:
    - beautifulsoup4 installed
    - mcp SDK with FastMCP support

Environment:
    PORT: Port to run this MCP server on (default: 9001)
"""
from __future__ import annotations

import os
import urllib.parse
import urllib.request

from bs4 import BeautifulSoup
from mcp.server.fastmcp import FastMCP

_port = int(os.environ.get("PORT", "9001"))
mcp = FastMCP(
    "Web Search",
    stateless_http=True,
    json_response=True,
    host="0.0.0.0",
    port=_port,
)

_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
}


def _bypass_proxy_opener():
    """Build an opener that bypasses proxy (for VPN/restricted networks)."""
    proxy_handler = urllib.request.ProxyHandler({})
    return urllib.request.build_opener(proxy_handler)


@mcp.tool()
def web_search(query: str, language: str = "zh-CN", max_results: int = 5) -> str:
    """Search the web using Bing. No API key needed.
    Supports Chinese and English queries. Returns top search results
    with titles, URLs, and snippets.
    """
    try:
        params = urllib.parse.urlencode({"q": query, "setlang": language})
        url = f"https://www.bing.com/search?{params}"

        req = urllib.request.Request(url, headers=_HEADERS)

        old_no_proxy = os.environ.get("no_proxy")
        os.environ["no_proxy"] = "*"
        try:
            opener = _bypass_proxy_opener()
            with opener.open(req, timeout=10) as resp:
                html = resp.read().decode("utf-8", errors="replace")
        finally:
            if old_no_proxy is not None:
                os.environ["no_proxy"] = old_no_proxy
            elif "no_proxy" in os.environ:
                del os.environ["no_proxy"]

        soup = BeautifulSoup(html, "html.parser")
        results = []
        for item in soup.select("li.b_algo")[:max_results]:
            title_el = item.select_one("h2 a")
            snippet_el = item.select_one(".b_caption p") or item.select_one("p")

            title = title_el.get_text(strip=True) if title_el else "No Title"
            href = title_el.get("href", "") if title_el else ""
            snippet = snippet_el.get_text(strip=True) if snippet_el else ""

            results.append(f"- [{title}]({href})\n  {snippet}")

        return "\n\n".join(results) if results else "No results found."

    except Exception as e:
        return f"Search error: {str(e)}"


if __name__ == "__main__":
    mcp.run(transport="streamable-http")
