from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

IMAGE_ROOT = Path("assets/images")
ScreenSize = tuple[int, int]


@dataclass(frozen=True, slots=True)
class TemplateSource:
    path: Path
    resolution: ScreenSize | None = None

    def accepts_size(self, size: ScreenSize, *, anchored: bool) -> bool:
        if self.resolution is None:
            return True
        if anchored:
            return size == self.resolution
        return size[0] <= self.resolution[0] and size[1] <= self.resolution[1]


def template_sources(group: str, target: str, resolution: ScreenSize | None) -> Iterator[TemplateSource]:
    """Yield an exact-size template and then the scalable base, within one theme/language group."""
    relative = Path(target)
    if relative.is_absolute() or relative.drive or ".." in relative.parts:
        return
    group_root = IMAGE_ROOT / group
    if resolution is not None:
        width, height = resolution
        native = group_root / "_resolutions" / f"{width}x{height}" / relative
        if native.is_file():
            yield TemplateSource(native, resolution)
    base = group_root / relative
    if base.is_file():
        yield TemplateSource(base)
