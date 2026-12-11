"""The Weather Channel Desktop - a Win32/Windows XP era look-alike client.

Standard-library Tkinter only: no third-party UI dependency, native widgets,
GIF icons. Data comes from :mod:`weather_scraper`.

Run::

    python weather_desktop.py
"""

from __future__ import annotations

import json
import logging
import math
import queue
import sys
import threading
import tkinter as tk
import webbrowser
from datetime import datetime
from tkinter import messagebox
from typing import ClassVar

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
GREEN_TOP = "#8CC63F"
GREEN_BOTTOM = "#4E9A2E"
GREEN_DARK = "#2E6B1F"
GREEN_PALE = "#F0F7E8"
BLUE_TOP = "#6F9FD8"
BLUE_BOTTOM = "#2F5F9E"
WINDOW_BORDER = "#1B3F6E"

FONT_UI = ("Arial", 9)
FONT_UI_BOLD = ("Arial", 9, "bold")
FONT_SMALL = ("Arial", 8)
FONT_SMALL_BOLD = ("Arial", 8, "bold")
FONT_LINK = ("Arial", 8, "underline")
FONT_TITLE = ("Arial", 10, "bold")
FONT_SECTION = ("Arial", 12, "bold")
FONT_TEMP = ("Arial", 30, "bold")
FONT_TEMP_SMALL = ("Arial", 18, "bold")
FONT_LOCATION = ("Arial", 15, "bold")
FONT_LOCATION_SMALL = ("Arial", 9)

MAIN_ITEMS = (
    ("Weather News", "news"),
    ("Extended Forecasts", "daily"),
    ("Maps & Traffic", "maps"),
    ("Driving & Travel", "travel"),
    ("Healthy Living", "healthy"),
    ("Home & Family", "family"),
    ("Sports & Recreation", "sports"),
    ("Just For Fun", "fun"),
    ("Downloads", "downloads"),
    ("Local Traffic", "traffic"),
)
QUICK_ITEMS = (
    ("Driving Conditions", "driving"),
    ("Business Travel", "business"),
    ("Pollen & Allergies", "pollen"),
    ("Exercise & Fitness", "fitness"),
    ("Golf Course Weather", "golf"),
    ("Settings", "settings"),
    ("Update Weather", "update"),
)
SIDEBAR_ITEMS = MAIN_ITEMS + QUICK_ITEMS

UNIT_CELSIUS = "C"
UNIT_FAHRENHEIT = "F"

DEFAULT_LOCATION = {
    "display_name": "Verona, Italy",
    "place_id": "561f2a5c028c068b52eeb4c50afcb130a30ea8d6fd3d00385e438baaab67f63d",
    "city": "Verona",
    "admin_district": "Veneto",
    "country": "Italy",
    "country_code": "IT",
    "latitude": 45.443,
    "longitude": 10.998,
}
DEFAULT_SECONDARY_LOCATION = {
    "display_name": "Barcelona, Spain",
    "place_id": "26b9560afbe9ea9a9acbe2036c650131758551bdd9a60bfb65dd21d6d39da74c",
    "city": "Barcelona",
    "admin_district": "Catalonia",
    "country": "Spain",
    "country_code": "ES",
    "latitude": 41.387,
    "longitude": 2.165,
}

# Submenus that share the standard "cards + right rail" layout.  ``dynamic``
# cards are filled from the current weather payload at render time.
SECTION_SPECS: dict[str, dict] = {
    "news": {
        "title": "Weather News",
        "intro": "Top stories, forecasts and weather headlines from The Weather Channel.",
        "cards": [
            {"title": "Top Stories", "dynamic": "story"},
            {
                "title": "News Channels",
                "links": [
                    ("Weather News", "https://weather.com/news"),
                    ("Severe Weather", "https://weather.com/storms/severe"),
                    ("Science & Environment", "https://weather.com/science"),
                    ("Space & Astronomy", "https://weather.com/science/space"),
                ],
            },
        ],
    },
    "travel": {
        "title": "Driving & Travel",
        "intro": "Conditions and practical advice for the road and your next trip.",
        "cards": [
            {"title": "Current Conditions", "dynamic": "current"},
            {
                "title": "Before You Go",
                "lines": [
                    "Check the hourly forecast for the hours you will be outside.",
                    "Allow extra time when precipitation or fog is in the forecast.",
                    "Keep an emergency kit, water and a charged phone in the car.",
                ],
                "links": [
                    ("Driving Conditions", "view:driving"),
                    ("Business Travel", "view:business"),
                ],
            },
        ],
    },
    "driving": {
        "title": "Driving Conditions",
        "intro": "Road-focused weather guidance for the current location.",
        "cards": [
            {"title": "Road Outlook", "dynamic": "driving"},
            {
                "title": "Safety Checklist",
                "lines": [
                    "Reduce speed on wet roads and increase following distance.",
                    "Use low-beam headlights in rain, fog or snow.",
                    "Avoid flooded roads; turn around, do not drown.",
                ],
                "links": [
                    ("Local Traffic", "view:traffic"),
                    ("Maps & Traffic", "view:maps"),
                ],
            },
        ],
    },
    "business": {
        "title": "Business Travel",
        "intro": "Weather context for meetings, flights and business trips.",
        "cards": [
            {"title": "Trip Snapshot", "dynamic": "current"},
            {
                "title": "Travel Planner",
                "lines": [
                    "Compare the 7-day forecast before booking outdoor activities.",
                    "Pack layers when the day-to-night temperature range is wide.",
                    "Check airport and rail delays before leaving.",
                ],
                "links": [
                    ("Extended Forecasts", "view:daily"),
                    ("Driving Conditions", "view:driving"),
                ],
            },
        ],
    },
    "family": {
        "title": "Home & Family",
        "intro": "Weather ideas for the weekend and the week ahead.",
        "cards": [
            {"title": "Weekend Outlook", "dynamic": "weekend"},
            {
                "title": "Family Activities",
                "lines": [
                    "Use dry windows for parks, walks and outdoor chores.",
                    "Keep indoor activities ready for rain or extreme heat.",
                    "Check UV and air quality before long outdoor sessions.",
                ],
                "links": [
                    ("7-Day Forecast", "view:daily"),
                    ("Pollen & Allergies", "view:pollen"),
                ],
            },
        ],
    },
    "sports": {
        "title": "Sports & Recreation",
        "intro": "Forecasts for training, games and outdoor recreation.",
        "cards": [
            {"title": "Recreation Outlook", "dynamic": "current"},
            {
                "title": "Plan Your Session",
                "lines": [
                    "Hydrate before, during and after outdoor exercise.",
                    "Check lightning risk before any outdoor practice.",
                    "Use the hourly view to pick the driest training window.",
                ],
                "links": [
                    ("Exercise & Fitness", "view:fitness"),
                    ("Golf Course Weather", "view:golf"),
                ],
            },
        ],
    },
    "fun": {
        "title": "Just For Fun",
        "intro": "A lighter look at the weather around you.",
        "cards": [
            {"title": "Weather Snapshot", "dynamic": "story"},
            {
                "title": "Weather Wonders",
                "lines": [
                    "A cloud can weigh more than a million kilograms.",
                    "Lightning is roughly five times hotter than the surface of the Sun.",
                    "The fastest recorded gust at the surface was over 300 km/h.",
                ],
                "links": [
                    ("Weather News", "view:news"),
                    ("Weather Maps", "view:maps"),
                ],
            },
        ],
    },
    "downloads": {
        "title": "Downloads",
        "intro": "Resources and local files for the desktop client.",
        "cards": [
            {
                "title": "Desktop Resources",
                "lines": [
                    "The application stores its settings, logs and HTML snapshots locally.",
                    "Weather icons are bundled with the executable and regenerate at build time.",
                ],
                "links": [
                    ("Open log folder", "action:logs"),
                    ("Open settings", "view:settings"),
                    ("Weather.com", "https://weather.com"),
                ],
            },
            {
                "title": "Structure Watchdog",
                "lines": [
                    "The client checks weather.com selectors at startup and on demand.",
                    "Critical layout changes are written to the local logs folder.",
                ],
                "links": [
                    ("Run structure check", "action:watchdog"),
                    ("Update Weather", "action:update"),
                ],
            },
        ],
    },
    "pollen": {
        "title": "Pollen & Allergies",
        "intro": "Pollen levels and allergy-friendly planning for the current location.",
        "cards": [
            {
                "title": "Allergy Tips",
                "lines": [
                    "Keep windows closed during high pollen periods.",
                    "Shower and change clothes after spending time outdoors.",
                    "Check the hourly wind forecast before outdoor activities.",
                ],
                "links": [
                    ("Exercise & Fitness", "view:fitness"),
                    ("Weather Details", "action:details"),
                ],
            }
        ],
    },
    "fitness": {
        "title": "Exercise & Fitness",
        "intro": "Hourly conditions for outdoor training and exercise.",
        "cards": [
            {
                "title": "Training Guidance",
                "lines": [
                    "Warm up longer when temperatures are near or below freezing.",
                    "Move strenuous sessions to cooler hours on hot days.",
                    "Watch wind and precipitation before cycling or running.",
                ],
                "links": [
                    ("Hourly Forecast", "action:hourly"),
                    ("Sports & Recreation", "view:sports"),
                ],
            }
        ],
    },
    "golf": {
        "title": "Golf Course Weather",
        "intro": "Course conditions and the week ahead for golfers.",
        "cards": [
            {"title": "Course Outlook", "dynamic": "current"},
            {
                "title": "On the Course",
                "lines": [
                    "Check wind speed and direction before choosing a club.",
                    "Lightning stops play: seek shelter immediately.",
                    "Early tee times usually have calmer wind and softer greens.",
                ],
                "links": [
                    ("Extended Forecasts", "view:daily"),
                    ("Sports & Recreation", "view:sports"),
                ],
            },
        ],
    },
    "maps": {
        "title": "Maps & Traffic",
        "intro": "Regional map preview and live traffic resources.",
        "cards": [
            {
                "title": "Map Resources",
                "lines": [
                    "Open the interactive radar and traffic maps on weather.com.",
                    "The desktop preview is a lightweight regional reference.",
                ],
                "links": [
                    ("Map in Motion", "https://weather.com/weather/maps/radar"),
                    ("More Maps", "https://weather.com/maps"),
                    ("Local Traffic", "view:traffic"),
                ],
            }
        ],
    },
    "traffic": {
        "title": "Local Traffic",
        "intro": "Traffic conditions and weather hazards for the current area.",
        "cards": [
            {"title": "Traffic Outlook", "dynamic": "traffic"},
            {
                "title": "Traffic Resources",
                "lines": [
                    "Live incidents are provided by weather.com and local agencies.",
                    "Wet roads, fog and snow are the most common weather delays.",
                ],
                "links": [
                    ("Maps & Traffic", "view:maps"),
                    ("Driving Conditions", "view:driving"),
                ],
            },
        ],
    },
}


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

    COL_W = 54
    HEADER_H = 30
    ICON_H = 44
    COND_H = 58
    TEMP_H = 38
    PRECIP_H = 22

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
            self.create_text(x, self.HEADER_H // 2, text=entry.day_label[:3], font=("Arial", 9, "bold"), fill="#FFFFFF")
            self.create_image(x, body_top + self.ICON_H // 2, image=self.app._icon_for(entry.icon_code, entry.phrase))
            phrase = entry.phrase or "--"
            if len(phrase) > 16:
                phrase = " ".join(phrase.split()[:2]).rstrip(".,") + "…"
            self.create_text(
                x,
                body_top + self.ICON_H + self.COND_H // 2,
                text=phrase,
                width=self.COL_W - 4,
                justify="center",
                font=("Arial", 7, "bold"),
                fill=INK,
            )
            highs = format_temp(entry.high_c, self.app.unit)
            lows = format_temp(entry.low_c, self.app.unit)
            temp_top = body_top + self.ICON_H + self.COND_H
            self.create_text(x, temp_top + 12, text=highs, font=("Arial", 9, "bold"), fill=INK)
            self.create_text(x, temp_top + 29, text=lows, font=("Arial", 7), fill=INK_SOFT)
            precip = f"P:{entry.precip_chance}%" if entry.precip_chance is not None else "P:--"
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



def _link_label(parent: tk.Widget, text: str, command, *, bg: str = BG_CONTENT, font=FONT_LINK) -> tk.Label:
    label = tk.Label(parent, text=text, font=font, bg=bg, fg=BLUE_LINK, cursor="hand2")
    label.bind("<Button-1>", lambda _event: command())
    return label


class CurrentPanel(tk.Frame):
    """The current-conditions block at the top of the home page."""

    def __init__(self, parent: tk.Widget, app: WeatherChannelDesktop):
        super().__init__(parent, bg=BG_CONTENT)
        self.app = app
        self.columnconfigure(1, weight=1)
        self.icon_label = tk.Label(self, bg=BG_CONTENT)
        self.icon_label.grid(row=0, column=0, rowspan=2, sticky="nw", padx=(0, 10))
        self.temp_label = tk.Label(self, text="--", font=FONT_TEMP, bg=BG_CONTENT, fg=INK, anchor="w")
        self.temp_label.grid(row=0, column=1, sticky="sw")
        self.condition_label = tk.Label(self, text="N/A", font=FONT_UI_BOLD, bg=BG_CONTENT, fg=INK, anchor="w")
        self.condition_label.grid(row=1, column=1, sticky="nw")
        self.precip_label = tk.Label(self, text="Precip: N/A", font=FONT_SMALL, bg=BG_CONTENT, fg=INK_SOFT, anchor="w")
        self.precip_label.grid(row=2, column=0, sticky="w")
        self.feels_label = tk.Label(self, text="Feels Like: N/A", font=FONT_SMALL, bg=BG_CONTENT, fg=INK, anchor="w")
        self.feels_label.grid(row=2, column=1, sticky="w")
        self.humidity_label = tk.Label(self, text="Humidity: N/A", font=FONT_SMALL, bg=BG_CONTENT, fg=INK, anchor="w")
        self.humidity_label.grid(row=3, column=1, sticky="w")
        self.wind_label = tk.Label(self, text="Wind: From the N/A at N/A", font=FONT_SMALL, bg=BG_CONTENT, fg=INK, anchor="w")
        self.wind_label.grid(row=4, column=1, sticky="w")
        links = tk.Frame(self, bg=BG_CONTENT)
        links.grid(row=5, column=0, columnspan=2, sticky="w", pady=(4, 0))
        _link_label(links, "Weather Details", app.open_weather_details).pack(side="left")
        tk.Label(links, text="|", font=FONT_SMALL, bg=BG_CONTENT, fg="#888888").pack(side="left", padx=5)
        _link_label(links, "View Defaults", app.show_defaults).pack(side="left")
        self.refresh()

    def refresh(self) -> None:
        current = self.app.current
        if current is None:
            self.icon_label.configure(image=self.app.icons["unknown"])
            self.temp_label.configure(text="--")
            self.condition_label.configure(text="N/A")
            self.precip_label.configure(text="Precip: N/A")
            self.feels_label.configure(text="Feels Like: N/A")
            self.humidity_label.configure(text="Humidity: N/A")
            self.wind_label.configure(text="Wind: From the N/A at N/A")
            return
        self.icon_label.configure(image=self.app._icon_for(current.icon_code, current.phrase))
        self.temp_label.configure(text=format_temp(current.temperature_c, self.app.unit))
        self.condition_label.configure(text=current.phrase or "N/A")
        self.feels_label.configure(text=f"Feels Like: {format_temp(current.feels_like_c, self.app.unit)}")
        humidity = f"{current.humidity}%" if current.humidity is not None else "N/A"
        self.humidity_label.configure(text=f"Humidity: {humidity}")
        direction = current.wind_direction or "N/A"
        speed = format_speed(current.wind_speed_kmh, self.app.unit) if current.wind_speed_kmh is not None else "N/A"
        self.wind_label.configure(text=f"Wind: From the {direction} at {speed}")
        precip = self.app.hourly[0].precip_chance if self.app.hourly else None
        self.precip_label.configure(text=f"Precip: {precip}%" if precip is not None else "Precip: N/A")


class PollenPanel(tk.Frame):
    """PollenCast table, shown on Healthy Living and Pollen pages."""

    def __init__(self, parent: tk.Widget, app: WeatherChannelDesktop):
        super().__init__(parent, bg=BG_CONTENT, highlightthickness=1, highlightbackground=TABLE_LINE)
        self.app = app
        header = tk.Canvas(self, height=20, bg=GREEN_TOP, highlightthickness=0, bd=0)
        header.pack(fill="x")

        def paint(_event=None) -> None:
            header.delete("bg")
            width = max(header.winfo_width(), 200)
            _vgradient(header, width, 0, 19, GREEN_TOP, GREEN_BOTTOM, tag="bg")
            header.tag_lower("bg")

        header.bind("<Configure>", paint)
        header.create_text(8, 10, text="PollenCast", anchor="w", font=FONT_UI_BOLD, fill="#FFFFFF")
        paint()

        self.subtitle = tk.Label(
            self,
            text=self._subtitle(),
            font=FONT_SMALL_BOLD,
            bg=BG_CONTENT,
            fg=GREEN_DARK,
            anchor="w",
        )
        self.subtitle.pack(fill="x", padx=8, pady=(4, 2))

        table = tk.Frame(self, bg=BG_CONTENT)
        table.pack(fill="x", padx=8)
        headers = ("Type", "Today", "Tomorrow")
        for column, text in enumerate(headers):
            tk.Label(
                table,
                text=text,
                font=FONT_SMALL_BOLD,
                bg=GREEN_PALE,
                fg=GREEN_DARK,
                anchor="w",
                padx=4,
                pady=2,
            ).grid(row=0, column=column, sticky="ew", padx=1, pady=1)
            table.columnconfigure(column, weight=1)
        for row, label in enumerate(("Tree", "Grass", "Weed"), start=1):
            tk.Label(table, text=label, font=FONT_SMALL, bg=BG_CONTENT, fg=INK, anchor="w", padx=4).grid(
                row=row, column=0, sticky="ew", padx=1, pady=1
            )
            for column in (1, 2):
                tk.Label(table, text="N/A", font=FONT_SMALL, bg=BG_CONTENT, fg=INK_SOFT, anchor="w", padx=4).grid(
                    row=row, column=column, sticky="ew", padx=1, pady=1
                )

        links = tk.Frame(self, bg=BG_CONTENT)
        links.pack(fill="x", padx=8, pady=(4, 6))
        _link_label(links, "Exercises & Fitness Forecast", lambda: app.show_view("fitness")).pack(side="left")
        tk.Label(links, text="|", font=FONT_SMALL, bg=BG_CONTENT, fg="#888888").pack(side="left", padx=6)
        _link_label(links, "Golf Course Weather", lambda: app.show_view("golf")).pack(side="left")

    def _subtitle(self) -> str:
        city = self.app.location.city if self.app.location and self.app.location.city else "your location"
        return f"PollenCast for {city}"

    def refresh(self) -> None:
        self.subtitle.configure(text=self._subtitle())


class HourlyPanel(tk.Frame):
    """Three-column hourly strip with 36 Hour / 2 Day / Weekend tabs."""

    TABS = ("36 Hour", "2 Day", "Weekend")

    def __init__(self, parent: tk.Widget, app: WeatherChannelDesktop):
        super().__init__(parent, bg=BG_CONTENT, highlightthickness=1, highlightbackground=TABLE_LINE)
        self.app = app
        self.tab = "36 Hour"
        self.header = tk.Canvas(self, height=24, bg=BLUE_BOTTOM, highlightthickness=0, bd=0)
        self.header.pack(fill="x")
        self.header.bind("<Configure>", lambda _event: self._draw_tabs())
        self.body = tk.Frame(self, bg=BG_CONTENT)
        self.body.pack(fill="x", padx=4, pady=4)
        self._draw_tabs()
        self.refresh()

    def _draw_tabs(self) -> None:
        self.header.delete("all")
        width = max(self.header.winfo_width(), 260)
        _vgradient(self.header, width, 0, 23, BLUE_TOP, BLUE_BOTTOM)
        self.header.create_text(8, 12, text="Hourly", anchor="w", font=FONT_UI_BOLD, fill="#FFFFFF")
        x = 62
        for tab in self.TABS:
            tab_width = 54
            selected = tab == self.tab
            fill = GREEN_TOP if selected else "#DCE6F2"
            text_colour = "#FFFFFF" if selected else NAVY
            tag = f"tab:{tab}"
            self.header.create_rectangle(x, 3, x + tab_width, 21, fill=fill, outline="#2F5F9E", tags=tag)
            self.header.create_text(x + tab_width // 2, 12, text=tab, font=FONT_SMALL_BOLD, fill=text_colour, tags=tag)
            self.header.tag_bind(tag, "<Button-1>", lambda _event, value=tab: self.set_tab(value))
            x += tab_width + 4

    def set_tab(self, tab: str) -> None:
        if tab not in self.TABS:
            return
        self.tab = tab
        self._draw_tabs()
        self.refresh()

    def _display_entries(self) -> list[dict]:
        if self.tab == "Weekend":
            weekend = [entry for entry in self.app.daily if entry.day_label in {"Saturday", "Sunday"}]
            source = weekend[:3] or self.app.daily[:3]
            return [
                {
                    "time": entry.day_label,
                    "icon": entry.icon_code,
                    "phrase": entry.phrase,
                    "temp": entry.high_c,
                    "sub1": f"Low: {format_temp(entry.low_c, self.app.unit)}",
                    "sub2": f"Precip: {entry.precip_chance}%" if entry.precip_chance is not None else "Precip: N/A",
                }
                for entry in source
            ]
        source = self.app.hourly
        if self.tab == "2 Day":
            picks = [source[index] for index in (0, 12, 24) if index < len(source)]
            source = picks if len(picks) >= 2 else source[:3]
        else:
            source = source[:3]
        return [
            {
                "time": entry.time_label,
                "icon": entry.icon_code,
                "phrase": entry.phrase,
                "temp": entry.temperature_c,
                "sub1": f"Feels Like: {format_temp(entry.feels_like_c, self.app.unit)}",
                "sub2": f"Precip: {entry.precip_chance}%" if entry.precip_chance is not None else "Precip: N/A",
            }
            for entry in source
        ]

    def refresh(self) -> None:
        for child in self.body.winfo_children():
            child.destroy()
        entries = self._display_entries()
        while len(entries) < 3:
            entries.append({"time": "--", "icon": None, "phrase": "", "temp": None, "sub1": "Feels Like: N/A", "sub2": "Precip: N/A"})
        for index, entry in enumerate(entries[:3]):
            self.body.columnconfigure(index, weight=1, uniform="hour")
            column = tk.Frame(self.body, bg=BG_CONTENT)
            column.grid(row=0, column=index, sticky="nsew", padx=2)
            tk.Label(column, text=entry["time"], font=FONT_SMALL_BOLD, bg=BG_CONTENT, fg=INK).pack()
            tk.Label(column, image=self.app._icon_for(entry["icon"], entry["phrase"]), bg=BG_CONTENT).pack(pady=2)
            tk.Label(column, text=format_temp(entry["temp"], self.app.unit), font=FONT_TEMP_SMALL, bg=BG_CONTENT, fg=INK).pack()
            tk.Label(column, text=entry["sub1"], font=("Arial", 7), bg=BG_CONTENT, fg=INK_SOFT).pack()
            tk.Label(column, text=entry["sub2"], font=("Arial", 7), bg=BG_CONTENT, fg=INK_SOFT).pack()


class EuropeMap(tk.Canvas):
    """Location map: OpenStreetMap tiles with a drawn offline fallback."""

    TILE = 256
    ZOOM = 6
    _TILE_CACHE: ClassVar[dict[tuple[int, int, int], bytes]] = {}

    def __init__(self, parent: tk.Widget, app: WeatherChannelDesktop, *, width: int = 200, height: int = 150):
        super().__init__(parent, width=width, height=height, bg="#DDEBF5", highlightthickness=0, bd=0)
        self.app = app
        self._tile_key: tuple | None = None
        self._tile_images: dict[tuple[int, int], tk.PhotoImage] = {}
        self._loading_key: tuple | None = None
        self.bind("<Configure>", lambda _event: self.redraw())
        self.redraw()

    @staticmethod
    def _lonlat_to_tile(lon: float, lat: float, zoom: int) -> tuple[float, float]:
        n = 2**zoom
        x = (lon + 180.0) / 360.0 * n
        lat_rad = math.radians(max(min(lat, 85.0), -85.0))
        y = (1.0 - math.log(math.tan(lat_rad) + 1.0 / math.cos(lat_rad)) / math.pi) / 2.0 * n
        return x, y

    def _key(self, width: int, height: int) -> tuple | None:
        location = self.app.location
        if location is None or location.latitude is None or location.longitude is None:
            return None
        return (round(location.latitude, 4), round(location.longitude, 4), width, height, self.ZOOM)

    def redraw(self) -> None:
        self.delete("all")
        width = max(self.winfo_width(), 100)
        height = max(self.winfo_height(), 80)
        key = self._key(width, height)
        if key is not None and key == self._tile_key and self._tile_images:
            self._draw_tiles(width, height)
            return
        self._draw_fallback(width, height)
        if key is not None:
            self._start_tile_load(key, width, height)

    def _draw_fallback(self, width: int, height: int) -> None:
        self.create_rectangle(0, 0, width, height, fill="#DDEBF5", outline="")
        self.create_polygon(
            (0, height * 0.62), (width * 0.28, height * 0.45), (width * 0.55, height * 0.54),
            (width * 0.82, height * 0.40), (width, height * 0.52), (width, height), (0, height),
            fill="#D8E8C8", outline="",
        )
        for fraction in (0.25, 0.5, 0.75):
            self.create_line(width * fraction, 0, width * fraction, height, fill="#B7D0E4")
            self.create_line(0, height * fraction, width, height * fraction, fill="#B7D0E4")
        self.create_line(0, height * 0.7, width, height * 0.35, fill="#FFFFFF", width=2)
        self.create_line(width * 0.15, height, width * 0.7, 0, fill="#FFFFFF", width=1)
        location = self.app.location
        label = (location.city or location.display_name) if location else "Regional map"
        self._draw_marker(width, height, label)
        self.create_text(width - 4, height - 5, text="Map data © OpenStreetMap", font=("Arial", 5), fill="#4C6A80", anchor="e")

    def _draw_tiles(self, width: int, height: int) -> None:
        location = self.app.location
        if location is None or location.latitude is None or location.longitude is None:
            return
        center_x, center_y = self._lonlat_to_tile(location.longitude, location.latitude, self.ZOOM)
        pixel_x, pixel_y = center_x * self.TILE, center_y * self.TILE
        for (tile_x, tile_y), image in self._tile_images.items():
            left = tile_x * self.TILE - pixel_x + width / 2
            top = tile_y * self.TILE - pixel_y + height / 2
            self.create_image(left, top, image=image, anchor="nw")
        self._draw_marker(width, height, location.city or location.display_name)
        self.create_text(width - 4, height - 5, text="© OpenStreetMap contributors", font=("Arial", 5), fill="#1F3B50", anchor="e")

    def _draw_marker(self, width: int, height: int, label: str) -> None:
        x, y = width / 2, height / 2
        self.create_oval(x - 5, y - 5, x + 5, y + 5, fill="#D40000", outline="#FFFFFF", width=1)
        self.create_text(x + 7, y + 7, text=label, font=("Arial", 6, "bold"), fill="#A00000", anchor="w")

    def _start_tile_load(self, key: tuple, width: int, height: int) -> None:
        if self._loading_key == key:
            return
        self._loading_key = key
        location = self.app.location
        if location is None or location.latitude is None or location.longitude is None:
            return
        threading.Thread(
            target=self._fetch_tiles,
            args=(key, location.latitude, location.longitude, width, height),
            daemon=True,
        ).start()

    def _fetch_tiles(self, key: tuple, latitude: float, longitude: float, width: int, height: int) -> None:
        try:
            center_x, center_y = self._lonlat_to_tile(longitude, latitude, self.ZOOM)
            columns = max(2, math.ceil(width / self.TILE) + 1)
            rows = max(2, math.ceil(height / self.TILE) + 1)
            start_x = int(center_x) - columns // 2
            start_y = int(center_y) - rows // 2
            tiles: dict[tuple[int, int], bytes] = {}
            for tile_x in range(start_x, start_x + columns):
                for tile_y in range(start_y, start_y + rows):
                    cache_key = (self.ZOOM, tile_x, tile_y)
                    data = self._TILE_CACHE.get(cache_key)
                    if data is None:
                        data = self.app.client.get_map_tile(self.ZOOM, tile_x, tile_y)
                        self._TILE_CACHE[cache_key] = data
                    tiles[(tile_x, tile_y)] = data
            self._post(lambda: self._apply_tiles(key, tiles))
        except Exception:  # noqa: BLE001 - offline fallback is intentional
            self._post(lambda: self._clear_loading(key))

    def _post(self, callback) -> None:
        try:
            self.after(0, callback)
        except (tk.TclError, RuntimeError):  # widget destroyed / main loop gone
            pass

    def _apply_tiles(self, key: tuple, tiles: dict[tuple[int, int], bytes]) -> None:
        try:
            if not self.winfo_exists():
                return
            images = {coords: tk.PhotoImage(data=data) for coords, data in tiles.items()}
        except tk.TclError:  # pragma: no cover - corrupt tile or destroyed widget
            self._loading_key = None
            return
        self._tile_images = images
        self._tile_key = key
        self._loading_key = None
        self.redraw()

    def _clear_loading(self, key: tuple) -> None:
        if self._loading_key == key:
            self._loading_key = None


class MapPanel(tk.Frame):
    """Regional map plus the weather.com map links."""

    def __init__(self, parent: tk.Widget, app: WeatherChannelDesktop, *, width: int = 200, height: int = 150):
        super().__init__(parent, bg=BG_CONTENT, highlightthickness=1, highlightbackground=TABLE_LINE)
        self.app = app
        self.map = EuropeMap(self, app, width=width, height=height)
        self.map.pack(fill="both", expand=True, padx=2, pady=2)
        links = tk.Frame(self, bg=BG_CONTENT)
        links.pack(fill="x", padx=4, pady=(0, 4))
        _link_label(links, "Map in Motion", lambda: app.show_view("maps")).pack(side="left")
        tk.Label(links, text="|", font=FONT_SMALL, bg=BG_CONTENT, fg="#888888").pack(side="left", padx=4)
        _link_label(links, "More Maps", lambda: app.show_view("maps")).pack(side="left")
        tk.Label(links, text="|", font=FONT_SMALL, bg=BG_CONTENT, fg="#888888").pack(side="left", padx=4)
        _link_label(links, "Radar", lambda: app._open_url("https://weather.com/weather/maps/radar")).pack(side="left")

    def refresh(self) -> None:
        self.map.redraw()


class DetailsPanel(tk.Frame):
    """Compact current-conditions details card for the right rail."""

    def __init__(self, parent: tk.Widget, app: WeatherChannelDesktop):
        super().__init__(parent, bg=BG_CONTENT, highlightthickness=1, highlightbackground=TABLE_LINE)
        self.app = app
        header = tk.Canvas(self, height=20, bg=BLUE_BOTTOM, highlightthickness=0, bd=0)
        header.pack(fill="x")

        def paint(_event=None) -> None:
            header.delete("bg")
            width = max(header.winfo_width(), 200)
            _vgradient(header, width, 0, 19, BLUE_TOP, BLUE_BOTTOM, tag="bg")
            header.tag_lower("bg")

        header.bind("<Configure>", paint)
        header.create_text(8, 10, text="Weather Details", anchor="w", font=FONT_UI_BOLD, fill="#FFFFFF")
        paint()
        body = tk.Frame(self, bg=BG_CONTENT)
        body.pack(fill="x", padx=6, pady=4)
        body.columnconfigure(1, weight=1)
        self.labels: dict[str, tk.Label] = {}
        for row, (key, text) in enumerate(
            (
                ("feels", "Feels Like:"),
                ("humidity", "Humidity:"),
                ("wind", "Wind:"),
                ("uv", "UV Index:"),
                ("pressure", "Barometer:"),
                ("visibility", "Visibility:"),
                ("dew", "Dew Point:"),
                ("observed", "Observed:"),
            )
        ):
            tk.Label(body, text=text, font=FONT_SMALL_BOLD, bg=BG_CONTENT, fg=INK_SOFT, anchor="w").grid(
                row=row, column=0, sticky="w", padx=(0, 4), pady=1
            )
            value = tk.Label(body, text="N/A", font=FONT_SMALL, bg=BG_CONTENT, fg=INK, anchor="w", wraplength=120)
            value.grid(row=row, column=1, sticky="w", pady=1)
            self.labels[key] = value
        self.refresh()

    def refresh(self) -> None:
        current = self.app.current
        if current is None:
            values = {key: "N/A" for key in self.labels}
        else:
            speed = format_speed(current.wind_speed_kmh, self.app.unit) if current.wind_speed_kmh is not None else "N/A"
            values = {
                "feels": format_temp(current.feels_like_c, self.app.unit),
                "humidity": f"{current.humidity}%" if current.humidity is not None else "N/A",
                "wind": f"{current.wind_direction or 'N/A'} {speed}".strip(),
                "uv": f"{current.uv_index} ({current.uv_description})" if current.uv_index is not None else "N/A",
                "pressure": f"{current.pressure_mb:.1f} mb" if current.pressure_mb is not None else "N/A",
                "visibility": f"{current.visibility_km:.1f} km" if current.visibility_km is not None else "N/A",
                "dew": format_temp(current.dew_point_c, self.app.unit),
                "observed": current.observed_at or "N/A",
            }
        for key, label in self.labels.items():
            label.configure(text=values.get(key, "N/A"))


class WeatherChannelDesktop:
    """Main window and controller."""

    def __init__(self, root: tk.Tk, client: WeatherChannelClient | None = None):
        self.root = root
        if client is None:
            paths.sync_user_config()
            client = WeatherChannelClient(config_path=paths.resolve_config_path())
        self.client = client
        self.settings = self._load_settings()
        self.unit = self.settings.get("unit", UNIT_FAHRENHEIT)
        self.location: Location | None = Location.from_dict(self.settings["location"]) if self.settings.get("location") else None
        self.secondary_location: Location | None = (
            Location.from_dict(self.settings["secondary_location"]) if self.settings.get("secondary_location") else None
        )
        self.current: CurrentConditions | None = None
        self.hourly: list[HourlyEntry] = []
        self.daily: list[DailyEntry] = []
        self.icons: dict[str, tk.PhotoImage] = {}
        self.active_view = "healthy"
        self._results: queue.Queue = queue.Queue()
        self._weather_results: queue.Queue = queue.Queue()
        self._pending: list[tuple] = []
        self._busy = False
        self._weather_token = 0
        self._weather_inflight = 0
        self._structure_running = False

        self._build_window()
        self._load_icons()
        self._build_top_bar()
        self._build_body()
        self._build_status_bar()
        self.show_view("healthy")

        self.root.after(200, lambda: self.refresh_weather(on_done=lambda: self.check_structure_async(notify=True)))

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
        header = tk.Canvas(self.root, height=78, bg=BG_HEADER, highlightthickness=0, bd=0)
        header.pack(fill="x", side="top")

        def paint(_event=None) -> None:
            header.delete("bg")
            width = max(header.winfo_width(), 800)
            _vgradient(header, width, 0, 77, "#F8FBFF", "#DCEBF9", tag="bg")
            header.create_line(0, 77, width, 77, fill=HEADER_LINE, tags="bg")
            header.tag_lower("bg")

        header.bind("<Configure>", paint)

        logo = tk.Canvas(header, width=74, height=58, bg="#0A4C9C", highlightthickness=1, highlightbackground="#06356C", cursor="hand2")
        logo.place(x=14, y=10)
        logo.create_oval(7, 7, 27, 27, fill="#FFFFFF", outline="")
        logo.create_oval(11, 11, 23, 23, fill="#F6A623", outline="")
        logo.create_text(8, 33, text="The Weather", anchor="nw", font=("Arial", 6, "bold"), fill="#FFFFFF")
        logo.create_text(8, 42, text="Channel Desktop", anchor="nw", font=("Arial", 6, "bold"), fill="#FFFFFF")
        logo.create_text(68, 4, text="®", anchor="ne", font=("Arial", 5), fill="#FFFFFF")
        logo.bind("<Button-1>", lambda _event: self.show_view("healthy"))

        secondary_row = tk.Frame(header, bg=BG_HEADER)
        secondary_row.place(x=116, y=6)
        self.lbl_secondary_location = tk.Label(
            secondary_row,
            text=self._location_heading(self.secondary_location) if self.secondary_location else "Click to save a location here",
            font=FONT_LOCATION_SMALL,
            bg=BG_HEADER,
            fg=NAVY,
        )
        self.lbl_secondary_location.pack(side="left")
        self.btn_secondary = tk.Button(
            secondary_row,
            text="| Edit Location",
            font=("Arial", 8, "underline"),
            bg=BG_HEADER,
            fg=BLUE_LINK,
            bd=0,
            relief="flat",
            highlightthickness=0,
            activebackground=BG_HEADER,
            activeforeground=BLUE_LINK,
            cursor="hand2",
            command=lambda: self.open_location_manager("secondary"),
        )
        self.btn_secondary.pack(side="left", padx=(4, 0), pady=(1, 0))
        self.btn_save = self.btn_secondary

        primary_row = tk.Frame(header, bg=BG_HEADER)
        primary_row.place(x=116, y=26)
        self.lbl_location = tk.Label(
            primary_row,
            text=self._location_heading(self.location) if self.location else "Select a location...",
            font=FONT_LOCATION,
            bg=BG_HEADER,
            fg=NAVY,
        )
        self.lbl_location.pack(side="left")
        self.btn_change = tk.Button(
            primary_row,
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
            command=lambda: self.open_location_manager("primary"),
        )
        self.btn_change.pack(side="left", padx=(4, 0), pady=(4, 0))

        self.lbl_clock = tk.Label(header, text="", font=("Arial", 9, "bold"), bg=BG_HEADER, fg=INK)
        self.lbl_clock.place(relx=1.0, x=-88, y=6, anchor="ne")

        controls = tk.Canvas(header, width=66, height=18, bg=BG_HEADER, highlightthickness=0)
        controls.place(relx=1.0, x=-8, y=4, anchor="ne")
        for index, (symbol, action) in enumerate((("–", self._minimize), ("□", self._toggle_max), ("×", self.root.destroy))):
            tag = f"control{index}"
            x = index * 22
            controls.create_rectangle(x, 0, x + 20, 17, fill="#3F74B5", outline="#1E4A7A", tags=tag)
            controls.create_text(x + 10, 8, text=symbol, fill="#FFFFFF", font=("Arial", 8, "bold"), tags=tag)
            controls.tag_bind(tag, "<Button-1>", lambda _event, callback=action: callback())

        header_links = tk.Frame(header, bg=BG_HEADER)
        header_links.place(relx=1.0, x=-10, y=28, anchor="ne")
        _link_label(header_links, "Settings", lambda: self.show_view("settings"), bg=BG_HEADER, font=FONT_SMALL).pack(side="left")
        tk.Label(header_links, text="|", font=FONT_SMALL, bg=BG_HEADER, fg="#888888").pack(side="left", padx=5)
        _link_label(header_links, "Give Us Your Feedback", self.give_feedback, bg=BG_HEADER, font=FONT_SMALL).pack(side="left")

        self.lbl_updated = tk.Label(header, text="Updated: --", font=FONT_SMALL, bg=BG_HEADER, fg=INK_SOFT)
        self.lbl_updated.place(relx=1.0, x=-10, y=46, anchor="ne")
        self.lbl_unit = tk.Label(header, text=self._unit_label(), font=FONT_SMALL_BOLD, bg=BG_HEADER, fg=NAVY)
        self.lbl_unit.place(relx=1.0, x=-10, y=60, anchor="ne")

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

        self.sidebar = tk.Frame(container, bg=BG_SIDEBAR, width=170, highlightthickness=1, highlightbackground=BORDER)
        self.sidebar.pack(side="left", fill="y", padx=(0, 6))
        self.sidebar.pack_propagate(False)
        self._build_sidebar()

        self.content_area = tk.Frame(container, bg=BG_CONTENT, highlightthickness=1, highlightbackground=BORDER)
        self.content_area.pack(side="right", fill="both", expand=True)

    def _build_sidebar(self) -> None:
        self._nav_buttons: dict[str, NavButton] = {}
        for label, key in MAIN_ITEMS:
            button = NavButton(self.sidebar, label, lambda k=key: self.show_view(k), width=156, height=21)
            button.pack(fill="x", padx=5, pady=1)
            self._nav_buttons[key] = button

        tk.Frame(self.sidebar, bg="#B7CDE4", height=1).pack(fill="x", padx=10, pady=(8, 4))
        quick_header = tk.Canvas(self.sidebar, height=18, bg=BLUE_BOTTOM, highlightthickness=0, bd=0)
        quick_header.pack(fill="x", padx=5)
        quick_header.bind(
            "<Configure>",
            lambda _event: (
                quick_header.delete("bg"),
                _vgradient(quick_header, max(quick_header.winfo_width(), 150), 0, 17, BLUE_TOP, BLUE_BOTTOM, tag="bg"),
                quick_header.tag_lower("bg"),
            ),
        )
        quick_header.create_text(7, 9, text="Quick Links", anchor="w", font=FONT_SMALL_BOLD, fill="#FFFFFF")

        for label, key in QUICK_ITEMS:
            button = NavButton(self.sidebar, label, lambda k=key: self.show_view(k), width=150, height=17, flat=True)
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
            "unit": UNIT_FAHRENHEIT,
            "location": dict(DEFAULT_LOCATION),
            "secondary_location": dict(DEFAULT_SECONDARY_LOCATION),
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
            "secondary_location": self.secondary_location.to_dict() if self.secondary_location else None,
        }
        SETTINGS_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    # ------------------------------------------------------------------ #
    # Threading helpers
    # ------------------------------------------------------------------ #
    def _run_async(self, work, on_done=None, *, quiet: bool = False) -> None:
        """Run ``work`` in a worker thread, deliver its result to ``on_done``.

        Non-quiet tasks are serialised: a call made while another is in flight is
        queued rather than dropped. Quiet tasks still use the queue but never
        overwrite the status bar with their progress.
        """
        if self._busy:
            self._pending.append((work, on_done, quiet))
            if not quiet:
                self._set_status("Queued...")
            return
        self._busy = True
        if not quiet:
            self._set_status("Contacting weather.com...")

        def runner() -> None:
            try:
                self._results.put((on_done, work(), None, quiet))
            except Exception as exc:  # noqa: BLE001 - surfaced to the UI
                self._results.put((on_done, None, exc, quiet))

        threading.Thread(target=runner, daemon=True).start()
        self.root.after(60, self._drain_results)

    def _drain_results(self) -> None:
        try:
            callback, result, error, quiet = self._results.get_nowait()
        except queue.Empty:
            self.root.after(60, self._drain_results)
            return
        self._busy = False
        if error is not None:
            if not quiet:
                self._set_status(f"Error: {error}")
            if not isinstance(error, WeatherError):
                LOGGER.error("Background task failed", exc_info=error)
        if callback is not None:
            callback(result, error)
        if self._pending:
            work, on_done, quiet = self._pending.pop(0)
            self._run_async(work, on_done, quiet=quiet)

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
            ("7-Day Forecast", lambda: self.show_view("daily")),
            ("Local Traffic", lambda: self.show_view("traffic")),
            ("Back to Healthy Living", lambda: self.show_view("healthy")),
            ("Print", lambda: self._set_status("Print is not available in this preview")),
        )
        for index, (text, command) in enumerate(links):
            if index:
                tk.Label(row, text="|", font=FONT_SMALL, bg=BG_CONTENT, fg="#888888").pack(side="left", padx=6)
            _link_label(row, text, command).pack(side="left")
        return row

    def show_view(self, key: str) -> None:
        if key == "update":
            self.update_weather()
            return
        key = {"weather": "healthy", "home": "healthy", "hourly": "healthy", "current": "healthy"}.get(key, key)
        self.active_view = key
        for nav_key, button in self._nav_buttons.items():
            button.set_selected(nav_key == key)
        if key == "healthy":
            self.render_home()
        elif key == "daily":
            self.render_daily()
        elif key == "settings":
            self.render_settings()
        elif key in SECTION_SPECS:
            self.render_submenu(key)
        else:
            self.render_placeholder(key)

    def update_weather(self) -> None:
        """Refresh the forecast and re-sync the selectors with the live site."""
        self.show_view("healthy")
        self.refresh_weather(on_done=lambda: self.check_structure_async(notify=False))

    def _page_columns(self) -> tuple[tk.Frame, tk.Frame]:
        body = tk.Frame(self.content_area, bg=BG_CONTENT)
        body.pack(fill="both", expand=True, padx=6, pady=4)
        left = tk.Frame(body, bg=BG_CONTENT)
        left.pack(side="left", fill="both", expand=True)
        right = tk.Frame(body, bg=BG_CONTENT, width=208)
        right.pack(side="right", fill="y", padx=(6, 0))
        right.pack_propagate(False)
        return left, right

    def _right_rail(self, parent: tk.Widget, *, map_height: int = 150) -> tuple[MapPanel, DetailsPanel]:
        map_panel = MapPanel(parent, self, height=map_height)
        map_panel.pack(fill="x")
        details = DetailsPanel(parent, self)
        details.pack(fill="x", pady=(6, 0))
        self.map_panel = map_panel
        self.details_panel = details
        return map_panel, details

    def render_home(self) -> None:
        self._clear_content()
        left, right = self._page_columns()
        self.current_panel = CurrentPanel(left, self)
        self.current_panel.pack(fill="x")
        self.pollen_panel = PollenPanel(left, self)
        self.pollen_panel.pack(fill="x", pady=(4, 0))
        self.hourly_panel = HourlyPanel(left, self)
        self.hourly_panel.pack(fill="x", pady=(4, 0))
        self._right_rail(right)

    def render_daily(self) -> None:
        self._clear_content()
        self._view_header("Extended Forecasts")
        left, right = self._page_columns()
        tk.Label(left, text=f"7-Day Forecast for {self._location_heading(self.location) if self.location else 'your location'}", font=FONT_SECTION, bg=BG_CONTENT, fg=NAVY).pack(anchor="w")
        table_frame = tk.Frame(left, bg=BG_CONTENT)
        table_frame.pack(fill="x", pady=(4, 0))
        self.daily_table = DailyTable(table_frame, self)
        self.daily_table.pack(fill="x")
        self.daily_table.set_entries(self.daily)
        self._card(left, "Forecast Summary", self._dynamic_lines("story"))
        self._build_links_row(left).pack(anchor="w", pady=(6, 0))
        self._right_rail(right)

    def _card(self, parent: tk.Widget, title: str, lines: list[str], links: list[tuple[str, str]] | None = None) -> tk.Frame:
        card = tk.Frame(parent, bg=BG_CONTENT, highlightthickness=1, highlightbackground=TABLE_LINE)
        card.pack(fill="x", pady=(6, 0))
        header = tk.Canvas(card, height=18, bg=BLUE_BOTTOM, highlightthickness=0, bd=0)
        header.pack(fill="x")

        def paint(_event=None) -> None:
            header.delete("bg")
            width = max(header.winfo_width(), 200)
            _vgradient(header, width, 0, 17, BLUE_TOP, BLUE_BOTTOM, tag="bg")
            header.tag_lower("bg")

        header.bind("<Configure>", paint)
        header.create_text(8, 9, text=title, anchor="w", font=FONT_SMALL_BOLD, fill="#FFFFFF")
        paint()
        body = tk.Frame(card, bg=BG_CONTENT)
        body.pack(fill="x", padx=8, pady=(4, 2))
        for line in lines:
            tk.Label(body, text=line, font=FONT_UI, bg=BG_CONTENT, fg=INK, anchor="w", justify="left", wraplength=330).pack(anchor="w", pady=1)
        if links:
            row = tk.Frame(body, bg=BG_CONTENT)
            row.pack(anchor="w", pady=(2, 2))
            for index, (text, target) in enumerate(links):
                if index:
                    tk.Label(row, text="|", font=FONT_SMALL, bg=BG_CONTENT, fg="#888888").pack(side="left", padx=4)
                _link_label(row, text, lambda value=target: self._handle_link(value)).pack(side="left")
        return card

    def _handle_link(self, target: str) -> None:
        if target.startswith("view:"):
            self.show_view(target[5:])
        elif target == "action:logs":
            self._open_log_folder()
        elif target == "action:watchdog":
            self.check_structure_async(notify=True)
        elif target == "action:update":
            self.update_weather()
        elif target == "action:details":
            self.open_weather_details()
        elif target == "action:hourly":
            self.show_view("fitness")
        elif target.startswith("http"):
            self._open_url(target)
        else:
            self._set_status(target)

    def _dynamic_lines(self, kind: str) -> list[str]:
        current = self.current
        daily = self.daily
        hourly = self.hourly
        city = self.location.city if self.location and self.location.city else "This location"
        if kind == "story":
            lines: list[str] = []
            if current is not None:
                lines.append(
                    f"{city}: {current.phrase or 'N/A'}, {format_temp(current.temperature_c, self.unit)} "
                    f"(feels like {format_temp(current.feels_like_c, self.unit)})."
                )
            if daily:
                lines.append(
                    f"Today: {daily[0].phrase or 'N/A'}, high {format_temp(daily[0].high_c, self.unit)}, "
                    f"low {format_temp(daily[0].low_c, self.unit)}."
                )
            if hourly:
                lines.append(
                    f"Next hours: {hourly[0].time_label}, {format_temp(hourly[0].temperature_c, self.unit)}, "
                    f"precip {hourly[0].precip_chance}%."
                )
            return lines or ["Weather data is loading..."]
        if kind == "current":
            if current is None:
                return ["Weather data is loading..."]
            speed = format_speed(current.wind_speed_kmh, self.unit) if current.wind_speed_kmh is not None else "N/A"
            humidity = f"{current.humidity}%" if current.humidity is not None else "N/A"
            return [
                f"{city}: {current.phrase or 'N/A'}, {format_temp(current.temperature_c, self.unit)}.",
                f"Feels like {format_temp(current.feels_like_c, self.unit)}; humidity {humidity}; wind {current.wind_direction or 'N/A'} {speed}.",
            ]
        if kind == "weekend":
            weekend = [entry for entry in daily if entry.day_label in {"Saturday", "Sunday"}]
            source = weekend or daily[:2]
            if not source:
                return ["Weekend forecast is loading..."]
            return [
                f"{entry.day_label}: {entry.phrase or 'N/A'}, high {format_temp(entry.high_c, self.unit)}, "
                f"low {format_temp(entry.low_c, self.unit)}, precip {entry.precip_chance}%."
                for entry in source
            ]
        if kind == "driving":
            if current is None:
                return ["Road outlook is loading..."]
            return [
                f"Current conditions: {current.phrase or 'N/A'}, {format_temp(current.temperature_c, self.unit)}.",
                f"Visibility: {current.visibility_km:.1f} km." if current.visibility_km is not None else "Visibility: N/A.",
                "Check the hourly forecast before leaving for changing conditions.",
            ]
        if kind == "traffic":
            if current is None:
                return ["Traffic outlook is loading..."]
            return [
                f"Weather in {city}: {current.phrase or 'N/A'}, {format_temp(current.temperature_c, self.unit)}.",
                "No weather-related incidents are available in the desktop client.",
                "Use weather.com for live incidents and closure updates.",
            ]
        return []

    def render_submenu(self, key: str) -> None:
        spec = SECTION_SPECS[key]
        self._clear_content()
        self._view_header(spec["title"])
        left, right = self._page_columns()
        tk.Label(left, text=spec["intro"], font=FONT_UI, bg=BG_CONTENT, fg=INK_SOFT, justify="left", wraplength=340).pack(anchor="w", pady=(0, 2))
        if key in {"maps", "traffic"}:
            self.map_panel = MapPanel(left, self, height=230)
            self.map_panel.pack(fill="x", pady=(4, 0))
        for card in spec["cards"]:
            lines = list(card.get("lines", []))
            if card.get("dynamic"):
                lines = self._dynamic_lines(card["dynamic"]) + lines
            self._card(left, card["title"], lines, card.get("links"))
        if key == "pollen":
            self.pollen_panel = PollenPanel(left, self)
            self.pollen_panel.pack(fill="x", pady=(6, 0))
        elif key == "fitness":
            self.hourly_panel = HourlyPanel(left, self)
            self.hourly_panel.pack(fill="x", pady=(6, 0))
        elif key == "golf":
            table_frame = tk.Frame(left, bg=BG_CONTENT)
            table_frame.pack(fill="x", pady=(6, 0))
            self.daily_table = DailyTable(table_frame, self)
            self.daily_table.pack(fill="x")
            self.daily_table.set_entries(self.daily)
        self._build_links_row(left).pack(anchor="w", pady=(6, 0))
        if key not in {"maps", "traffic"}:
            self._right_rail(right)
        else:
            details = DetailsPanel(right, self)
            details.pack(fill="x")
            self.details_panel = details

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

        tk.Label(body, text="Locations", font=FONT_SECTION, bg=BG_CONTENT, fg=NAVY).pack(anchor="w", pady=(16, 0))
        location_row = tk.Frame(body, bg=BG_CONTENT)
        location_row.pack(fill="x", padx=12, pady=2)
        tk.Label(location_row, text="Primary:", font=FONT_UI_BOLD, bg=BG_CONTENT, fg=INK_SOFT).pack(side="left")
        tk.Label(location_row, text=self._location_heading(self.location) if self.location else "Not set", font=FONT_UI, bg=BG_CONTENT, fg=INK).pack(side="left", padx=4)
        tk.Button(location_row, text="Change", font=FONT_SMALL, bg=BG_BUTTON, command=lambda: self.open_location_manager("primary")).pack(side="left", padx=6)
        secondary_row = tk.Frame(body, bg=BG_CONTENT)
        secondary_row.pack(fill="x", padx=12, pady=2)
        tk.Label(secondary_row, text="Secondary:", font=FONT_UI_BOLD, bg=BG_CONTENT, fg=INK_SOFT).pack(side="left")
        tk.Label(secondary_row, text=self._location_heading(self.secondary_location) if self.secondary_location else "Not set", font=FONT_UI, bg=BG_CONTENT, fg=INK).pack(side="left", padx=4)
        tk.Button(secondary_row, text="Change", font=FONT_SMALL, bg=BG_BUTTON, command=lambda: self.open_location_manager("secondary")).pack(side="left", padx=6)

        tk.Label(body, text="Data & maintenance", font=FONT_SECTION, bg=BG_CONTENT, fg=NAVY).pack(anchor="w", pady=(16, 0))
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
        self.render_home()

    def _apply_current(self) -> None:
        for panel_name in ("current_panel", "details_panel", "pollen_panel", "hourly_panel", "map_panel"):
            panel = getattr(self, panel_name, None)
            if panel is not None and hasattr(panel, "refresh"):
                panel.refresh()

    def open_weather_details(self) -> None:
        current = self.current
        if current is None:
            messagebox.showinfo("Weather Details", "Weather data is still loading.", parent=self.root)
            return
        window = tk.Toplevel(self.root)
        window.title("Weather Details")
        window.geometry("360x330")
        window.configure(bg=BG_SIDEBAR)
        window.transient(self.root)
        window.grab_set()
        tk.Label(window, text=self._location_heading(current.location), font=FONT_SECTION, bg=BG_SIDEBAR, fg=NAVY).pack(anchor="w", padx=16, pady=(12, 4))
        rows = (
            ("Condition", current.phrase or "N/A"),
            ("Temperature", format_temp(current.temperature_c, self.unit)),
            ("Feels like", format_temp(current.feels_like_c, self.unit)),
            ("Humidity", f"{current.humidity}%" if current.humidity is not None else "N/A"),
            ("Wind", f"{current.wind_direction or 'N/A'} {format_speed(current.wind_speed_kmh, self.unit) if current.wind_speed_kmh is not None else 'N/A'}"),
            ("UV Index", f"{current.uv_index} ({current.uv_description})" if current.uv_index is not None else "N/A"),
            ("Barometer", f"{current.pressure_mb:.1f} mb" if current.pressure_mb is not None else "N/A"),
            ("Visibility", f"{current.visibility_km:.1f} km" if current.visibility_km is not None else "N/A"),
            ("Dew Point", format_temp(current.dew_point_c, self.unit)),
            ("Observed", current.observed_at or "N/A"),
        )
        grid = tk.Frame(window, bg=BG_SIDEBAR)
        grid.pack(fill="both", expand=True, padx=16, pady=4)
        grid.columnconfigure(1, weight=1)
        for row, (label, value) in enumerate(rows):
            tk.Label(grid, text=f"{label}:", font=FONT_UI_BOLD, bg=BG_SIDEBAR, fg=INK_SOFT, anchor="w").grid(row=row, column=0, sticky="w", pady=1)
            tk.Label(grid, text=value, font=FONT_UI, bg=BG_SIDEBAR, fg=INK, anchor="w", wraplength=220).grid(row=row, column=1, sticky="w", pady=1)
        tk.Button(window, text="Close", font=FONT_UI_BOLD, bg=BG_BUTTON, command=window.destroy).pack(pady=10)

    def show_defaults(self) -> None:
        messagebox.showinfo(
            "Weather Defaults",
            f"Default location: {DEFAULT_LOCATION['display_name']}\nDefault units: Fahrenheit (°F)",
            parent=self.root,
        )

    def give_feedback(self) -> None:
        self._open_url("https://weather.com/feedback")

    def _open_url(self, url: str) -> None:
        try:
            webbrowser.open(url)
            self._set_status(f"Opened {url}")
        except Exception as exc:  # noqa: BLE001 - browser launch is best effort
            self._set_status(f"Could not open browser: {exc}")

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
    def open_location_manager(self, target: str = "primary") -> None:
        window = tk.Toplevel(self.root)
        window.title("Location Manager" + (" - Secondary" if target == "secondary" else ""))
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
            self.set_location(matches[selection[0]], target=target)
            window.destroy()

        entry.bind("<Return>", lambda _event: search())
        results.bind("<Double-Button-1>", select)

        tk.Button(input_row, text="Search", font=(FONT_SMALL_BOLD), bg=BG_BUTTON, command=search).pack(side="right")
        tk.Button(window, text="Select Location", font=FONT_UI_BOLD, bg=BG_BUTTON, fg=NAVY, command=select).pack(pady=10)

    @staticmethod
    def _location_heading(location: Location) -> str:
        return location.display_name or location.label

    def set_location(self, location: Location, target: str = "primary") -> None:
        if target == "secondary":
            self.secondary_location = location
            self.lbl_secondary_location.configure(text=self._location_heading(location))
            self._save_settings()
            self._set_status(f"Secondary location set to {location.label}")
            return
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
    def refresh_weather(self, on_done=None) -> None:
        if self.location is None:
            self._set_status("No location selected. Use [Change Location] to pick one.")
            return
        location = self.location
        self._weather_token += 1
        token = self._weather_token
        self._set_status("Updating weather...")

        def work():
            return (
                self.client.get_current(location),
                self.client.get_hourly(location, 36),
                self.client.get_daily(location, 7),
            )

        def runner() -> None:
            try:
                self._weather_results.put((token, work(), None, on_done))
            except Exception as exc:  # noqa: BLE001 - surfaced to the UI
                self._weather_results.put((token, None, exc, on_done))

        self._weather_inflight += 1
        threading.Thread(target=runner, daemon=True).start()
        self._schedule_weather_drain()

    def _schedule_weather_drain(self) -> None:
        try:
            self.root.after(60, self._drain_weather)
        except tk.TclError:  # root destroyed while a request was in flight
            pass

    def _drain_weather(self) -> None:
        try:
            token, result, error, on_done = self._weather_results.get_nowait()
        except queue.Empty:
            if self._weather_inflight:
                self._schedule_weather_drain()
            return
        self._weather_inflight -= 1
        if token == self._weather_token:
            if error is not None:
                self._set_status(f"Weather request failed: {error}")
                if not isinstance(error, WeatherError):
                    LOGGER.error("Weather request failed", exc_info=error)
            else:
                self.current, self.hourly, self.daily = result
                observed = self.current.observed_at or datetime.now().strftime("%I:%M %p").lstrip("0")
                self.lbl_updated.configure(text=f"Updated: {observed}")
                self._set_status(f"Updated for {self._location_heading(self.location) if self.location else 'your location'}")
                self.show_view(self.active_view)
            if on_done is not None:
                on_done()
        if self._weather_inflight or not self._weather_results.empty():
            self._schedule_weather_drain()

    # ------------------------------------------------------------------ #
    # Structure watchdog
    # ------------------------------------------------------------------ #
    def check_structure_async(self, notify: bool = False) -> None:
        if self._structure_running:
            return
        self._structure_running = True
        location_id = self.location.place_id if self.location and self.location.place_id else "USNY0996"

        def done(sync, error) -> None:
            self._structure_running = False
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

        self._run_async(lambda: self.client.sync_structure(location_id), done, quiet=True)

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
