"""The Weather Channel Desktop - a Win32/Windows XP era look-alike client.

Standard-library Tkinter only: no third-party UI dependency, native widgets,
GIF icons. Data comes from :mod:`weather_scraper`.

Run::

    python weather_desktop.py
"""

from __future__ import annotations

import json
import logging
import queue
import sys
import threading
import tkinter as tk
from datetime import datetime
from tkinter import messagebox

import paths
import weather_icons
from weather_scraper import (
    STATUS_CRITICAL,
    CurrentConditions,
    DailyEntry,
    HourlyEntry,
    Location,
    WeatherChannelClient,
    WeatherError,
    format_speed,
    format_temp,
    load_config,
)

LOGGER = logging.getLogger("weather_desktop")

SETTINGS_PATH = paths.SETTINGS_PATH

# --- Windows XP / 2008 weather.com palette -------------------------------- #
BG_DESKTOP = "#D6E3F7"
BG_HEADER = "#EAF3FC"
BG_SIDEBAR = "#F2F7FD"
BG_CONTENT = "#FFFFFF"
BG_PANEL = "#F2F7FD"
BG_BUTTON = "#E8F2FC"
BG_ROW_ALT = "#F7FAFE"
NAVY = "#0A3D7A"
BLUE_LINK = "#0B4DA2"
INK = "#111111"
INK_SOFT = "#555555"
INK_LABEL = "#555555"
BORDER = "#8FB0D2"
TABLE_LINE = "#C9D9EA"
HEADER_LINE = "#A8C4E0"

FONT_UI = ("Arial", 9)
FONT_UI_BOLD = ("Arial", 9, "bold")
FONT_SMALL = ("Arial", 8)
FONT_SMALL_BOLD = ("Arial", 8, "bold")
FONT_LINK = ("Arial", 8, "underline")
FONT_TITLE = ("Arial", 10, "bold")
FONT_SECTION = ("Arial", 12, "bold")
FONT_TEMP = ("Arial", 42, "bold")
FONT_TEMP_SMALL = ("Arial", 20, "bold")
FONT_LOCATION = ("Arial", 16, "bold")

MAIN_ITEMS = (
    ("Home", "weather"),
    ("Extended Forecasts", "daily"),
    ("Weather Maps", "maps"),
    ("Local Traffic", "traffic"),
    ("Weather News", "news"),
    ("Travel", "travel"),
    ("Outdoor Living", "outdoor"),
    ("Green Living Tips", "green"),
    ("Just For Fun", "fun"),
    ("Downloads", "downloads"),
    ("Major League Baseball", "baseball"),
)
UTILITY_ITEMS = (("Settings", "settings"), ("Update Weather", "update"))
SIDEBAR_ITEMS = MAIN_ITEMS + UTILITY_ITEMS

UNIT_CELSIUS = "C"
UNIT_FAHRENHEIT = "F"


def _blend(first: str, second: str, amount: float) -> str:
    """Linear blend between two ``#RRGGBB`` colours."""
    amount = max(0.0, min(1.0, amount))
    a = tuple(int(first[i : i + 2], 16) for i in (1, 3, 5))
    b = tuple(int(second[i : i + 2], 16) for i in (1, 3, 5))
    return "#" + "".join(f"{round(x + (y - x) * amount):02x}" for x, y in zip(a, b))


def _vgradient(canvas: tk.Canvas, width: int, top: int, bottom: int, first: str, second: str, tag: str = "bg") -> None:
    steps = max(1, bottom - top)
    for offset in range(steps):
        colour = _blend(first, second, offset / max(1, steps - 1))
        canvas.create_line(0, top + offset, width, top + offset, fill=colour, tags=tag)


class NavButton(tk.Canvas):
    """A small XP-style toolbar button with a right-pointing arrow."""

    def __init__(
        self,
        parent: tk.Widget,
        text: str,
        command,
        *,
        width: int = 162,
        height: int = 22,
        flat: bool = False,
    ):
        super().__init__(parent, width=width, height=height, bg=BG_SIDEBAR, highlightthickness=0, bd=0, cursor="hand2")
        self._text = text
        self._command = command
        self._flat = flat
        self._selected = False
        self._hover = False
        self.bind("<Button-1>", lambda _event: self.invoke())
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<Configure>", lambda _event: self._draw())
        self._draw()

    def invoke(self):
        return self._command()

    def cget(self, key):
        if key == "text":
            return self._text
        return super().cget(key)

    def configure(self, **kwargs):
        if "text" in kwargs:
            self._text = kwargs.pop("text")
        kwargs.pop("relief", None)
        kwargs.pop("bg", None)
        if kwargs:
            super().configure(**kwargs)
        self._draw()

    def set_selected(self, selected: bool) -> None:
        if selected != self._selected:
            self._selected = selected
            self._draw()

    def _on_enter(self, _event=None) -> None:
        self._hover = True
        self._draw()

    def _on_leave(self, _event=None) -> None:
        self._hover = False
        self._draw()

    def _draw(self) -> None:
        self.delete("all")
        width = max(int(self.cget("width")), self.winfo_width())
        height = int(self.cget("height"))
        if self._flat:
            colour = NAVY if self._selected else BLUE_LINK
            self.create_text(8, height // 2, text=self._text, anchor="w", font=FONT_LINK, fill=colour)
            return
        if self._selected:
            fill, outline, text_colour = "#BFD8F0", "#2F6DA8", "#003366"
        elif self._hover:
            fill, outline, text_colour = "#DCEBF9", "#5B8FC4", NAVY
        else:
            fill, outline, text_colour = "#F4F9FE", "#9DBBD8", INK
        points = [
            (5, 1), (width - 5, 1), (width - 1, 5), (width - 1, height - 5),
            (width - 5, height - 1), (5, height - 1), (1, height - 5), (1, 5),
        ]
        self.create_polygon(points, smooth=True, splinesteps=12, fill=fill, outline=outline)
        self.create_line(6, 2, width - 6, 2, fill="#FFFFFF")
        self.create_line(6, height - 2, width - 6, height - 2, fill="#D3E2F0")
        self.create_text(10, height // 2, text=self._text, anchor="w", font=FONT_UI_BOLD, fill=text_colour)
        self.create_polygon(width - 15, height // 2 - 3, width - 8, height // 2, width - 15, height // 2 + 3, fill="#333333", outline="")



class ForecastTable(tk.Canvas):
    """The horizontally scrollable 12-hour forecast grid."""

    COL_W = 58
    HEADER_H = 40
    ICON_H = 54
    COND_H = 34
    TEMP_H = 40
    FEELS_H = 30
    PRECIP_H = 30
    WIND_H = 46
    BODY_H = HEADER_H + ICON_H + COND_H + TEMP_H + FEELS_H + PRECIP_H + WIND_H

    def __init__(self, parent: tk.Widget, app: WeatherChannelDesktop):
        super().__init__(parent, height=self.BODY_H, bg=BG_CONTENT, highlightthickness=0, bd=0)
        self.app = app
        self.entries: list[HourlyEntry] = []
        self.bind("<Configure>", lambda _event: self.redraw())
        self.bind("<Shift-MouseWheel>", self._on_wheel)
        self.bind("<Button-4>", lambda _event: self.xview_scroll(-2, "units"))
        self.bind("<Button-5>", lambda _event: self.xview_scroll(2, "units"))

    def _on_wheel(self, event) -> None:
        self.xview_scroll(-2 if event.delta > 0 else 2, "units")

    def set_entries(self, entries: list[HourlyEntry]) -> None:
        self.entries = entries
        self.redraw()

    def redraw(self) -> None:
        self.delete("all")
        width = max(self.winfo_width(), 1)
        height = max(self.winfo_height(), self.BODY_H)
        total_width = max(len(self.entries) * self.COL_W, width)
        self.configure(scrollregion=(0, 0, total_width, max(height, self.BODY_H)))

        _vgradient(self, total_width, self.HEADER_H, max(height, self.BODY_H), "#FFFFFF", "#EDF5FD")
        for y in range(self.HEADER_H):
            colour = _blend("#7FAADF", "#3F74B5", y / max(1, self.HEADER_H - 1))
            self.create_line(0, y, total_width, y, fill=colour)

        if not self.entries:
            self.create_text(width // 2, self.HEADER_H + 70, text="No hourly data loaded yet.", font=FONT_UI, fill=INK_SOFT)
            return

        for column in range(len(self.entries) + 1):
            x = column * self.COL_W
            self.create_line(x, 0, x, max(height, self.BODY_H), fill=TABLE_LINE)
        for y in (
            self.HEADER_H,
            self.HEADER_H + self.ICON_H,
            self.HEADER_H + self.ICON_H + self.COND_H,
            self.HEADER_H + self.ICON_H + self.COND_H + self.TEMP_H,
            self.HEADER_H + self.ICON_H + self.COND_H + self.TEMP_H + self.FEELS_H,
            self.HEADER_H + self.ICON_H + self.COND_H + self.TEMP_H + self.FEELS_H + self.PRECIP_H,
            self.BODY_H,
        ):
            self.create_line(0, y, total_width, y, fill=TABLE_LINE)

        feels_top = self.HEADER_H + self.ICON_H + self.COND_H + self.TEMP_H
        precip_top = feels_top + self.FEELS_H
        wind_top = precip_top + self.PRECIP_H
        for index, entry in enumerate(self.entries):
            x = index * self.COL_W + self.COL_W // 2
            self.create_text(x, self.HEADER_H // 2, text=entry.time_label, font=("Arial", 9, "bold"), fill="#FFFFFF")
            self.create_image(x, self.HEADER_H + self.ICON_H // 2, image=self.app._icon_for(entry.icon_code, entry.phrase))
            self.create_text(
                x,
                self.HEADER_H + self.ICON_H + self.COND_H // 2,
                text=entry.phrase or "--",
                width=self.COL_W - 8,
                justify="center",
                font=("Arial", 7, "bold"),
                fill=INK,
            )
            self.create_text(
                x,
                self.HEADER_H + self.ICON_H + self.COND_H + self.TEMP_H // 2,
                text=format_temp(entry.temperature_c, self.app.unit),
                font=("Arial", 15, "bold"),
                fill=INK,
            )
            self.create_text(x, feels_top + 8, text="Feels Like:", font=("Arial", 7, "bold"), fill="#1B4F9C")
            self.create_text(x, feels_top + 20, text=format_temp(entry.feels_like_c, self.app.unit), font=FONT_SMALL, fill=INK)
            self.create_text(x, precip_top + 8, text="Precip:", font=("Arial", 7, "bold"), fill="#1B4F9C")
            precip = f"{entry.precip_chance}%" if entry.precip_chance is not None else "--"
            self.create_text(x, precip_top + 20, text=precip, font=FONT_SMALL, fill=INK)
            self.create_text(x, wind_top + 8, text="Wind:", font=("Arial", 7, "bold"), fill="#1B4F9C")
            self.create_text(x, wind_top + 19, text=entry.wind_direction or "--", font=FONT_SMALL, fill=INK)
            self.create_text(x, wind_top + 30, text=format_speed(entry.wind_speed_kmh, self.app.unit), font=FONT_SMALL, fill=INK)


class DailyTable(tk.Canvas):
    """Seven-day forecast grid used by the Extended Forecasts view."""

    COL_W = 78
    HEADER_H = 30
    ICON_H = 46
    COND_H = 32
    TEMP_H = 38
    PRECIP_H = 26

    def __init__(self, parent: tk.Widget, app: WeatherChannelDesktop):
        super().__init__(parent, height=self.HEADER_H + self.ICON_H + self.COND_H + self.TEMP_H + self.PRECIP_H, bg=BG_CONTENT, highlightthickness=0, bd=0)
        self.app = app
        self.entries: list[DailyEntry] = []
        self.bind("<Configure>", lambda _event: self.redraw())

    def set_entries(self, entries: list[DailyEntry]) -> None:
        self.entries = entries
        self.redraw()

    def redraw(self) -> None:
        self.delete("all")
        width = max(self.winfo_width(), 1)
        total_width = max(len(self.entries) * self.COL_W, width)
        body_top = self.HEADER_H
        body_height = self.ICON_H + self.COND_H + self.TEMP_H + self.PRECIP_H
        self.configure(scrollregion=(0, 0, total_width, body_top + body_height))
        _vgradient(self, total_width, body_top, body_top + body_height, "#FFFFFF", "#EDF5FD")
        for y in range(self.HEADER_H):
            colour = _blend("#7FAADF", "#3F74B5", y / max(1, self.HEADER_H - 1))
            self.create_line(0, y, total_width, y, fill=colour)
        if not self.entries:
            self.create_text(width // 2, 80, text="No forecast data loaded yet.", font=FONT_UI, fill=INK_SOFT)
            return
        for column in range(len(self.entries) + 1):
            x = column * self.COL_W
            self.create_line(x, 0, x, body_top + body_height, fill=TABLE_LINE)
        for y in (
            body_top,
            body_top + self.ICON_H,
            body_top + self.ICON_H + self.COND_H,
            body_top + self.ICON_H + self.COND_H + self.TEMP_H,
            body_top + body_height,
        ):
            self.create_line(0, y, total_width, y, fill=TABLE_LINE)
        for index, entry in enumerate(self.entries):
            x = index * self.COL_W + self.COL_W // 2
            self.create_text(x, self.HEADER_H // 2, text=entry.day_label, font=("Arial", 9, "bold"), fill="#FFFFFF")
            self.create_image(x, body_top + self.ICON_H // 2, image=self.app._icon_for(entry.icon_code, entry.phrase))
            self.create_text(
                x,
                body_top + self.ICON_H + self.COND_H // 2,
                text=entry.phrase or "--",
                width=self.COL_W - 8,
                justify="center",
                font=("Arial", 7, "bold"),
                fill=INK,
            )
            highs = format_temp(entry.high_c, self.app.unit)
            lows = format_temp(entry.low_c, self.app.unit)
            temp_top = body_top + self.ICON_H + self.COND_H
            self.create_text(x, temp_top + 11, text=highs, font=("Arial", 10, "bold"), fill=INK)
            self.create_text(x, temp_top + 27, text=lows, font=("Arial", 8), fill=INK_SOFT)
            precip = f"Precip: {entry.precip_chance}%" if entry.precip_chance is not None else "Precip: --"
            self.create_text(
                x,
                body_top + self.ICON_H + self.COND_H + self.TEMP_H + self.PRECIP_H // 2,
                text=precip,
                font=FONT_SMALL,
                fill="#1B4F9C",
            )


class XPScrollbar(tk.Canvas):
    """Classic XP scrollbar for the forecast table."""

    def __init__(self, parent: tk.Widget, table: tk.Canvas):
        super().__init__(parent, height=16, bg="#F1F1F1", highlightthickness=1, highlightbackground="#A0A0A0", bd=0)
        self.table = table
        self.first = 0.0
        self.last = 1.0
        self._drag: tuple[int, float] | None = None
        self.bind("<Configure>", lambda _event: self._draw())
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<B1-Motion>", self._on_drag)

    def set(self, first, last) -> None:
        self.first, self.last = float(first), float(last)
        self._draw()

    def _draw(self) -> None:
        self.delete("all")
        width = max(self.winfo_width(), 40)
        height = 16
        for index, direction in enumerate((-1, 1)):
            x0 = 0 if index == 0 else width - 16
            tag = f"arrow{index}"
            self.create_rectangle(x0, 0, x0 + 16, height, fill="#F5F5F5", outline="#A0A0A0", tags=tag)
            self.create_line(x0 + 1, 1, x0 + 15, 1, fill="#FFFFFF", tags=tag)
            centre = x0 + 8
            if direction < 0:
                points = (centre + 3, 4, centre - 3, 8, centre + 3, 12)
            else:
                points = (centre - 3, 4, centre + 3, 8, centre - 3, 12)
            self.create_polygon(*points, fill="#333333", outline="", tags=tag)
            self.tag_bind(tag, "<Button-1>", lambda _event, step=direction: self.table.xview_scroll(step, "units"))
        self.create_rectangle(16, 0, width - 16, height, fill="#F1F1F1", outline="#A0A0A0")
        track = max(width - 32, 1)
        x0 = 16 + self.first * track
        x1 = 16 + self.last * track
        if x1 - x0 < 18:
            x1 = x0 + 18
        self.create_rectangle(x0, 1, x1, height - 1, fill="#CDE0F2", outline="#7A9CC0")
        self.create_line(x0 + 1, 2, x1 - 1, 2, fill="#FFFFFF")

    def _on_press(self, event) -> None:
        width = max(self.winfo_width(), 40)
        if event.x < 16:
            self.table.xview_scroll(-1, "units")
            return
        if event.x > width - 16:
            self.table.xview_scroll(1, "units")
            return
        track = max(width - 32, 1)
        x0 = 16 + self.first * track
        x1 = 16 + self.last * track
        if x0 <= event.x <= x1:
            self._drag = (event.x, self.first)
        elif event.x < x0:
            self.table.xview_scroll(-1, "pages")
        else:
            self.table.xview_scroll(1, "pages")

    def _on_drag(self, event) -> None:
        if self._drag is None:
            return
        width = max(self.winfo_width(), 40)
        start_x, start_first = self._drag
        track = max(width - 32, 1)
        self.table.xview_moveto(start_first + (event.x - start_x) / track)



class WeatherChannelDesktop:
    """Main window and controller."""

    def __init__(self, root: tk.Tk, client: WeatherChannelClient | None = None):
        self.root = root
        if client is None:
            paths.sync_user_config()
            client = WeatherChannelClient(config_path=paths.resolve_config_path())
        self.client = client
        self.settings = self._load_settings()
        self.unit = self.settings.get("unit", UNIT_CELSIUS)
        self.location: Location | None = Location.from_dict(self.settings["location"]) if self.settings.get("location") else None
        self.current: CurrentConditions | None = None
        self.hourly: list[HourlyEntry] = []
        self.daily: list[DailyEntry] = []
        self.icons: dict[str, tk.PhotoImage] = {}
        self.active_view = "weather"
        self._results: queue.Queue = queue.Queue()
        self._pending: list[tuple] = []
        self._busy = False

        self._build_window()
        self._load_icons()
        self._build_top_bar()
        self._build_body()
        self._build_status_bar()
        self.show_view("weather")

        self.root.after(200, self.refresh_weather)
        self.root.after(400, lambda: self.check_structure_async(notify=True))

    # ------------------------------------------------------------------ #
    # Window scaffolding
    # ------------------------------------------------------------------ #
    def _build_window(self) -> None:
        self.root.title("The Weather Channel Desktop")
        self.root.geometry("800x600")
        self.root.minsize(800, 600)
        self.root.configure(bg=BG_DESKTOP)
        try:
            self.root.tk.call("wm", "iconphoto", self.root._w, tk.PhotoImage(file=str(weather_icons.icon_path("mostly_sunny"))))
        except tk.TclError:  # pragma: no cover - cosmetic
            pass

    def _build_top_bar(self) -> None:
        header = tk.Canvas(self.root, height=94, bg=BG_HEADER, highlightthickness=0, bd=0)
        header.pack(fill="x", side="top")

        def paint(_event=None) -> None:
            header.delete("bg")
            width = max(header.winfo_width(), 800)
            _vgradient(header, width, 0, 93, "#F8FBFF", "#DCEBF9", tag="bg")
            header.create_line(0, 93, width, 93, fill=HEADER_LINE, tags="bg")
            header.tag_lower("bg")

        header.bind("<Configure>", paint)

        logo = tk.Canvas(header, width=74, height=58, bg="#0A4C9C", highlightthickness=1, highlightbackground="#06356C")
        logo.place(x=22, y=16)
        logo.create_oval(7, 7, 27, 27, fill="#FFFFFF", outline="")
        logo.create_oval(11, 11, 23, 23, fill="#F6A623", outline="")
        logo.create_text(8, 33, text="The Weather", anchor="nw", font=("Arial", 6, "bold"), fill="#FFFFFF")
        logo.create_text(8, 42, text="Channel Desktop", anchor="nw", font=("Arial", 6, "bold"), fill="#FFFFFF")
        logo.create_text(68, 4, text="®", anchor="ne", font=("Arial", 5), fill="#FFFFFF")

        location_row = tk.Frame(header, bg=BG_HEADER)
        location_row.place(x=196, y=12)
        self.lbl_location = tk.Label(
            location_row,
            text=self._location_heading(self.location) if self.location else "Select a location...",
            font=FONT_LOCATION,
            bg=BG_HEADER,
            fg=INK,
        )
        self.lbl_location.pack(side="left")
        self.btn_change = tk.Button(
            location_row,
            text="| Edit Location",
            font=("Arial", 9, "underline"),
            bg=BG_HEADER,
            fg=BLUE_LINK,
            bd=0,
            relief="flat",
            highlightthickness=0,
            activebackground=BG_HEADER,
            activeforeground=BLUE_LINK,
            cursor="hand2",
            command=self.open_location_manager,
        )
        self.btn_change.pack(side="left", padx=(4, 0), pady=(4, 0))

        self.btn_save = tk.Button(
            header,
            text="Click to save a location here  |  Edit Location",
            font=("Arial", 8, "underline"),
            bg=BG_HEADER,
            fg=BLUE_LINK,
            bd=0,
            relief="flat",
            highlightthickness=0,
            activebackground=BG_HEADER,
            activeforeground=BLUE_LINK,
            cursor="hand2",
            command=self.open_location_manager,
        )
        self.btn_save.place(x=196, y=46)

        self.lbl_clock = tk.Label(header, text="", font=("Arial", 9, "bold"), bg=BG_HEADER, fg=INK)
        self.lbl_clock.place(relx=1.0, x=-82, y=12, anchor="ne")

        self.lbl_updated = tk.Label(header, text="Updated: --", font=FONT_SMALL, bg=BG_HEADER, fg=INK_SOFT)
        self.lbl_updated.place(relx=1.0, x=-112, y=44, anchor="ne")
        self.lbl_unit = tk.Label(header, text=self._unit_label(), font=FONT_SMALL_BOLD, bg=BG_HEADER, fg=NAVY)
        self.lbl_unit.place(relx=1.0, x=-82, y=44, anchor="ne")

        controls = tk.Canvas(header, width=66, height=18, bg=BG_HEADER, highlightthickness=0)
        controls.place(relx=1.0, x=-8, y=10, anchor="ne")
        for index, (symbol, action) in enumerate((("–", self._minimize), ("□", self._toggle_max), ("×", self.root.destroy))):
            tag = f"control{index}"
            x = index * 22
            controls.create_rectangle(x, 0, x + 20, 17, fill="#3F74B5", outline="#1E4A7A", tags=tag)
            controls.create_text(x + 10, 8, text=symbol, fill="#FFFFFF", font=("Arial", 8, "bold"), tags=tag)
            controls.tag_bind(tag, "<Button-1>", lambda _event, callback=action: callback())

        self._tick_clock()
        self.root.after(100, paint)

    def _tick_clock(self) -> None:
        now = datetime.now()
        hour = now.strftime("%I").lstrip("0") or "12"
        self.lbl_clock.configure(text=f"{now.strftime('%B')} {now.day}, {now.year}, {hour}:{now.strftime('%M %p')}")
        self.root.after(30_000, self._tick_clock)

    def _minimize(self) -> None:
        self.root.iconify()

    def _toggle_max(self) -> None:
        try:
            self.root.state("zoomed" if self.root.state() != "zoomed" else "normal")
        except tk.TclError:  # pragma: no cover - no window manager
            self.root.geometry(f"{self.root.winfo_screenwidth()}x{self.root.winfo_screenheight()}+0+0")

    def _build_body(self) -> None:
        container = tk.Frame(self.root, bg=BG_DESKTOP)
        container.pack(fill="both", expand=True, padx=6, pady=(4, 0))

        self.sidebar = tk.Frame(container, bg=BG_SIDEBAR, width=176, highlightthickness=1, highlightbackground=BORDER)
        self.sidebar.pack(side="left", fill="y", padx=(0, 6))
        self.sidebar.pack_propagate(False)
        self._build_sidebar()

        self.content_area = tk.Frame(container, bg=BG_CONTENT, highlightthickness=1, highlightbackground=BORDER)
        self.content_area.pack(side="right", fill="both", expand=True)

    def _build_sidebar(self) -> None:
        self._nav_buttons: dict[str, NavButton] = {}
        for label, key in MAIN_ITEMS:
            button = NavButton(self.sidebar, label, lambda k=key: self.show_view(k), width=162, height=22)
            button.pack(fill="x", padx=5, pady=1)
            self._nav_buttons[key] = button
        tk.Frame(self.sidebar, bg="#B7CDE4", height=1).pack(fill="x", padx=10, pady=(8, 4))
        for label, key in UTILITY_ITEMS:
            button = NavButton(self.sidebar, label, lambda k=key: self.show_view(k), width=162, height=18, flat=True)
            button.pack(fill="x", padx=10)
            self._nav_buttons[key] = button
        tk.Frame(self.sidebar, bg=BG_SIDEBAR).pack(fill="both", expand=True)

    def _build_status_bar(self) -> None:
        bar = tk.Frame(self.root, bg=BG_HEADER, height=18, highlightthickness=1, highlightbackground=HEADER_LINE)
        bar.pack(fill="x", side="bottom")
        bar.pack_propagate(False)
        self.lbl_status = tk.Label(bar, text="Ready", font=FONT_SMALL, bg=BG_HEADER, fg=INK, anchor="w")
        self.lbl_status.pack(side="left", padx=8)
        self.lbl_watchdog = tk.Label(bar, text="--", font=FONT_SMALL_BOLD, bg=BG_HEADER, fg=INK_SOFT)
        self.lbl_watchdog.pack(side="right", padx=8)
        tk.Label(bar, text="weather.com", font=FONT_SMALL, bg=BG_HEADER, fg=INK_SOFT).pack(side="right", padx=8)

    # ------------------------------------------------------------------ #
    # Icons
    # ------------------------------------------------------------------ #
    def _load_icons(self) -> None:
        for category in weather_icons.ICON_CATEGORIES:
            path = weather_icons.icon_path(category)
            if path.exists():
                try:
                    self.icons[category] = tk.PhotoImage(file=str(path))
                except tk.TclError:  # pragma: no cover - corrupt file
                    LOGGER.warning("Could not load icon %s", path)
        self.icons.setdefault("unknown", tk.PhotoImage(width=32, height=32))

    def _icon_for(self, icon_code: int | None, phrase: str = "") -> tk.PhotoImage:
        category = weather_icons.category_for(icon_code, phrase)
        return self.icons.get(category) or self.icons["unknown"]

    # ------------------------------------------------------------------ #
    # Settings persistence
    # ------------------------------------------------------------------ #
    def _load_settings(self) -> dict:
        defaults = {
            "unit": UNIT_CELSIUS,
            "location": {
                "display_name": "New York, NY",
                "place_id": "USNY0996",
                "city": "New York",
                "admin_district": "NY",
                "country": "United States",
                "country_code": "US",
                "latitude": 40.7128,
                "longitude": -74.006,
            },
        }
        try:
            data = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return defaults
        return {**defaults, **data}

    def _save_settings(self) -> None:
        SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "unit": self.unit,
            "location": self.location.to_dict() if self.location else None,
        }
        SETTINGS_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    # ------------------------------------------------------------------ #
    # Threading helpers
    # ------------------------------------------------------------------ #
    def _run_async(self, work, on_done=None) -> None:
        """Run ``work`` in a worker thread, deliver its result to ``on_done``.

        Requests are serialised: a call made while another is in flight is
        queued rather than dropped.
        """
        if self._busy:
            self._pending.append((work, on_done))
            self._set_status("Queued...")
            return
        self._busy = True
        self._set_status("Contacting weather.com...")

        def runner() -> None:
            try:
                self._results.put((on_done, work(), None))
            except Exception as exc:  # noqa: BLE001 - surfaced to the UI
                self._results.put((on_done, None, exc))

        threading.Thread(target=runner, daemon=True).start()
        self.root.after(60, self._drain_results)

    def _drain_results(self) -> None:
        try:
            callback, result, error = self._results.get_nowait()
        except queue.Empty:
            self.root.after(60, self._drain_results)
            return
        self._busy = False
        if error is not None:
            self._set_status(f"Error: {error}")
            if not isinstance(error, WeatherError):
                LOGGER.error("Background task failed", exc_info=error)
        if callback is not None:
            callback(result, error)
        if self._pending:
            work, on_done = self._pending.pop(0)
            self._run_async(work, on_done)

    def _set_status(self, text: str) -> None:
        self.lbl_status.configure(text=text)

    # ------------------------------------------------------------------ #
    # Views
    # ------------------------------------------------------------------ #
    def _clear_content(self) -> None:
        for widget in self.content_area.winfo_children():
            widget.destroy()

    def _view_header(self, title: str) -> tk.Canvas:
        frame = tk.Frame(self.content_area, bg=BG_CONTENT)
        frame.pack(fill="x", padx=8, pady=(8, 0))
        canvas = tk.Canvas(frame, height=24, bg=BG_CONTENT, highlightthickness=1, highlightbackground="#2F5F9E", bd=0)
        canvas.pack(fill="x")

        def paint(_event=None) -> None:
            canvas.delete("bg")
            width = max(canvas.winfo_width(), 200)
            for y in range(24):
                colour = _blend("#6F9FD8", "#2F5F9E", y / 23)
                canvas.create_line(0, y, width, y, fill=colour, tags="bg")
            canvas.create_line(0, 0, width, 0, fill="#9CC0E8", tags="bg")
            canvas.tag_lower("bg")

        canvas.bind("<Configure>", paint)
        canvas.create_text(10, 12, text=title, anchor="w", font=FONT_TITLE, fill="#FFFFFF")
        paint()
        return canvas

    def _build_links_row(self, parent: tk.Widget) -> tk.Frame:
        row = tk.Frame(parent, bg=BG_CONTENT)
        links = (
            ("10-Day Forecast", lambda: self.show_view("daily")),
            ("Live Traffic Forecast", lambda: self.show_view("traffic")),
            ("Back to Home", lambda: self.show_view("weather")),
            ("Print", lambda: self._set_status("Print is not available in this preview")),
        )
        for index, (text, command) in enumerate(links):
            if index:
                tk.Label(row, text="|", font=FONT_SMALL, bg=BG_CONTENT, fg="#888888").pack(side="left", padx=6)
            label = tk.Label(row, text=text, font=FONT_LINK, bg=BG_CONTENT, fg=BLUE_LINK, cursor="hand2")
            label.pack(side="left")
            label.bind("<Button-1>", lambda _event, callback=command: callback())
        return row

    def show_view(self, key: str) -> None:
        if key == "update":
            self.update_weather()
            return
        self.active_view = key
        selected = "weather" if key == "hourly" else key
        for nav_key, button in self._nav_buttons.items():
            button.set_selected(nav_key == selected)
        renderers = {
            "weather": self.render_home,
            "hourly": self.render_home,
            "daily": self.render_daily,
            "maps": self.render_maps,
            "settings": self.render_settings,
            "current": self.render_current,
        }
        renderers.get(key, lambda: self.render_placeholder(key))()

    def update_weather(self) -> None:
        """Refresh the forecast and re-sync the selectors with the live site."""
        self.show_view("weather")
        self._set_status("Updating weather and page structure...")
        self.refresh_weather()
        self.check_structure_async(notify=False)

    def render_home(self) -> None:
        self._clear_content()
        self._view_header("12-Hour Forecast")
        table_frame = tk.Frame(self.content_area, bg=BG_CONTENT)
        table_frame.pack(fill="x", padx=8, pady=(4, 0))
        self.forecast_table = ForecastTable(table_frame, self)
        self.forecast_table.pack(fill="x")
        self.forecast_scrollbar = XPScrollbar(table_frame, self.forecast_table)
        self.forecast_scrollbar.pack(fill="x", pady=(2, 0))
        self.forecast_table.configure(xscrollcommand=self.forecast_scrollbar.set)
        self.forecast_table.set_entries(self.hourly)
        links = self._build_links_row(self.content_area)
        links.pack(anchor="center", pady=(8, 4))
        tk.Frame(self.content_area, bg=BG_CONTENT).pack(fill="both", expand=True)

    def render_daily(self) -> None:
        self._clear_content()
        self._view_header("Extended Forecasts")
        table_frame = tk.Frame(self.content_area, bg=BG_CONTENT)
        table_frame.pack(fill="x", padx=8, pady=(4, 0))
        self.daily_table = DailyTable(table_frame, self)
        self.daily_table.pack(fill="x")
        self.daily_table.set_entries(self.daily)
        links = self._build_links_row(self.content_area)
        links.pack(anchor="center", pady=(8, 4))
        tk.Frame(self.content_area, bg=BG_CONTENT).pack(fill="both", expand=True)

    def render_maps(self) -> None:
        self._clear_content()
        self._view_header("Weather Maps")
        body = tk.Frame(self.content_area, bg=BG_CONTENT)
        body.pack(fill="both", expand=True, padx=18, pady=16)
        tk.Label(body, text="Regional radar", font=FONT_SECTION, bg=BG_CONTENT, fg=NAVY).pack(anchor="w")
        tk.Label(
            body,
            text=(
                "The interactive map is provided by weather.com and is not\n"
                "embedded in this desktop client.\n\n"
                "Open in browser:  " + self._radar_url()
            ),
            font=FONT_UI,
            bg=BG_CONTENT,
            fg=INK_SOFT,
            justify="left",
        ).pack(anchor="w", pady=(8, 0))
        tk.Button(
            body,
            text="Copy radar URL",
            font=FONT_SMALL,
            bg="#E8F2FC",
            activebackground="#D6E6F7",
            relief="raised",
            bd=1,
            command=self._copy_radar_url,
        ).pack(anchor="w", pady=12)

    def render_placeholder(self, key: str) -> None:
        label = next((name for name, item_key in SIDEBAR_ITEMS if item_key == key), key.replace("_", " ").title())
        self._clear_content()
        self._view_header(label)
        body = tk.Frame(self.content_area, bg=BG_CONTENT)
        body.pack(fill="both", expand=True, padx=24, pady=30)
        tk.Label(body, text=label, font=("Arial", 18, "bold"), bg=BG_CONTENT, fg=NAVY).pack(anchor="w")
        tk.Label(
            body,
            text=(
                "This section is not available in the desktop client.\n"
                "Use weather.com for the full interactive experience."
            ),
            font=FONT_UI,
            bg=BG_CONTENT,
            fg=INK_SOFT,
            justify="left",
        ).pack(anchor="w", pady=(10, 0))

    def render_settings(self) -> None:
        self._clear_content()
        self._view_header("Settings")
        body = tk.Frame(self.content_area, bg=BG_CONTENT)
        body.pack(fill="both", expand=True, padx=18, pady=16)

        tk.Label(body, text="Temperature units", font=FONT_SECTION, bg=BG_CONTENT, fg=NAVY).pack(anchor="w")
        self.unit_var = tk.StringVar(value=self.unit)
        for value, label in ((UNIT_CELSIUS, "Celsius (°C)"), (UNIT_FAHRENHEIT, "Fahrenheit (°F)")):
            tk.Radiobutton(
                body,
                text=label,
                variable=self.unit_var,
                value=value,
                font=FONT_UI,
                bg=BG_CONTENT,
                activebackground=BG_CONTENT,
                command=self.apply_unit_change,
            ).pack(anchor="w", padx=12, pady=2)

        tk.Label(body, text="Data & maintenance", font=FONT_SECTION, bg=BG_CONTENT, fg=NAVY).pack(anchor="w", pady=(18, 0))
        for text, command in (
            ("Refresh weather now", self.refresh_weather),
            ("Re-sync page structure (auto-repair)", lambda: self.check_structure_async(notify=True)),
            ("Open log folder", self._open_log_folder),
        ):
            tk.Button(
                body,
                text=text,
                font=FONT_SMALL,
                bg="#E8F2FC",
                activebackground="#D6E6F7",
                relief="raised",
                bd=1,
                command=command,
            ).pack(anchor="w", padx=12, pady=2)

        tk.Label(
            body,
            text=f"Selector registry: {self.client.config_path}",
            font=FONT_SMALL,
            bg=BG_CONTENT,
            fg=INK_SOFT,
        ).pack(anchor="w", pady=(14, 0))
        self.lbl_settings_watchdog = tk.Label(body, text=self.lbl_watchdog.cget("text"), font=FONT_UI, bg=BG_CONTENT, fg=INK, justify="left")
        self.lbl_settings_watchdog.pack(anchor="w", pady=(6, 0))

    def render_current(self) -> None:
        self._clear_content()
        self._view_header("Current Conditions")
        panel = tk.Frame(self.content_area, bg=BG_CONTENT)
        panel.pack(fill="both", expand=True, padx=18, pady=16)
        icon_cell = tk.Frame(panel, bg=BG_CONTENT)
        icon_cell.grid(row=0, column=0, rowspan=2, sticky="n", padx=(0, 18))
        self.lbl_weather_icon = tk.Label(icon_cell, image=self.icons["unknown"], bg=BG_CONTENT)
        self.lbl_weather_icon.pack()
        self.lbl_condition = tk.Label(icon_cell, text="--", font=FONT_UI_BOLD, bg=BG_CONTENT, fg=INK_SOFT, wraplength=150, justify="center")
        self.lbl_condition.pack(pady=(6, 0))
        self.lbl_temp = tk.Label(panel, text="--", font=FONT_TEMP, bg=BG_CONTENT, fg=INK)
        self.lbl_temp.grid(row=0, column=1, sticky="sw")
        self.lbl_feels = tk.Label(panel, text="", font=FONT_UI, bg=BG_CONTENT, fg=INK_SOFT)
        self.lbl_feels.grid(row=1, column=1, sticky="nw", pady=(0, 12))
        self._render_details(panel, row=2)
        self._apply_current()

    def _render_details(self, parent: tk.Widget, row: int) -> None:
        frame = tk.LabelFrame(parent, text=" Details ", font=FONT_SMALL_BOLD, bg=BG_CONTENT, fg=NAVY, bd=2, relief="groove")
        frame.grid(row=row, column=0, columnspan=2, sticky="ew", pady=(10, 0), ipady=4)
        frame.columnconfigure(1, weight=1)
        self._detail_labels: dict[str, tk.Label] = {}
        rows = (
            ("humidity", "Humidity:"),
            ("wind", "Wind:"),
            ("uv", "UV Index:"),
            ("pressure", "Barometer:"),
            ("visibility", "Visibility:"),
            ("dew", "Dew Point:"),
            ("observed", "Observed:"),
        )
        for index, (key, label) in enumerate(rows):
            tk.Label(frame, text=label, font=FONT_UI_BOLD, bg=BG_CONTENT, fg=INK_SOFT, width=12, anchor="w").grid(row=index, column=0, sticky="w", padx=(10, 4), pady=1)
            value = tk.Label(frame, text="--", font=FONT_UI, bg=BG_CONTENT, fg=INK, anchor="w")
            value.grid(row=index, column=1, sticky="w", padx=(0, 10), pady=1)
            self._detail_labels[key] = value

    def _apply_current(self) -> None:
        current = self.current
        if current is None:
            return
        self.lbl_weather_icon.configure(image=self._icon_for(current.icon_code, current.phrase))
        self.lbl_temp.configure(text=format_temp(current.temperature_c, self.unit))
        self.lbl_condition.configure(text=current.phrase or "--")
        feels = format_temp(current.feels_like_c, self.unit)
        self.lbl_feels.configure(text=f"Feels like {feels}" if current.feels_like_c is not None else "")
        values = {
            "humidity": f"{current.humidity}%" if current.humidity is not None else "--",
            "wind": f"{current.wind_direction} at {format_speed(current.wind_speed_kmh, self.unit)}".strip(),
            "uv": f"{current.uv_index} ({current.uv_description})" if current.uv_index is not None else "--",
            "pressure": f"{current.pressure_mb:.1f} mb" if current.pressure_mb is not None else "--",
            "visibility": f"{current.visibility_km:.1f} km" if current.visibility_km is not None else "--",
            "dew": format_temp(current.dew_point_c, self.unit),
            "observed": current.observed_at or "--",
        }
        for key, label in self._detail_labels.items():
            label.configure(text=values.get(key, "--"))

    def _radar_url(self) -> str:
        base = "https://weather.com/weather/maps/radar"
        return f"{base}/l/{self.location.place_id}" if self.location else base

    def _copy_radar_url(self) -> None:
        self.root.clipboard_clear()
        self.root.clipboard_append(self._radar_url())
        self._set_status("Radar URL copied to clipboard")

    def _open_log_folder(self) -> None:
        self._set_status(f"Logs: {self.client.report_writer.log_dir}")

    def apply_unit_change(self) -> None:
        self.unit = self.unit_var.get()
        self.lbl_unit.configure(text=self._unit_label())
        self._save_settings()
        self.show_view(self.active_view)
        self._set_status(f"Units set to {'Fahrenheit' if self.unit == UNIT_FAHRENHEIT else 'Celsius'}")

    def _unit_label(self) -> str:
        return "°F" if self.unit == UNIT_FAHRENHEIT else "°C"

    # ------------------------------------------------------------------ #
    # Location Manager (modal)
    # ------------------------------------------------------------------ #
    def open_location_manager(self) -> None:
        window = tk.Toplevel(self.root)
        window.title("Location Manager")
        window.geometry("400x360")
        window.configure(bg=BG_SIDEBAR)
        window.resizable(False, False)
        window.transient(self.root)
        window.grab_set()

        tk.Label(window, text="Enter City Name or Zip Code:", font=FONT_UI_BOLD, bg=BG_SIDEBAR, fg=NAVY).pack(pady=(14, 2), anchor="w", padx=18)

        input_row = tk.Frame(window, bg=BG_SIDEBAR)
        input_row.pack(fill="x", padx=18, pady=4)
        entry = tk.Entry(input_row, font=("Arial", 10), bd=2, relief="sunken")
        entry.pack(side="left", fill="x", expand=True, padx=(0, 5))
        entry.focus_set()

        results = tk.Listbox(window, font=FONT_UI, bd=2, relief="sunken", activestyle="none")
        results.pack(fill="both", expand=True, padx=18, pady=6)

        status = tk.Label(window, text="Type at least 3 characters.", font=(FONT_SMALL), bg=BG_PANEL, fg=INK_SOFT)
        status.pack(anchor="w", padx=18)

        matches: list[Location] = []

        def search() -> None:
            query = entry.get().strip()
            results.delete(0, tk.END)
            matches.clear()
            if len(query) < 3:
                status.configure(text="Type at least 3 characters.")
                return
            status.configure(text="Searching...")

            def done(found, error) -> None:
                if error is not None:
                    status.configure(text=f"Search failed: {error}")
                    return
                matches.extend(found)
                results.delete(0, tk.END)
                for item in found:
                    results.insert(tk.END, item.label)
                status.configure(text=f"{len(found)} location(s) found." if found else "No matches.")

            self._run_async(lambda: self.client.search_locations(query), done)

        def select(event=None) -> None:
            selection = results.curselection()
            if not selection:
                messagebox.showwarning("Location Manager", "Please select a location from the list.", parent=window)
                return
            self.set_location(matches[selection[0]])
            window.destroy()

        entry.bind("<Return>", lambda _event: search())
        results.bind("<Double-Button-1>", select)

        tk.Button(input_row, text="Search", font=(FONT_SMALL_BOLD), bg=BG_BUTTON, command=search).pack(side="right")
        tk.Button(window, text="Select Location", font=FONT_UI_BOLD, bg=BG_BUTTON, fg=NAVY, command=select).pack(pady=10)

    @staticmethod
    def _location_heading(location: Location) -> str:
        return location.display_name or location.label

    def set_location(self, location: Location) -> None:
        self.location = location
        self.lbl_location.configure(text=self._location_heading(location))
        self.current = None
        self.hourly = []
        self.daily = []
        self._save_settings()
        self._set_status(f"Location set to {location.label}")
        self.refresh_weather()

    # ------------------------------------------------------------------ #
    # Data loading
    # ------------------------------------------------------------------ #
    def refresh_weather(self) -> None:
        if self.location is None:
            self._set_status("No location selected. Use [Change Location] to pick one.")
            return
        location = self.location

        def work():
            return (
                self.client.get_current(location),
                self.client.get_hourly(location, 12),
                self.client.get_daily(location, 7),
            )

        def done(result, error) -> None:
            if error is not None:
                self._set_status(f"Weather request failed: {error}")
                return
            self.current, self.hourly, self.daily = result
            observed = self.current.observed_at or datetime.now().strftime("%I:%M %p").lstrip("0")
            self.lbl_updated.configure(text=f"Updated: {observed}")
            self._set_status(f"Updated for {location.label}")
            self.show_view(self.active_view)

        self._run_async(work, done)

    # ------------------------------------------------------------------ #
    # Structure watchdog
    # ------------------------------------------------------------------ #
    def check_structure_async(self, notify: bool = False) -> None:
        location_id = self.location.place_id if self.location and self.location.place_id else "USNY0996"

        def done(sync, error) -> None:
            if error is not None:
                self.lbl_watchdog.configure(text="check failed", fg=INK_SOFT)
                if notify:
                    messagebox.showwarning("Structure Watchdog", f"Could not verify the page structure:\n{error}", parent=self.root)
                return
            results = sync.results
            updates = sync.updates
            critical = [r for r in results if r.status == STATUS_CRITICAL]
            warnings = [r for r in results if r.status != STATUS_CRITICAL and (r.missing_critical or r.missing_optional)]
            if updates:
                LOGGER.info("Selector registry re-synced: %s", ", ".join(f"{u.page}/{u.name}" for u in updates))
            if critical:
                self.lbl_watchdog.configure(text=f"CRITICAL on {critical[0].page}", fg="#CC0000")
                self._report_critical(critical[0], updates)
            elif warnings:
                self.lbl_watchdog.configure(text="warning", fg="#B25A00")
            else:
                self.lbl_watchdog.configure(text="OK", fg="#006600")
            if hasattr(self, "lbl_settings_watchdog"):
                self.lbl_settings_watchdog.configure(text=self.lbl_watchdog.cget("text"))
            if notify and not critical:
                if updates:
                    self._set_status(f"Structure re-synced: {len(updates)} selector(s) repaired")
                    messagebox.showinfo(
                        "Structure Watchdog",
                        "The page layout moved. These selectors were re-pointed automatically:\n\n"
                        + "\n".join(f"{u.page}/{u.name} -> {u.new_selector}" for u in updates),
                        parent=self.root,
                    )
                else:
                    self._set_status("Structure check passed" if not warnings else "Structure check: optional selectors missing")

        self._run_async(lambda: self.client.sync_structure(location_id), done)

    def _report_critical(self, result, updates=()) -> None:
        report = result.report_path or "(report not written)"
        self._set_status(f"CRITICAL: {result.page} structure changed")
        repaired = (
            "\n\nAuto-repair re-pointed: " + ", ".join(f"{u.name} -> {u.new_selector}" for u in updates)
            if updates
            else ""
        )
        messagebox.showerror(
            "Weather Channel Desktop - Maintenance Required",
            "The Weather Channel changed its page structure.\n\n"
            f"Page: {result.page}\n"
            f"Broken selectors: {', '.join(result.missing_critical)}\n\n"
            "A report with the new HTML was written for selector re-training:\n"
            f"{report}{repaired}\n\n"
            "Update config/selectors.json, then re-run the watchdog.",
            parent=self.root,
        )


def selftest(*, window: bool = True) -> int:
    """Headless packaging check: resources resolve and the widget tree builds.

    Used by the build pipeline to prove a frozen executable is usable without
    opening a window on a CI machine.
    """
    logging.basicConfig(level=logging.WARNING)
    print(f"frozen        : {paths.is_frozen()}")
    print(f"resource_dir  : {paths.RESOURCE_DIR}")
    print(f"data_dir      : {paths.DATA_DIR}")
    print(f"config        : {paths.resolve_config_path()}")
    print(f"icon_dir      : {paths.ICON_DIR}")

    missing = [c for c in weather_icons.ICON_CATEGORIES if not weather_icons.icon_path(c).exists()]
    if missing:
        print(f"FAIL missing icons: {', '.join(missing)}")
        return 1
    print(f"icons         : {len(weather_icons.ICON_CATEGORIES)} present")

    config = load_config(paths.resolve_config_path())
    print(f"pages         : {', '.join(sorted(config['pages']))}")

    if window:
        root = tk.Tk()
        root.withdraw()
        try:
            app = WeatherChannelDesktop(root, client=WeatherChannelClient(config_path=paths.resolve_config_path()))
            loaded = len(app.icons)
            root.update_idletasks()
            print(f"widgets       : {len(root.winfo_children())} top-level, {loaded} icons loaded")
        finally:
            root.destroy()
    else:
        print("widgets       : skipped (--no-window)")

    print("SELFTEST OK")
    return 0


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if "--selftest" in argv:
        return selftest(window="--no-window" not in argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    root = tk.Tk()
    # The reference is kept alive for the lifetime of mainloop: Tkinter
    # callbacks do not own the controller instance.
    app = WeatherChannelDesktop(root)
    root.mainloop()
    return 0 if app is not None else 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
