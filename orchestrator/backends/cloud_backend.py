"""Opt-in OpenAI-compatible comparison endpoints. No environment reads at import time."""

import base64
import os
from io import BytesIO
from urllib.parse import urlsplit

import aiohttp
from PIL import Image

from .base import ExecutionBackend, Request


class CloudBackend(ExecutionBackend):
    def __init__(self, *, vision=False):
        prefix = "GAMEASSET_VISION" if vision else "GAMEASSET_CLOUD"
        self.base = os.environ.get(prefix + "_BASE_URL", "").rstrip("/")
        self.key = os.environ.get(prefix + "_API_KEY", "")
        self.model = os.environ.get(prefix + "_MODEL", "")
        url = urlsplit(self.base)
        local = url.hostname in {"localhost", "127.0.0.1", "::1"}
        if (not url.hostname or url.username or url.password or url.query or url.fragment
                or (url.scheme != "https" and not (local and url.scheme == "http"))
                or not self.model or (not self.key and not local)):
            raise ValueError(f"configure {prefix}_BASE_URL, _MODEL and _API_KEY")

    async def _post(self, route, body):
        headers = {"Authorization": "Bearer " + self.key} if self.key else {}
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=240)) as client:
            async with client.post(self.base + route, json=body, headers=headers,
                                   allow_redirects=False) as response:
                if response.status != 200:
                    raise RuntimeError(f"comparison endpoint HTTP {response.status}")
                return await response.json()

    async def generate(self, request: Request) -> Image.Image:
        if request.reference or request.loras:
            raise ValueError("comparison generation supports text-to-image only")
        data = await self._post("/images/generations", {
            "model": self.model, "prompt": request.prompt,
            "size": f"{request.width}x{request.height}", "response_format": "b64_json",
        })
        with Image.open(BytesIO(base64.b64decode(data["data"][0]["b64_json"], validate=True))) as im:
            return im.copy()

    async def score(self, image: Image.Image, prompt: str) -> str:
        buf = BytesIO()
        image.save(buf, format="PNG")
        uri = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
        content = [{"type": "text", "text": prompt}, {"type": "image_url", "image_url": {"url": uri}}]
        result = await self._post("/chat/completions", {
            "model": self.model, "messages": [{"role": "user", "content": content}],
            "temperature": 0,
        })
        return result["choices"][0]["message"]["content"]
