from __future__ import annotations

import random
from pathlib import Path

from PIL import Image
from rich import box
from rich.align import Align
from rich.console import Group, RenderableType
from rich.panel import Panel
from rich.table import Table
from rich.text import Text
from textual import events
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Container, Vertical
from textual.reactive import reactive
from textual.timer import Timer
from textual.widgets import Static
from textual.worker import get_current_worker

from scoundrel_tui.artwork import (
    BARE_HANDS_IMAGE,
    StoredKittyImage,
    asset_for,
    card_art,
    card_image,
    card_picture,
    card_spacer,
    trim_art_cache,
)
from scoundrel_tui.config import (
    DEFAULT_WIN_FLAVOR_TEXTS,
    DEATH_STORY_IMAGES,
    ENTRY_STORY_IMAGES,
    MAX_HEALTH,
    SHELL_HORIZONTAL_MARGIN,
    STORY_IMAGES,
    WELCOME_MESSAGES,
    WIN_FLAVOR_TEXTS,
    WIN_STORY_IMAGES,
)
from scoundrel_tui.game import Card, GameState, Suit

DUNGEON_BLACK = "#070909"
PARCHMENT_TEXT = "#d8cdb9"
PARCHMENT_BRIGHT = "#f1e5c8"
PARCHMENT_MUTED = "#d2b98d"
ASH_LABEL = "#8f8679"
ASH_LOG = "#9f9688"
EMBER_GOLD = "#f8d27d"
BRASS_BORDER = "#b8a06d"
COPPER_LABEL = "#9e8454"
MONSTER_RED = "#f05d4f"
LETHAL_RED = "#ff3b30"
WARNING_RED = "#d9695d"
WEAPON_BLUE = "#74b7e8"
WEAPON_FOCUS_BLUE = "#95c7ff"
POTION_GREEN = "#71d083"
WIN_GREEN = "#8df59b"
POTION_PREVIEW_GREEN = "#b8ff7a"
DANGER_ORANGE = "#ff7a1a"
DAMAGE_AMBER = "#d9a15c"
EMPTY_BORDER = "#2c3030"
DEAD_CELL = "#323232"
QUIET_TEXT = "#595959"
INACTIVE_MARK = "#4b4540"
CARD_META = "#71685c"
ACTION_TEXT = "#c6b9a2"
CONFIRM_TEXT = "#c9a86a"
NARROW_WIDTH = 124
SHORT_LABELS_WIDTH = 108
ROWS_AROUND_ROOM = 10
PREPARE_DELAY = 0.1
OVERLAY_MIN_WIDTH = 82
OVERLAY_MIN_HEIGHT = 24
OVERLAY_MAX_WIDTH = 100
OVERLAY_MAX_HEIGHT = 30
OVERLAY_EDGE_GUTTER = 4
OVERLAY_VERTICAL_GUTTER = 2
OVERLAY_MIN_IMAGE_HEIGHT = 11
OVERLAY_MAX_IMAGE_HEIGHT = 16
OVERLAY_MIN_LANDSCAPE_IMAGE_WIDTH = 58
OVERLAY_MAX_LANDSCAPE_IMAGE_WIDTH = 74


class ScoundrelApp(App[None]):
    CSS = """
    Screen {
        layers: base overlay;
        background: __DUNGEON_BLACK__;
        color: __PARCHMENT_TEXT__;
    }

    #shell {
        layer: base;
        margin: 0 __SHELL_HORIZONTAL_MARGIN__;
        padding: 1 0;
        layout: vertical;
    }

    .-narrow #shell {
        margin: 0 1;
    }

    #overlay-host {
        layer: overlay;
        width: 100%;
        height: 100%;
        align: center middle;
    }

    #overlay {
        width: __OVERLAY_MIN_WIDTH__;
        height: __OVERLAY_MIN_HEIGHT__;
    }

    #main {
        height: 1fr;
        layout: vertical;
    }

    #status {
        height: 3;
        width: 1fr;
    }

    #room {
        height: 1fr;
        width: 1fr;
    }

    #message {
        height: 2;
        width: 1fr;
    }

    #footer {
        height: 3;
        width: 1fr;
    }
    """.replace("__SHELL_HORIZONTAL_MARGIN__", str(SHELL_HORIZONTAL_MARGIN)).replace(
        "__DUNGEON_BLACK__", DUNGEON_BLACK
    ).replace("__PARCHMENT_TEXT__", PARCHMENT_TEXT).replace(
        "__OVERLAY_MIN_WIDTH__", str(OVERLAY_MIN_WIDTH)
    ).replace("__OVERLAY_MIN_HEIGHT__", str(OVERLAY_MIN_HEIGHT))

    HORIZONTAL_BREAKPOINTS = [(0, "-narrow"), (NARROW_WIDTH, "-wide")]

    BINDINGS = [
        Binding("1", "take(0)", "Slot 1"),
        Binding("2", "take(1)", "Slot 2"),
        Binding("3", "take(2)", "Slot 3"),
        Binding("4", "take(3)", "Slot 4"),
        Binding("left", "move(-1)", "Left"),
        Binding("right", "move(1)", "Right"),
        Binding("enter", "take_selected", "Take"),
        Binding("w", "weapon", "Weapon"),
        Binding("b", "barehanded", "Bare"),
        Binding("a", "avoid", "Avoid"),
        Binding("p", "toggle_pixel_art", "Pixel Art"),
        Binding("n", "new_game", "New"),
        Binding("q", "request_quit", "Quit"),
    ]

    state: reactive[GameState] = reactive(GameState.fresh, recompose=False)
    pixel_art: reactive[bool] = reactive(False, recompose=False)
    overlay: reactive[str | None] = reactive("welcome", recompose=False)

    def __init__(self) -> None:
        super().__init__()
        self.welcome_message = random.choice(WELCOME_MESSAGES)
        self.overlay_images: dict[str, Path] = {}
        self.overlay_flavors: dict[str, str] = {}
        self.prepare_timer: Timer | None = None
        self.set_overlay("welcome")

    def compose(self) -> ComposeResult:
        with Container(id="shell"):
            with Vertical(id="main"):
                yield Static(id="status")
                yield Static(id="room")
                yield Static(id="message")
                yield Static(id="footer")
        with Container(id="overlay-host"):
            yield Static(id="overlay")

    def on_mount(self) -> None:
        self.refresh_board()
        self.call_after_refresh(self.refresh_board)
        self.set_timer(0.05, self.refresh_board)
        # Get the first room ready behind the welcome screen, once that is visible.
        self.set_timer(0.1, self.draw_board)

    def on_resize(self, event: events.Resize) -> None:
        self.refresh_board()
        self.call_after_refresh(self.refresh_board)

    def action_toggle_pixel_art(self) -> None:
        self.state.confirm_new_game = False
        self.state.confirm_quit = False
        self.pixel_art = not self.pixel_art
        mode = "pixel" if self.pixel_art else "portrait"
        self.state.log.append(f"Artwork switched to {mode} mode.")
        self.refresh_board()

    def action_new_game(self) -> None:
        if self.state.game_over or self.overlay == "welcome" or self.state.confirm_new_game:
            self.state = GameState.fresh()
            self.set_overlay(None)
        else:
            self.state.confirm_new_game = True
            self.state.confirm_quit = False
        self.refresh_board()

    def action_move(self, delta: int) -> None:
        if self.overlay:
            return
        self.state.confirm_new_game = False
        self.state.confirm_quit = False
        cards = self.state.room
        index = self.state.selected_slot
        for _ in range(4):
            index = (index + delta) % 4
            if cards[index] is not None:
                self.state.selected_slot = index
                break
        self.refresh_board()

    def action_take_selected(self) -> None:
        if self.overlay == "welcome":
            self.set_overlay(None)
            self.refresh_board()
            return
        if self.overlay:
            return
        self.action_take(self.state.selected_slot)

    def action_take(self, slot: int) -> None:
        if self.overlay == "welcome":
            self.set_overlay(None)
            self.refresh_board()
            return
        if self.overlay:
            return
        self.state.take_slot(slot)
        self.refresh_board()

    def action_weapon(self) -> None:
        if self.overlay:
            return
        self.state.confirm_new_game = False
        self.state.confirm_quit = False
        selected = self.state.selected_slot
        card = self.state.room[selected]
        if card and card.kind == "Monster" and self.state.can_use_weapon(card):
            self.state.resolve_slot(selected, use_weapon=True)
        else:
            self.state.log.append("Select a monster your weapon can fight.")
        self.refresh_board()

    def action_barehanded(self) -> None:
        if self.overlay:
            return
        self.state.confirm_new_game = False
        self.state.confirm_quit = False
        selected = self.state.selected_slot
        card = self.state.room[selected]
        if card and card.kind == "Monster":
            self.state.resolve_slot(selected, use_weapon=False)
        else:
            self.state.log.append("Select a monster to fight barehanded.")
        self.refresh_board()

    def action_avoid(self) -> None:
        if self.overlay:
            return
        if not self.state.avoid_room():
            self.state.log.append("You cannot avoid this room right now.")
        self.refresh_board()

    def action_request_quit(self) -> None:
        self.request_quit()

    def request_quit(self) -> None:
        if self.overlay == "welcome":
            self.exit()
            return
        if self.state.game_over:
            self.exit()
            return
        if self.state.confirm_quit:
            self.exit()
            return
        self.set_overlay(None)
        self.state.confirm_new_game = False
        self.state.confirm_quit = True
        self.refresh_board()

    def refresh_board(self) -> None:
        if self.state.game_over:
            self.stop_preparing()
            self.set_overlay("win" if self.state.won else "death")
        # An overlay covers the whole screen, so nothing of the board can be seen behind it.
        if not self.overlay:
            self.draw_board()
        self.refresh_overlay()

    def draw_board(self) -> None:
        self.query_one("#status", Static).update(self.render_status())
        self.query_one("#room", Static).update(self.render_room())
        self.query_one("#message", Static).update(self.render_message())
        self.query_one("#footer", Static).update(self.render_footer())
        # Wait for a short pause, so that resizing the window does not prepare every size on the way.
        self.stop_preparing()
        self.prepare_timer = self.set_timer(PREPARE_DELAY, self.prepare_next_room)

    def stop_preparing(self) -> None:
        if self.prepare_timer:
            self.prepare_timer.stop()
        self.workers.cancel_group(self, "prepare")

    def prepare_next_room(self) -> None:
        """Make the pictures of the next cards in the background, so that a new room appears at once."""
        _, _, width, height = self.card_dimensions()
        cards = [(card, asset_for(card, pixel=self.pixel_art)) for card in self.state.dungeon[:4]]

        def prepare() -> None:
            worker = get_current_worker()
            for card, path in cards:
                if worker.is_cancelled:
                    return
                picture = card_picture(card, path, width, height)
                if isinstance(picture, StoredKittyImage):
                    picture.prepare()

        self.run_worker(prepare, group="prepare", thread=True, exit_on_error=False)

    def refresh_overlay(self) -> None:
        host = self.query_one("#overlay-host", Container)
        overlay = self.query_one("#overlay", Static)
        if not self.overlay:
            host.display = False
            overlay.update("")
            return
        host.display = True
        overlay_width, overlay_height = self.overlay_dimensions()
        overlay.styles.width = overlay_width
        overlay.styles.height = overlay_height
        overlay.update(self.render_overlay(self.overlay))

    def render_overlay(self, kind: str) -> RenderableType:
        title, kicker, message, metric, border, title_style = self.overlay_copy(kind)
        image = self.overlay_image(kind)
        image_width, image_height = self.overlay_image_size(image)
        footer: list[RenderableType] = [Align.center(Text(message, style=PARCHMENT_MUTED, justify="center")), Text("")]
        if metric:
            footer.append(Align.center(Text(metric, style=f"bold {EMBER_GOLD}", justify="center")))
            footer.append(Text(""))
        footer.append(Align.center(self.overlay_action_text(kind)))

        body = Group(
            Text(""),
            *self.overlay_heading(kicker),
            Align.center(Text(title, style=title_style)),
            Text(""),
            Align.center(
                card_image(image if image.exists() else None, width=image_width, height=image_height),
                vertical="middle",
                width=image_width,
                height=image_height,
            ),
            Text(""),
            *footer,
            Text(""),
        )
        return Panel(body, border_style=border, box=box.SQUARE)

    def overlay_heading(self, kicker: str) -> list[RenderableType]:
        if not kicker:
            return []
        return [Align.center(Text(kicker, style=ASH_LABEL))]

    def overlay_action_text(self, kind: str) -> Text:
        key, action = ("[Enter]", "begin") if kind == "welcome" else ("[N]", "new run")
        return Text.assemble(
            (key, COPPER_LABEL),
            (f" {action}   ", QUIET_TEXT),
            ("[Q]", COPPER_LABEL),
            (" quit", QUIET_TEXT),
            no_wrap=True,
            overflow="ellipsis",
        )

    def overlay_dimensions(self) -> tuple[int, int]:
        width = min(OVERLAY_MAX_WIDTH, max(OVERLAY_MIN_WIDTH, self.size.width - OVERLAY_EDGE_GUTTER))
        height = min(OVERLAY_MAX_HEIGHT, max(OVERLAY_MIN_HEIGHT, self.size.height - OVERLAY_VERTICAL_GUTTER))
        return min(width, self.size.width), height

    def overlay_copy(self, kind: str) -> tuple[str, str, str, str, str, str]:
        if kind == "welcome":
            return (
                "WELCOME TO THE DUNGEON",
                "Scoundrel",
                self.welcome_message,
                "",
                BRASS_BORDER,
                f"bold {PARCHMENT_BRIGHT}",
            )
        if kind == "win":
            return (
                "YOU WIN",
                "",
                f"The Orb is yours. {self.win_flavor_text()}",
                f"SCORE {self.state.score}",
                POTION_GREEN,
                f"bold {WIN_GREEN}",
            )
        return (
            "YOU DIED",
            "",
            "The dungeon keeps its debt. Remaining monsters are counted against you.",
            f"FINAL SCORE {self.state.score}",
            MONSTER_RED,
            f"bold {MONSTER_RED}",
        )

    def set_overlay(self, kind: str | None) -> None:
        if kind and kind != self.overlay:
            self.overlay_images[kind] = self.random_story_image(kind)
            self.overlay_flavors.pop(kind, None)
        self.overlay = kind

    def overlay_image(self, kind: str) -> Path:
        if kind not in self.overlay_images:
            self.overlay_images[kind] = self.random_story_image(kind)
        return self.overlay_images[kind]

    def random_story_image(self, kind: str) -> Path:
        pool = {
            "welcome": ENTRY_STORY_IMAGES,
            "death": DEATH_STORY_IMAGES,
            "win": WIN_STORY_IMAGES,
        }.get(kind, ())
        if pool:
            return random.choice(pool)
        return STORY_IMAGES[kind]

    def win_flavor_text(self) -> str:
        if "win" not in self.overlay_flavors:
            image = self.overlay_image("win")
            pool = WIN_FLAVOR_TEXTS.get(image.stem, DEFAULT_WIN_FLAVOR_TEXTS)
            self.overlay_flavors["win"] = random.choice(pool)
        return self.overlay_flavors["win"]

    def overlay_image_size(self, image: Path) -> tuple[int, int]:
        overlay_width, overlay_height = self.overlay_dimensions()
        image_height = min(
            OVERLAY_MAX_IMAGE_HEIGHT,
            max(OVERLAY_MIN_IMAGE_HEIGHT, overlay_height - 14),
        )
        landscape_width = min(
            OVERLAY_MAX_LANDSCAPE_IMAGE_WIDTH,
            max(OVERLAY_MIN_LANDSCAPE_IMAGE_WIDTH, overlay_width - 26),
        )
        try:
            with Image.open(image) as loaded:
                width, height = loaded.size
        except OSError:
            return landscape_width, image_height
        if height > width:
            return round(image_height * 1.6), image_height
        return landscape_width, image_height

    def render_status(self) -> RenderableType:
        short = self.size.width < SHORT_LABELS_WIDTH
        table = Table.grid(expand=False, padding=(0, 2 if short else 6))
        for _ in range(4):
            table.add_column(no_wrap=True)
        weapon = self.state.weapon.title if self.state.weapon else "Bare hands"
        condition = self.weapon_condition()
        remaining = len(self.state.dungeon) + sum(card is not None for card in self.state.room)
        table.add_row(
            self.status_section("Health", self.health_status_value()),
            self.weapon_status_section(weapon, condition, short=short),
            self.status_section("Elite kills", self.strong_kills_status_value()),
            self.status_section("Cards" if short else "Remaining cards", self.status_value(str(remaining), "#d8cdb9")),
        )
        return Align.center(table, vertical="middle")

    def status_section(self, label: str, value: RenderableType) -> RenderableType:
        table = Table.grid(expand=False)
        table.add_column(no_wrap=True)
        table.add_row(self.status_label(label))
        table.add_row(value)
        return table

    def weapon_status_section(self, weapon: str, condition: str, *, short: bool) -> RenderableType:
        table = Table.grid(expand=False, padding=(0, 1))
        for _ in range(2):
            table.add_column(no_wrap=True)
        table.add_row(
            self.status_label("Weapon" if short else "Equipped weapon"),
            self.status_label("Condition" if short else "Weapon condition"),
        )
        table.add_row(
            self.weapon_status_value(weapon),
            self.status_value(condition, "#d8cdb9"),
        )
        return table

    def health_status_value(self) -> Text:
        health = max(0, self.state.health)
        return Text.assemble(
            (f"{health:>2}/{MAX_HEALTH} ", f"bold {self.health_style(health)}"),
            self.health_bar(health),
            no_wrap=True,
            overflow="ellipsis",
        )

    def status_label(self, label: str) -> Text:
        return Text(label, style=f"bold {ASH_LABEL}", no_wrap=True, overflow="ellipsis")

    def status_value(self, value: str, value_style: str) -> Text:
        return Text(value, style=f"bold {value_style}", no_wrap=True, overflow="ellipsis")

    def strong_kills_status_value(self) -> RenderableType:
        slain = self.strong_monsters_killed()
        table = Table.grid(expand=False)
        table.add_column(no_wrap=True)
        table.add_row(self.strong_kill_row(slain, suit=Suit.CLUBS))
        table.add_row(self.strong_kill_row(slain, suit=Suit.SPADES))
        return table

    def strong_kill_row(self, slain: list[Card], *, suit: Suit) -> Text:
        symbols: list[tuple[str, str]] = []
        slain_values = {card.value for card in slain if card.suit == suit}
        for value in (14, 13, 12, 11):
            card = Card(suit, value)
            style = f"strike bold {DAMAGE_AMBER}" if value in slain_values else f"bold {INACTIVE_MARK}"
            symbols.append((self.elite_kill_symbol(card), style))
        symbols.append((" ", INACTIVE_MARK))
        return Text.assemble(*symbols, no_wrap=True, overflow="ellipsis")

    def elite_kill_symbol(self, card: Card) -> str:
        suit_glyphs = {
            Suit.CLUBS: "♧",
            Suit.SPADES: "♤",
        }
        return f"{card.rank}{suit_glyphs[card.suit]}"

    def strong_monsters_killed(self) -> list[Card]:
        killed = [
            card
            for card in [*self.state.discard, *self.state.weapon_stack]
            if card.kind == "Monster" and card.value in (14, 13, 12, 11)
        ]
        return sorted(killed, key=lambda card: (-card.value, card.suit.value))

    def weapon_status_value(self, weapon: str) -> RenderableType:
        table = Table.grid(expand=False, padding=(0, 1))
        table.add_column(width=3)
        table.add_column(no_wrap=True)
        table.add_row(
            card_image(self.equipped_weapon_image(), width=3, height=1, content_scale=1.0),
            self.status_value(weapon, "#d8cdb9"),
        )
        return table

    def equipped_weapon_image(self) -> Path | None:
        if self.state.weapon:
            return asset_for(self.state.weapon, pixel=False)
        return BARE_HANDS_IMAGE

    def weapon_condition(self) -> str:
        weapon = self.state.weapon
        if weapon is None:
            return "unarmed"
        if not self.state.weapon_stack:
            return "any monster"
        allowed = self.state.weapon_stack[-1].value - 1
        if allowed < 2:
            return "broken"
        return f"next ≤ {allowed}"

    def health_style(self, health: int) -> str:
        if health > 10:
            return POTION_GREEN
        if health > 5:
            return "#f8b65a"
        return f"bold {MONSTER_RED}"

    def health_bar(self, health: int) -> Text:
        current = max(0, min(MAX_HEALTH, health))
        default_target, bare_target, potion_target = self.health_preview_targets()
        bar = Text()
        for index in range(1, MAX_HEALTH + 1):
            if potion_target is not None and current < index <= potion_target:
                bar.append("▌", style=f"bold {POTION_PREVIEW_GREEN}")
            elif index <= current:
                if bare_target is not None and index == bare_target + 1:
                    bar.append("▏", style=f"bold {PARCHMENT_BRIGHT}")
                elif default_target is not None and index > default_target:
                    bar.append("▌", style=f"bold {DANGER_ORANGE}")
                else:
                    bar.append("█", style=self.health_style(current))
            else:
                bar.append("░", style="#3a3129")
        return bar

    def health_preview_targets(self) -> tuple[int | None, int | None, int | None]:
        card = self.state.room[self.state.selected_slot]
        if not card or self.state.game_over:
            return None, None, None
        if card.kind == "Potion":
            if self.state.used_potion:
                return None, None, None
            return None, None, min(MAX_HEALTH, self.state.health + card.value)
        if card.kind == "Monster" and self.state.can_use_weapon(card) and self.state.weapon:
            damage = self.default_card_damage(card)
            return max(0, self.state.health - damage), max(0, self.state.health - card.value), None
        if card.kind == "Monster":
            return max(0, self.state.health - card.value), None, None
        return None, None, None

    def render_room(self) -> RenderableType:
        card_width, _, _, _ = self.card_dimensions()
        table = Table.grid(expand=False, padding=(0, 1))
        for _ in range(4):
            table.add_column(width=min(card_width + 4, self.widest_card()))
        cells = [self.card_cell(index, card) for index, card in enumerate(self.state.room)]
        table.add_row(*cells)
        return Align.center(table, vertical="middle")

    def card_cell(self, index: int, card: Card | None) -> RenderableType:
        selected = index == self.state.selected_slot and card is not None
        return self.card_panel(index, card, selected=selected)

    def card_dimensions(self) -> tuple[int, int, int, int]:
        # Taken from the window: while it is being resized, the room widget still has its old size.
        room_width, room_height = self.shell_width(), self.size.height - ROWS_AROUND_ROOM
        card_width = max(25, (room_width - 28) // 4)
        card_height = min(max(24, room_height - 2), room_height)

        # Border, label and action text always stay visible; the picture gives way.
        widest = self.widest_card()
        image_width = max(1, min(max(15, card_width - 8), widest - 4))
        image_height = max(1, min(max(10, card_height - 12), card_height - 4))
        return min(card_width, widest), card_height, image_width, image_height

    def shell_width(self) -> int:
        margin = 1 if self.size.width < NARROW_WIDTH else SHELL_HORIZONTAL_MARGIN
        return self.size.width - margin * 2

    def widest_card(self) -> int:
        return (self.shell_width() - 3) // 4

    def card_panel(self, index: int, card: Card | None, *, selected: bool = False) -> RenderableType:
        card_width, card_height, image_width, image_height = self.card_dimensions()
        if card is None:
            body = self.fixed_card_body(
                [
                    card_spacer(image_width, image_height),
                    Align.center(Text("empty", style=DEAD_CELL)),
                ],
                card_width,
                card_height,
            )
            return Panel(
                body,
                title=f" {index + 1} ",
                subtitle=" ",
                border_style=EMPTY_BORDER,
                box=box.SQUARE,
                width=card_width,
                height=card_height,
                expand=True,
            )
        path = asset_for(card, pixel=self.pixel_art)
        label = Text.assemble(
            (card.title, f"bold {self.kind_color(card)}"),
            ("  ", CARD_META),
            (card.kind.upper(), CARD_META),
        )
        parts: list[RenderableType] = [
            label,
        ]
        parts.extend(
            [
                card_art(card, path, width=image_width, height=image_height),
                Align.center(self.card_action_text(card)),
            ]
        )
        body = self.fixed_card_body(parts, card_width, card_height)
        border = self.selection_border_style(card) if selected else self.card_border_style(card)
        title = f" {index + 1} {'◆' if selected else ' '} "
        return Panel(
            body,
            title=title,
            subtitle=self.slot_hint(card, selected=selected),
            border_style=border,
            box=box.SQUARE,
            width=card_width,
            height=card_height,
            expand=True,
        )

    def card_border_style(self, card: Card) -> str:
        if card.kind == "Monster":
            return self.monster_damage_style(card)
        return self.kind_color(card)

    def selection_border_style(self, card: Card | None) -> str:
        if card and self.card_is_lethal(card):
            return f"bold {LETHAL_RED}"
        return f"bold {PARCHMENT_BRIGHT}"

    def monster_damage_style(self, card: Card) -> str:
        damage = self.default_card_damage(card)
        if damage <= 0:
            return POTION_GREEN
        if damage >= self.state.health:
            return f"bold {LETHAL_RED}"
        health = max(1, self.state.health)
        ratio = damage / health
        if ratio >= 0.5:
            return DANGER_ORANGE
        if ratio >= 0.25:
            return DAMAGE_AMBER
        return BRASS_BORDER

    def default_card_damage(self, card: Card) -> int:
        if card.kind != "Monster":
            return 0
        if self.state.can_use_weapon(card) and self.state.weapon:
            return max(0, card.value - self.state.weapon.value)
        return card.value

    def card_is_lethal(self, card: Card) -> bool:
        return card.kind == "Monster" and self.default_card_damage(card) >= self.state.health

    def card_action_text(self, card: Card) -> Text:
        if card.kind == "Potion":
            if self.state.used_potion:
                label = "SPENT  one potion per room"
                if len(label) > self.card_dimensions()[0] - 4:
                    label = "SPENT  1/room"
                return Text(label, style=ACTION_TEXT, no_wrap=True, overflow="ellipsis")
            healed = min(MAX_HEALTH - self.state.health, card.value)
            return Text.assemble(
                ("HEAL ", f"bold {POTION_GREEN}"),
                (f"+{healed}", f"bold {POTION_GREEN}"),
                (f" / {card.value}", CARD_META),
                no_wrap=True,
                overflow="ellipsis",
            )
        if card.kind == "Weapon":
            return Text.assemble(
                ("EQUIP ", f"bold {WEAPON_BLUE}"),
                (str(card.value), f"bold {WEAPON_FOCUS_BLUE}"),
                no_wrap=True,
                overflow="ellipsis",
            )
        style = f"bold {self.monster_damage_style(card)}"
        return Text.assemble(
            ("DMG ", style),
            (str(self.default_card_damage(card)), style),
            ("  weapon" if self.state.can_use_weapon(card) else "  bare", CARD_META),
            no_wrap=True,
            overflow="ellipsis",
        )

    def fixed_card_body(self, parts: list[RenderableType], card_width: int, card_height: int) -> RenderableType:
        return Align.center(
            Group(*parts),
            vertical="middle",
            width=card_width - 2,
            height=card_height - 2,
        )

    def kind_color(self, card: Card) -> str:
        if card.kind == "Monster":
            return MONSTER_RED
        if card.kind == "Weapon":
            return WEAPON_BLUE
        return POTION_GREEN

    def slot_hint(self, card: Card, *, selected: bool = False) -> str:
        if selected and self.card_is_lethal(card):
            return "LETHAL"
        if card.kind == "Monster":
            if self.state.can_use_weapon(card):
                return "W/B"
            return "bare"
        return "take"

    def render_message(self) -> RenderableType:
        warning = self.selected_warning()
        if self.state.confirm_new_game:
            text = Text("Press N again to abandon this run and start a new game.", style=f"bold {CONFIRM_TEXT}")
        elif self.state.confirm_quit:
            text = Text("Press Q again to quit.", style=f"bold {CONFIRM_TEXT}")
        elif self.state.game_over:
            result = "Escaped" if self.state.won else "Fell in the dungeon"
            text = Text(f"{result}. Score {self.state.score}.", style=CONFIRM_TEXT)
        elif warning:
            text = Text(warning, style=f"bold {WARNING_RED}")
        elif self.state.log:
            text = Text(self.state.log[-1], style=f"bold {ASH_LOG}")
        else:
            text = Text("")
        return Align.center(text, vertical="middle")

    def render_footer(self) -> RenderableType:
        art = "pixel" if self.pixel_art else "portrait"
        avoid = "open" if self.state.can_avoid else "locked"
        shortcuts = Text.assemble(
            ("[1-4]", COPPER_LABEL),
            (" take   ", QUIET_TEXT),
            ("[←/→]", COPPER_LABEL),
            (" select   ", QUIET_TEXT),
            ("[Enter]", COPPER_LABEL),
            (" take   ", QUIET_TEXT),
            ("[A]", COPPER_LABEL),
            (f" avoid:{avoid}   ", QUIET_TEXT),
            ("[W/B]", COPPER_LABEL),
            (" weapon/bare   ", QUIET_TEXT),
            ("[P]", COPPER_LABEL),
            (f" {art}   ", QUIET_TEXT),
            ("[N]", COPPER_LABEL),
            (" new   ", QUIET_TEXT),
            ("[Q]", COPPER_LABEL),
            (" quit", QUIET_TEXT),
        )
        return Align.center(shortcuts, vertical="middle")

    def selected_warning(self) -> str:
        card = self.state.room[self.state.selected_slot]
        if not card or card.kind != "Monster":
            return ""
        default_uses_weapon = self.state.can_use_weapon(card)
        damage = self.default_card_damage(card)
        if damage >= self.state.health:
            method = "with weapon" if default_uses_weapon else "barehanded"
            return f"LETHAL {card.title}: {damage} damage {method}."
        if default_uses_weapon and card.value >= self.state.health:
            return f"BAREHAND LETHAL {card.title}: {card.value} damage."
        return ""


def main() -> None:
    trim_art_cache()
    ScoundrelApp().run()


if __name__ == "__main__":
    main()
