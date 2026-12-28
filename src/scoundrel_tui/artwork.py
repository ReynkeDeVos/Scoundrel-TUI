from __future__ import annotations

import os
import threading
from base64 import b64encode
from contextlib import suppress
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageOps
from rich.align import Align
from rich.console import RenderableType
from rich.text import Text
from textual_image.renderable import halfcell, sixel, tgp

from scoundrel_tui.config import (
    ART_CACHE,
    ART_CACHE_MAX_BYTES,
    ASSET_ROOT,
    DEFAULT_IMAGE_CELL_HEIGHT_PX,
    DEFAULT_IMAGE_CELL_WIDTH_PX,
    ITEM_CARD_ART_SCALE,
)
from scoundrel_tui.game import Card, Suit


def card_asset_map(folder: Path, values: range) -> dict[int, Path]:
    mapped: dict[int, Path] = {}
    for value in values:
        matches = sorted(path for path in folder.glob(f"{value:02}-*") if path.is_file())
        if matches:
            mapped[value] = matches[0]
    return mapped


def pixel_folder(folder: Path) -> Path:
    matches = sorted(path for path in folder.glob("pixel-*") if path.is_dir())
    if not matches:
        return folder
    return max(matches, key=lambda path: len(card_asset_map(path, range(2, 15))))


CLUBS_ASSET_FOLDER = ASSET_ROOT / "monsters" / "clubs"
SPADES_ASSET_FOLDER = ASSET_ROOT / "monsters" / "spades"
WEAPON_ASSET_FOLDER = ASSET_ROOT / "weapons"
POTION_ASSET_FOLDER = ASSET_ROOT / "potions"

MONSTER_PORTRAITS = {
    Suit.CLUBS: card_asset_map(CLUBS_ASSET_FOLDER, range(2, 15)),
    Suit.SPADES: card_asset_map(SPADES_ASSET_FOLDER, range(2, 15)),
}

PIXEL_MONSTER_PORTRAITS = {
    Suit.CLUBS: card_asset_map(pixel_folder(CLUBS_ASSET_FOLDER), range(2, 15)),
    Suit.SPADES: card_asset_map(pixel_folder(SPADES_ASSET_FOLDER), range(2, 15)),
}

WEAPON_IMAGES = card_asset_map(WEAPON_ASSET_FOLDER, range(2, 11))
POTION_IMAGES = card_asset_map(POTION_ASSET_FOLDER, range(2, 11))
PIXEL_WEAPON_IMAGES = card_asset_map(pixel_folder(WEAPON_ASSET_FOLDER), range(2, 11))
PIXEL_POTION_IMAGES = card_asset_map(pixel_folder(POTION_ASSET_FOLDER), range(2, 11))
BARE_HANDS_IMAGE = WEAPON_ASSET_FOLDER / "00-fist-human.avif"


def asset_for(card: Card, *, pixel: bool = False) -> Path | None:
    if card.kind == "Monster":
        path = (PIXEL_MONSTER_PORTRAITS if pixel else MONSTER_PORTRAITS)[card.suit].get(card.value)
    elif card.kind == "Weapon":
        path = (PIXEL_WEAPON_IMAGES if pixel else WEAPON_IMAGES).get(card.value)
    else:
        path = (PIXEL_POTION_IMAGES if pixel else POTION_IMAGES).get(card.value)
    return path if path and path.exists() else None


def image_mode() -> str:
    requested = os.environ.get("SCOUNDREL_IMAGE_MODE", "kitty").lower()
    if requested in {"kitty", "tgp", "sixel", "halfcell", "off"}:
        return requested
    return "kitty"


def image_cell_pixels() -> tuple[int, int]:
    width = env_int("SCOUNDREL_IMAGE_CELL_WIDTH_PX", DEFAULT_IMAGE_CELL_WIDTH_PX)
    height = env_int("SCOUNDREL_IMAGE_CELL_HEIGHT_PX", DEFAULT_IMAGE_CELL_HEIGHT_PX)
    return max(4, width), max(8, height)


def env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


def fitted_image(
    path: str,
    width_px: int,
    height_px: int,
    content_scale: float = 1.0,
    *,
    sharp: bool = False,
    output_size: tuple[int, int] | None = None,
) -> Path:
    source = Path(path)
    source_mtime_ns = source.stat().st_mtime_ns
    scale_id = int(content_scale * 100)
    sharp_id = 1 if sharp else 0
    output_size = output_size or (width_px, height_px)
    return _fitted_image_cached(str(source), width_px, height_px, scale_id, sharp_id, output_size, source_mtime_ns)


@lru_cache(maxsize=512)
def _fitted_image_cached(
    path: str,
    width_px: int,
    height_px: int,
    scale_id: int,
    sharp_id: int,
    output_size: tuple[int, int],
    source_mtime_ns: int,
) -> Path:
    source = Path(path)
    source_id = "__".join(source.relative_to(ASSET_ROOT).parts)
    resample_id = "nearest" if sharp_id else "smooth"
    resized_id = "" if output_size == (width_px, height_px) else f"-to{output_size[0]}x{output_size[1]}"
    target = ART_CACHE / f"{source_id}-{width_px}x{height_px}-s{scale_id}-{resample_id}{resized_id}.png"
    # Another running game may trim the cache at any moment, so the file can vanish in between.
    with suppress(FileNotFoundError):
        if target.stat().st_mtime >= source.stat().st_mtime:
            os.utime(target)  # trim_art_cache removes what was not used for the longest time
            return target
    target.parent.mkdir(parents=True, exist_ok=True)
    content_scale = scale_id / 100
    resample = Image.Resampling.NEAREST if sharp_id else Image.Resampling.LANCZOS
    with Image.open(source) as image:
        image = image.convert("RGBA")
        fit_width = max(1, int(width_px * content_scale))
        fit_height = max(1, int(height_px * content_scale))
        fitted = ImageOps.contain(image, (fit_width, fit_height), resample)
    canvas = Image.new("RGBA", (width_px, height_px), (0, 0, 0, 0))
    canvas.alpha_composite(fitted, ((width_px - fitted.width) // 2, (height_px - fitted.height) // 2))
    if resized_id:
        canvas = canvas.resize(output_size)
    # The file is sent to the terminal as it is, so a half-written one must never get the final name.
    partial = target.with_name(f"{target.name}.{os.getpid()}-{threading.get_ident()}.tmp")
    try:
        canvas.save(partial, format="PNG", compress_level=2)
        partial.replace(target)
    except BaseException:
        partial.unlink(missing_ok=True)
        raise
    return target


def trim_art_cache() -> None:
    """Every window size stores its own pictures; keep the recently used ones within the limit."""
    pictures = []
    for path in ART_CACHE.glob("*.png"):
        with suppress(OSError):
            stat = path.stat(follow_symlinks=False)
            pictures.append((stat.st_mtime, stat.st_size, path))
    used = 0
    for _, size, path in sorted(pictures, reverse=True):
        used += size
        if used > ART_CACHE_MAX_BYTES:
            with suppress(OSError):
                path.unlink()


class StoredKittyImage(tgp.Image):
    """A Kitty image that sends the stored PNG file instead of unpacking, resizing and compressing it on every run."""

    def __init__(self, path: str, width: int, height: int, fit_size: tuple[int, int], content_scale: float) -> None:
        # The parent would load the whole picture; with a fixed width and height it only needs some image.
        super().__init__(Image.new("RGBA", (1, 1)), width=width, height=height)
        self._path = path
        self._fit_size = fit_size
        self._content_scale = content_scale

    def prepare(self) -> None:
        """Store the PNG file now, so that the first drawing only has to send it."""
        self._stored_file(*self._render_size.get_pixel_size(0, 0, tgp.get_cell_size()))

    def _stored_file(self, width: int, height: int) -> Path:
        return fitted_image(
            self._path,
            *self._fit_size,
            self._content_scale,
            sharp=is_pixel_asset(Path(self._path)),
            output_size=(width, height),
        )

    def _send_image_to_terminal(self, width: int, height: int) -> None:
        payload = b64encode(self._stored_file(width, height).read_bytes()).decode("ascii")
        self.terminal_image_id = next(tgp.Image._image_id_counter)
        for start in range(0, len(payload), 4096):
            more = start + 4096 < len(payload)
            tgp._send_tgp_message(
                i=self.terminal_image_id, m=int(more), f=100, payload=payload[start : start + 4096], q=2
            )


def card_image(path: Path | None, width: int = 18, height: int = 11, content_scale: float = 1.0) -> RenderableType:
    if path is None or image_mode() == "off":
        return Text("")
    cell_width_px, cell_height_px = image_cell_pixels()
    fit_size = (width * cell_width_px, height * cell_height_px)
    mode = image_mode()
    if mode in {"kitty", "tgp"}:
        return cached_terminal_image(str(path), mode, width, height, path.stat().st_mtime_ns, fit_size, content_scale)
    fitted = fitted_image(str(path), *fit_size, content_scale, sharp=is_pixel_asset(path))
    fitted_mtime_ns = fitted.stat().st_mtime_ns
    return cached_terminal_image(str(fitted), mode, width, height, fitted_mtime_ns, fit_size, content_scale)


def is_pixel_asset(path: Path) -> bool:
    return any(part.startswith("pixel-") for part in path.parts)


@lru_cache(maxsize=512)
def cached_terminal_image(
    path: str,
    mode: str,
    width: int,
    height: int,
    mtime_ns: int,
    fit_size: tuple[int, int],
    content_scale: float,
) -> RenderableType:
    if mode in {"kitty", "tgp"}:
        return StoredKittyImage(path, width, height, fit_size, content_scale)
    fitted = Path(path)
    if mode == "sixel":
        return sixel.Image(fitted, width=width, height=height)
    return halfcell.Image(fitted, width=width, height=height)


def card_spacer(width: int, height: int) -> RenderableType:
    return Align.center(Text(" " * width), vertical="middle", width=width, height=height)


def card_picture(card: Card, path: Path | None, width: int, height: int) -> RenderableType:
    content_scale = 1.0 if card.kind == "Monster" else ITEM_CARD_ART_SCALE
    return card_image(path, width=width, height=height, content_scale=content_scale)


def card_art(card: Card, path: Path | None, width: int, height: int) -> RenderableType:
    return Align.center(
        card_picture(card, path, width, height),
        vertical="middle",
        width=width,
        height=height,
    )
