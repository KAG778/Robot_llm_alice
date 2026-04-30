"""Web Fetcher MCP Server.

Fetches web pages and extracts readable text content.
Exposes a `fetch_url` tool for the brain to retrieve web content.

Requirements:
    - beautifulsoup4 installed (pip install beautifulsoup4)
    - mcp SDK with FastMCP support

Environment:
    PORT: Port to run this MCP server on (default: 9003)
"""
from __future__ import annotations

import os
import urllib.request

from bs4 import BeautifulSoup
from mcp.server.fastmcp import FastMCP

_port = int(os.environ.get("PORT", "9003"))
mcp = FastMCP(
    "Web Fetcher",
    stateless_http=True,
    json_response=True,
    host="0.0.0.0",
    port=_port,
)


@mcp.tool()
def fetch_url(url: str, max_length: int = 5000) -> str:
    """Fetch a web page URL and extract its text content.
    Returns the readable text from the page, useful for summarizing
    web content.
    """
    try:
        req = urllib.request.Request(url, headers={
            "User-Agent": "Mozilla/5.0 (compatible; HHS-Brain-Bot/1.0)"
        })
        with urllib.request.urlopen(req, timeout=15) as resp:
            html = resp.read().decode("utf-8", errors="replace")

        soup = BeautifulSoup(html, "html.parser")

        # Remove script, style, nav, footer, header elements
        for tag in soup(["script", "style", "nav", "footer", "header"]):
            tag.decompose()

        text = soup.get_text(separator="\n", strip=True)

        # Truncate if needed
        if len(text) > max_length:
            text = text[:max_length] + "\n... (truncated)"

        return text

    except Exception as e:
        return f"Fetch error: {str(e)}"


if __name__ == "__main__":
    mcp.run(transport="streamable-http")
