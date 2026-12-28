from __future__ import annotations

import os
from pathlib import Path

ASSET_ROOT = Path(__file__).resolve().parent / "assets"
MAX_HEALTH = 20
CACHE_HOME = Path(os.environ.get("XDG_CACHE_HOME", ""))
ART_CACHE = (CACHE_HOME if CACHE_HOME.is_absolute() else Path.home() / ".cache") / "scoundrel-tui"
ART_CACHE_MAX_BYTES = 200_000_000
DEFAULT_IMAGE_CELL_WIDTH_PX = 10
DEFAULT_IMAGE_CELL_HEIGHT_PX = 20
ITEM_CARD_ART_SCALE = 0.375
SHELL_HORIZONTAL_MARGIN = 9
ENTRY_STORY_IMAGES = tuple(sorted(path for path in (ASSET_ROOT / "story" / "entry").glob("*") if path.is_file()))
DEATH_STORY_IMAGES = tuple(sorted(path for path in (ASSET_ROOT / "story" / "death").glob("*") if path.is_file()))
WIN_STORY_IMAGES = tuple(sorted(path for path in (ASSET_ROOT / "story" / "win").glob("*") if path.is_file()))
WIN_FLAVOR_TEXTS = {
    "trow_intro_10": (
        "You stagger from the deep with the Orb of Scoundrel, barely alive, and home bells soon answer.",
        "The dungeon spits you out wounded, but the Orb of Scoundrel shines all the way home.",
        "You crawl into dawn clutching the Orb of Scoundrel, and by dusk your name is sung at home.",
        "Barely breathing, you bear the Orb of Scoundrel home and are greeted as a legend.",
    ),
}
DEFAULT_WIN_FLAVOR_TEXTS = (
    "With the Orb of Scoundrel in hand, you limp from the last room into a hero's welcome.",
    "One last breath carries you out of the depths; the Orb of Scoundrel carries you home.",
)
WELCOME_MESSAGES = (
    "The dungeon opens. Choose carefully.",
    "Four cards wait in the dark.",
    "Steel, blood, and luck decide the way forward.",
    "The room is quiet. The deck is not.",
)
STORY_IMAGES = {
    "welcome": ASSET_ROOT / "story" / "entry" / "trow_story_06-Temple_in_the_Deep.avif",
    "death": ASSET_ROOT / "story" / "death" / "trow_story_02-The_Fall.avif",
    "win": ASSET_ROOT / "story" / "win" / "trow_intro_10.avif",
}
