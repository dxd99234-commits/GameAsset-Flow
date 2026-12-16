from abc import ABC, abstractmethod
from dataclasses import dataclass

from PIL import Image


@dataclass(frozen=True)
class Request:
    workflow: dict
    prompt: str
    seed: int
    width: int
    height: int
    models: dict
    loras: list
    reference: bytes | None = None


class ExecutionBackend(ABC):
    @abstractmethod
    async def generate(self, request: Request) -> Image.Image:
        """Resolve one generation request to independent pixels."""
