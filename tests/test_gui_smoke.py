"""Headless smoke tests for the Tkinter interface.

Skipped automatically when no display is available (CI without Xvfb). Run with::

    xvfb-run -a pytest tests/test_gui_smoke.py -v
"""

from __future__ import annotations

import time
import tkinter as tk

import pytest

from tests.conftest import (
    ANCHORS_BY_PAGE,
    FakeResponse,
    FakeSession,
    api_rules,
    build_page_html,
    load_fixture,
)
from weather_scraper import WeatherChannelClient

pytestmark = pytest.mark.gui


@pytest.fixture
def tk_root():
    try:
        root = tk.Tk()
    except tk.TclError as exc:  # pragma: no cover - no display
        pytest.skip(f"no display available: {exc}")
    root.withdraw()
    yield root
    root.destroy()


@pytest.fixture
def gui(tk_root, tmp_path, api_payloads, monkeypatch):
    import json

    import weather_desktop
    from weather_scraper import load_config

    monkeypatch.setattr(weather_desktop, "SETTINGS_PATH", tmp_path / "config" / "user_settings.json")
    monkeypatch.setattr(WeatherChannelClient, "discover_api_key", lambda self: None)
    monkeypatch.setattr(weather_desktop.EuropeMap, "_start_tile_load", lambda self, key, width, height: None)
    pages = {
        "today": load_fixture("weather_today_ok.html"),
        "hourbyhour": build_page_html("hourbyhour", ANCHORS_BY_PAGE["hourbyhour"]),
        "tenday": build_page_html("tenday", ANCHORS_BY_PAGE["tenday"]),
    }
    config_path = tmp_path / "selectors.json"
    config_path.write_text(json.dumps(load_config(), indent=2), encoding="utf-8")
    rules = api_rules(api_payloads, pages)
    rules["/weather/today/"] = FakeResponse(text=load_fixture("weather_today_ok.html"))
    client = WeatherChannelClient(
        session=FakeSession(rules=rules),
        config_path=config_path,
        log_dir=tmp_path / "logs",
    )
    app = weather_desktop.WeatherChannelDesktop(tk_root, client=client)
    return app


def test_window_uses_xp_luna_colours(gui):
    assert gui.root.cget("bg") == "#D6E3F7"


def test_sidebar_matches_weather_com_sections(gui):
    assert set(gui._nav_buttons) == {
        "news",
        "daily",
        "maps",
        "travel",
        "healthy",
        "family",
        "sports",
        "fun",
        "downloads",
        "traffic",
        "driving",
        "business",
        "pollen",
        "fitness",
        "golf",
        "settings",
        "update",
    }
    assert gui._nav_buttons["healthy"].cget("text").strip() == "Healthy Living"
    assert gui._nav_buttons["news"].cget("text").strip() == "Weather News"


def test_update_weather_sits_below_settings(gui):
    labels = [gui._nav_buttons[key].cget("text").strip() for key in gui._nav_buttons]
    assert labels[-2:] == ["Settings", "Update Weather"]


def test_update_weather_button_refreshes_forecast(gui):
    gui._nav_buttons["update"].invoke()
    assert gui.active_view == "healthy"
    assert gui.lbl_status.cget("text") != "Ready"


def test_weather_refresh_finishes_while_structure_check_is_busy(gui):
    gui._busy = True  # simulate a slow structure check holding the generic queue
    gui.refresh_weather()
    for _ in range(100):
        gui._drain_weather()
        if gui.current is not None:
            break
        time.sleep(0.01)
    assert gui.current is not None
    assert gui.lbl_status.cget("text").startswith("Updated for")
    assert gui._busy is True


def test_every_submenu_renders_without_error(gui):
    for key in gui._nav_buttons:
        if key == "update":
            continue
        gui.show_view(key)
        gui.root.update_idletasks()
        assert gui.active_view == key
        assert gui.content_area.winfo_children()


def test_home_has_current_pollen_hourly_map_and_details(gui):
    gui.show_view("healthy")
    gui.root.update_idletasks()
    assert gui.current_panel.winfo_exists()
    assert gui.pollen_panel.winfo_exists()
    assert gui.hourly_panel.winfo_exists()
    assert gui.map_panel.winfo_exists()
    assert gui.details_panel.winfo_exists()
    assert gui.hourly_panel.TABS == ("36 Hour", "2 Day", "Weekend")
    assert not hasattr(gui, "ad_panel")


def test_hourly_tabs_switch(gui):
    gui.show_view("healthy")
    gui.root.update_idletasks()
    for tab in gui.hourly_panel.TABS:
        gui.hourly_panel.set_tab(tab)
        assert gui.hourly_panel.tab == tab


def test_hourly_tab_clicks_work_in_both_directions(gui):
    gui.root.deiconify()
    gui.show_view("healthy")
    gui.root.update()
    panel = gui.hourly_panel

    def click(name: str) -> None:
        for item in panel.header.find_all():
            if panel.header.type(item) != "text" or panel.header.itemcget(item, "text") != name:
                continue
            x, y = panel.header.coords(item)
            panel.header.event_generate("<Button-1>", x=int(x), y=int(y))
            gui.root.update()
            return
        raise AssertionError(f"tab not found: {name}")

    for name in ("2 Day", "Weekend", "36 Hour", "2 Day", "36 Hour", "Weekend", "36 Hour"):
        click(name)
        assert panel.tab == name


def test_hourly_36_hour_pages_with_arrows(gui):
    gui.hourly = gui.client.get_hourly(gui.location, 3) * 12
    gui.show_view("healthy")
    gui.root.update_idletasks()
    panel = gui.hourly_panel
    assert panel.PAGE_SIZE == 6
    assert len(panel.body.winfo_children()) == 6
    assert panel.prev_button.enabled is False
    assert panel.next_button.enabled is True
    panel.next_page()
    assert panel.page == 1
    assert panel.prev_button.enabled is True
    for _ in range(10):
        panel.next_page()
    assert panel.page == 5
    assert panel.next_button.enabled is False
    panel.previous_page()
    assert panel.page == 4
    panel.set_tab("2 Day")
    assert panel.page == 0
    assert panel.prev_button.enabled is False
    assert panel.next_button.enabled is False


def test_current_panel_uses_loaded_weather(gui, api_payloads):
    gui.current = gui.client.get_current(gui.location)
    gui.hourly = gui.client.get_hourly(gui.location, 3)
    gui.daily = gui.client.get_daily(gui.location, 3)
    gui.show_view("healthy")
    gui.root.update_idletasks()
    assert "Partly Cloudy" in gui.current_panel.condition_label.cget("text")
    assert gui.current_panel.temp_label.cget("text") != "--"
    assert gui.current_panel.feels_label.cget("text").startswith("Feels Like:")


def test_daily_table_has_seven_columns(gui, api_payloads):
    gui.daily = gui.client.get_daily(gui.location, 7)
    gui.show_view("daily")
    gui.root.update_idletasks()
    assert gui.daily_table.COL_W == 54
    assert len(gui.daily_table.entries) == len(gui.daily)


def test_map_and_forecast_use_the_primary_location(gui):
    from weather_scraper import Location

    location = Location.from_dict({"display_name": "Santiago", "place_id": "p1", "country": "Chile"})
    gui.location = location
    gui.show_view("healthy")
    gui.root.update_idletasks()
    assert gui.map_panel.map.app.location is location
    assert gui.current_panel.app.location is location
    gui.show_view("daily")
    gui.root.update_idletasks()

    def labels(widget):
        for child in widget.winfo_children():
            if isinstance(child, tk.Label):
                yield child
            yield from labels(child)

    assert any("Santiago" in label.cget("text") for label in labels(gui.content_area))


def test_weather_alias_renders_home(gui):
    gui.show_view("weather")
    gui.root.update_idletasks()
    assert gui.active_view == "healthy"
    assert gui._nav_buttons["healthy"]._selected


def test_unit_toggle_switches_celsius_and_fahrenheit(gui):
    gui.show_view("settings")
    gui.unit_var.set("F")
    gui.apply_unit_change()
    assert gui.unit == "F"
    assert gui.lbl_unit.cget("text") == "°F"
    gui.unit_var.set("C")
    gui.apply_unit_change()
    assert gui.lbl_unit.cget("text") == "°C"


def test_set_location_updates_header_and_persists(gui, api_payloads):
    from weather_scraper import Location

    gui.set_location(Location.from_dict({"display_name": "Santiago", "place_id": "p1", "country": "Chile"}))
    assert "Santiago" in gui.lbl_location.cget("text")
    import json

    import weather_desktop

    saved = json.loads(weather_desktop.SETTINGS_PATH.read_text())
    assert saved["location"]["display_name"] == "Santiago"


def test_set_secondary_location_updates_header_and_persists(gui, api_payloads):
    from weather_scraper import Location

    gui.set_location(Location.from_dict({"display_name": "Barcelona", "place_id": "p2", "country": "Spain"}), target="secondary")
    assert "Barcelona" in gui.lbl_secondary_location.cget("text")
    import json

    import weather_desktop

    saved = json.loads(weather_desktop.SETTINGS_PATH.read_text())
    assert saved["secondary_location"]["display_name"] == "Barcelona"


def test_minimize_choice_can_be_remembered(gui, monkeypatch):
    import json

    import weather_desktop

    gui.minimize_mode = "ask"
    calls: list[str] = []
    monkeypatch.setattr(gui, "_ask_minimize_mode", lambda: ("tray", True))
    monkeypatch.setattr(gui, "_minimize_to_tray", lambda: calls.append("tray"))
    gui._minimize()
    assert calls == ["tray"]
    assert gui.minimize_mode == "tray"
    saved = json.loads(weather_desktop.SETTINGS_PATH.read_text())
    assert saved["minimize_mode"] == "tray"


def test_minimize_choice_without_remember_keeps_asking(gui, monkeypatch):
    gui.minimize_mode = "ask"
    calls: list[str] = []
    monkeypatch.setattr(gui, "_ask_minimize_mode", lambda: ("taskbar", False))
    monkeypatch.setattr(gui.root, "iconify", lambda: calls.append("iconify"))
    gui._minimize()
    assert calls == ["iconify"]
    assert gui.minimize_mode == "ask"


def test_minimize_cancel_keeps_window_visible(gui, monkeypatch):
    gui.minimize_mode = "ask"
    calls: list[str] = []
    monkeypatch.setattr(gui, "_ask_minimize_mode", lambda: None)
    monkeypatch.setattr(gui.root, "iconify", lambda: calls.append("iconify"))
    gui._minimize()
    assert calls == []


def test_minimize_to_tray_hides_window_and_starts_polling(gui, monkeypatch):
    class FakeTray:
        visible = False

        def start(self):
            self.visible = True
            return True

        def stop(self):
            self.visible = False

    gui.tray = FakeTray()
    calls: list[str] = []
    monkeypatch.setattr(gui.root, "withdraw", lambda: calls.append("withdraw"))
    monkeypatch.setattr(gui, "_poll_tray_commands", lambda: calls.append("poll"))
    gui._minimize_to_tray()
    assert calls == ["withdraw", "poll"]
    assert gui.tray.visible is True


def test_tray_restore_shows_window_again(gui, monkeypatch):
    class FakeTray:
        visible = True

        def stop(self):
            self.visible = False

    gui.tray = FakeTray()
    calls: list[str] = []
    monkeypatch.setattr(gui.root, "deiconify", lambda: calls.append("deiconify"))
    monkeypatch.setattr(gui.root, "lift", lambda: calls.append("lift"))
    monkeypatch.setattr(gui.root, "focus_force", lambda: calls.append("focus"))
    gui._restore_from_tray()
    assert gui.tray.visible is False
    assert calls == ["deiconify", "lift", "focus"]


def test_settings_minimize_behavior_persists(gui):
    import json

    import weather_desktop

    gui.show_view("settings")
    gui.root.update_idletasks()
    gui.minimize_var.set("tray")
    gui.apply_minimize_change()
    assert gui.minimize_mode == "tray"
    saved = json.loads(weather_desktop.SETTINGS_PATH.read_text())
    assert saved["minimize_mode"] == "tray"
    assert gui._load_settings()["minimize_mode"] == "tray"


def test_location_manager_opens_and_closes(gui):
    before = len(gui.root.winfo_children())
    gui.open_location_manager()
    gui.root.update_idletasks()
    toplevels = [w for w in gui.root.winfo_children() if isinstance(w, tk.Toplevel)]
    assert toplevels, "location manager window was not created"
    for window in toplevels:
        window.destroy()
    assert len(gui.root.winfo_children()) == before


def test_icon_set_is_loaded(gui):
    assert len(gui.icons) >= 14
    assert "sunny" in gui.icons
    assert gui.icons["sunny"].width() == 48


def test_first_run_uses_verona_barcelona_and_healthy_living(gui):
    assert gui.location is not None
    assert "Verona" in gui.lbl_location.cget("text")
    assert "Barcelona" in gui.lbl_secondary_location.cget("text")
    assert gui.unit == "F"
    assert gui.active_view == "healthy"
    assert gui._nav_buttons["healthy"].cget("text").strip() == "Healthy Living"
