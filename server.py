"""A stdio MCP server. No listening port or hosted download links."""
from pathlib import Path
import os

import httpx
from mcp.server.fastmcp import FastMCP

from veo_mcp import VeoClient, DEFAULT_MODEL

mcp = FastMCP("Veo Local MCP")


def client(http: httpx.AsyncClient) -> VeoClient:
    return VeoClient(os.environ.get("GEMINI_API_KEY", ""),
                     Path(os.environ.get("VEO_OUTPUT_DIR", "veo-output")), http)


@mcp.tool()
async def generate_video(prompt: str, reference_images: list[str] | None = None,
                         aspect_ratio: str = "16:9", resolution: str = "720p",
                         duration_seconds: int = 8, model: str = DEFAULT_MODEL,
                         confirm_cost: bool = False) -> dict:
    """Start one paid Google Veo operation only when the user explicitly authorizes its cost.
    Use inline base64 PNG/JPEG/WebP reference images, not arbitrary URLs or file paths.
    """
    async with httpx.AsyncClient(timeout=60, trust_env=False) as http:
        return await client(http).generate(prompt, reference_images or [], aspect_ratio,
                                           resolution, duration_seconds, model, confirm_cost)


@mcp.tool()
async def check_video_status(operation_name: str) -> dict:
    """Check whether an authorized Veo operation has completed."""
    async with httpx.AsyncClient(timeout=45, trust_env=False) as http:
        return await client(http).status(operation_name)


@mcp.tool()
async def get_video(operation_name: str) -> dict:
    """Download a completed video into the configured local output directory."""
    async with httpx.AsyncClient(timeout=120, trust_env=False) as http:
        return await client(http).download(operation_name)


if __name__ == "__main__":
    mcp.run(transport="stdio")
