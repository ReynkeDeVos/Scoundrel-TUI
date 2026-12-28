from __future__ import annotations

import os
from base64 import b64encode
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageOps
from rich.align import Align
from rich.console import RenderableType
from rich.text import Text
from textual_image.renderable import halfcell, sixel, tgp

from scoundrel_tui.config import (
    ART_CACHE,
    ASSET_ROOT,
    DEFAULT_IMAGE_CELL_HEIGHT_PX,
    DEFAULT_IMAGE_CELL_WIDTH_PX,
    ITEM_CARD_ART_SCALE,
    ROOT,
)
from scoundrel_tui.game import Card, Suit


_TGP_MESSAGE_START = "\x1b_G"
_TGP_MESSAGE_END = "\x1b\\"
_tmux_tgp_patched = False


def enable_tmux_tgp_passthrough() -> None:
    global _tmux_tgp_patched

    if not os.environ.get("TMUX") or _tmux_tgp_patched:
        return

    def send_tgp_message_tmux(*, payload: str | None = None, **kwargs: int | str | None) -> None:
        import sys

        if not sys.__stdout__:
            raise RuntimeError("sys.__stdout__ is None")

        parts = [
            _TGP_MESSAGE_START,
            ",".join(f"{k}={v}" for k, v in kwargs.items() if v is not None),
            f";{payload}" if payload else "",
            _TGP_MESSAGE_END,
        ]
        sequence = "".join(parts).replace("\x1b", "\x1b\x1b")
        sys.__stdout__.write(f"\x1bPtmux;\x1b{sequence}\x1b\\")
        sys.__stdout__.flush()

    setattr(tgp, "_send_tgp_message", send_tgp_message_tmux)
    _tmux_tgp_patched = True


enable_tmux_tgp_passthrough()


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
        portraits = PIXEL_MONSTER_PORTRAITS if pixel else MONSTER_PORTRAITS
        fallback = MONSTER_PORTRAITS[card.suit].get(card.value)
        path = portraits[card.suit].get(card.value, fallback)
    elif card.kind == "Weapon":
        path = (PIXEL_WEAPON_IMAGES if pixel else WEAPON_IMAGES).get(card.value, WEAPON_IMAGES.get(card.value))
    else:
        path = (PIXEL_POTION_IMAGES if pixel else POTION_IMAGES).get(card.value, POTION_IMAGES.get(card.value))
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
    source_id = str(source.relative_to(ROOT) if source.is_relative_to(ROOT) else source).replace("/", "__")
    resample_id = "nearest" if sharp_id else "smooth"
    resized_id = "" if output_size == (width_px, height_px) else f"-to{output_size[0]}x{output_size[1]}"
    target = ART_CACHE / f"{source_id}-{width_px}x{height_px}-s{scale_id}-{resample_id}{resized_id}.png"
    if target.exists() and target.stat().st_mtime >= source.stat().st_mtime:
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
    partial = target.with_name(f"{target.name}.{os.getpid()}.tmp")
    canvas.save(partial, format="PNG", compress_level=2)
    partial.replace(target)
    return target


class StoredKittyImage(tgp.Image):
    """A Kitty image that sends the stored PNG file instead of unpacking, resizing and compressing it on every run."""

    def __init__(self, path: str, width: int, height: int, fit_size: tuple[int, int], content_scale: float) -> None:
        # The parent would load the whole picture; with a fixed width and height it only needs some image.
        super().__init__(Image.new("RGBA", (1, 1)), width=width, height=height)
        self._path = path
        self._fit_size = fit_size
        self._content_scale = content_scale

    def _send_image_to_terminal(self, width: int, height: int) -> None:
        stored = fitted_image(
            self._path,
            *self._fit_size,
            self._content_scale,
            sharp=is_pixel_asset(Path(self._path)),
            output_size=(width, height),
        )
        payload = b64encode(stored.read_bytes()).decode("ascii")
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


def transparent_image(width: int, height: int) -> Path:
    cell_width_px, cell_height_px = image_cell_pixels()
    pixel_width = max(1, width * cell_width_px)
    pixel_height = max(1, height * cell_height_px)
    target = ART_CACHE / f"transparent-{pixel_width}x{pixel_height}.png"
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGBA", (pixel_width, pixel_height), (0, 0, 0, 0)).save(target)
    return target


def card_spacer(width: int, height: int) -> RenderableType:
    if image_mode() == "off":
        return Align.center(Text(""), width=width, height=height)
    return Align.center(
        card_image(transparent_image(width, height), width=width, height=height),
        vertical="middle",
        width=width,
        height=height,
    )


def card_art(card: Card, path: Path | None, width: int, height: int) -> RenderableType:
    content_scale = 1.0 if card.kind == "Monster" else ITEM_CARD_ART_SCALE
    return Align.center(
        card_image(path, width=width, height=height, content_scale=content_scale),
        vertical="middle",
        width=width,
        height=height,
    )


__all__ = [
    "BARE_HANDS_IMAGE",
    "CLUBS_ASSET_FOLDER",
    "MONSTER_PORTRAITS",
    "PIXEL_MONSTER_PORTRAITS",
    "PIXEL_POTION_IMAGES",
    "PIXEL_WEAPON_IMAGES",
    "POTION_ASSET_FOLDER",
    "POTION_IMAGES",
    "SPADES_ASSET_FOLDER",
    "WEAPON_ASSET_FOLDER",
    "WEAPON_IMAGES",
    "asset_for",
    "cached_terminal_image",
    "card_art",
    "card_asset_map",
    "card_image",
    "card_spacer",
    "enable_tmux_tgp_passthrough",
    "env_int",
    "fitted_image",
    "image_cell_pixels",
    "image_mode",
    "is_pixel_asset",
    "pixel_folder",
    "transparent_image",
]
