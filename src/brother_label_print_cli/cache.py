import json
import os
import platform
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

APP_NAME = "brother-label-print"


@dataclass(frozen=True)
class CachedPrinter:
    host: str
    port: int = 9100
    model: str | None = None
    tape_width_mm: int | None = None
    media_type: int | None = None
    discovered_at: str = ""

    @classmethod
    def create(
        cls,
        *,
        host: str,
        port: int = 9100,
        model: str | None = None,
        tape_width_mm: int | None = None,
        media_type: int | None = None,
    ) -> "CachedPrinter":
        return cls(
            host=host,
            port=port,
            model=model,
            tape_width_mm=tape_width_mm,
            media_type=media_type,
            discovered_at=datetime.now(timezone.utc).isoformat(),
        )


def default_cache_path() -> Path:
    override = os.environ.get("BROTHER_LABEL_CACHE")
    if override:
        return Path(override).expanduser()

    system = platform.system()
    if system == "Darwin":
        return Path.home() / "Library" / "Caches" / APP_NAME / "printers.json"
    if system == "Windows":
        root = os.environ.get("LOCALAPPDATA")
        if root:
            return Path(root) / APP_NAME / "Cache" / "printers.json"
    xdg_cache_home = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache"))
    return xdg_cache_home / APP_NAME / "printers.json"


class PrinterCache:
    def __init__(self, path: Path | None = None):
        self.path = path or default_cache_path()

    def load(self) -> list[CachedPrinter]:
        if not self.path.exists():
            return []
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return []
        return [CachedPrinter(**item) for item in raw.get("printers", []) if "host" in item]

    def save(self, printers: list[CachedPrinter]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"printers": [asdict(printer) for printer in printers]}
        self.path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    def upsert_many(self, printers: list[CachedPrinter]) -> list[CachedPrinter]:
        by_key = {(printer.host, printer.port): printer for printer in self.load()}
        for printer in printers:
            by_key[(printer.host, printer.port)] = printer
        merged = sorted(by_key.values(), key=lambda item: item.discovered_at, reverse=True)
        self.save(merged)
        return merged

    def first(self) -> CachedPrinter | None:
        printers = self.load()
        return printers[0] if printers else None
