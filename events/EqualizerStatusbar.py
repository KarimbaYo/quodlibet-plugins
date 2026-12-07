# Copyright 2010 Steven Robertson
#           2012 Christoph Reiter
#           2017 Nick Boultbee
#           2018 Olli Helin
#           2026 Yoann Guerin
#
# This program is free software; you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation; either version 2 of the License, or
# (at your option) any later version.

"""
Equalizer plugin with statusbar integration.
Provides a toggle button with context menu for preset selection.
Replaces the original Equalizer plugin - do not use both simultaneously.
"""

from gi.repository import Gtk, GObject

from quodlibet import _
from quodlibet import app
from quodlibet import config
from quodlibet.qltk import Button, Icons
from quodlibet.plugins.events import EventPlugin
from quodlibet.util import print_e, print_w, print_d

import ast
import math
import cairo


# =============================================================================
# PRESET DEFINITIONS
# =============================================================================

CONFIG_AUTO_GAIN = "auto_gain_compensation"
CONFIG_PRESETS_KEY = "equalizer_presets_v2" # Nouvelle clé pour le nouveau format
CONFIG_OLD_KEY = "equalizer_levels"         # Ancienne clé

PRESET_BANDS = [
    50, 100, 156, 220, 311, 440, 622, 880, 1250, 1750, 2500, 3500, 5000, 10000, 20000,
]

PRESETS = {
    "flat": (_("Flat"), [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]),
    "live": (_("Live"), [-9.0, -5.5, 0.0, 1.5, 2.0, 3.5, 3.5, 3.5, 3.5, 3.5, 3.5, 3.5, 3.0, 1.5, 2.0]),
    "full_bass_treble": (_("Full Bass & Treble"), [5.0, 5.0, 3.5, 2.5, 0.0, -7.0, -14.0, -10.0, -10.0, -8.0, 1.0, 1.0, 5.0, 7.5, 9.5]),
    "club": (_("Club"), [0.0, 0.0, 0.0, 0.0, 3.5, 3.5, 3.5, 3.5, 3.5, 3.5, 3.5, 2.5, 2.5, 0.0, 0.0]),
    "large_hall": (_("Large Hall"), [7.0, 7.0, 7.0, 3.5, 3.0, 3.0, 3.0, 1.5, 0.0, -2.0, -3.5, -6.0, -9.0, -1.0, 0.0]),
    "party": (_("Party"), [5.0, 5.0, 5.0, 3.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 2.5, 5.0]),
    "rock": (_("Rock"), [5.5, 2.5, 2.5, -8.5, -10.5, -11.0, -16.0, -14.5, -6.5, -5.5, -3.0, 3.0, 6.5, 7.0, 7.0]),
    "soft": (_("Soft"), [3.0, 3.0, 1.0, 1.0, 0.0, -2.5, -5.0, 1.5, 0.0, 1.0, 3.0, 3.0, 6.0, 8.0, 8.0]),
    "full_bass": (_("Full Bass"), [-16.0, -16.0, 6.5, 6.5, 6.0, 5.5, 4.5, 1.0, 1.0, 1.0, -8.0, -10.0, -16.0, -16.0, -20.5]),
    "classical": (_("Classical"), [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, -21.0, -21.0, -27.0]),
    "reggae": (_("Reggae"), [0.0, 0.0, 0.0, 0.0, 0.0, -4.5, -10.0, -6.0, 0.5, 1.0, 2.0, 4.0, 4.0, 0.0, 0.0]),
    "headphones": (_("Headphones"), [3.0, 3.0, 7.0, 7.0, 3.0, -1.0, -6.5, -6.0, -4.5, -4.0, 1.0, 1.0, 6.0, 8.0, 9.0]),
    "soft_rock": (_("Soft Rock"), [3.0, 3.0, 3.0, 1.5, 1.5, 1.5, 0.0, -3.5, -8.0, -7.0, -10, -9.0, -6.5, 1.5, 6.0]),
    "full_treble": (_("Full Treble"), [5.0, -18.5, -18.5, -18.5, -18.5, -10.0, -8.0, -6.5, 1.5, 1.5, 1.5, 8.5, 10.5, 10.5, 10.5]),
    "dance": (_("Dance"), [6.0, 4.0, 4.0, 1.5, 1.5, 1.5, 0.0, 0.0, 0.0, 1.0, -10.5, -14.0, -15.0, -7.0, 0.0]),
    "pop": (_("Pop"), [-3.5, 1.0, 2.0, 3.0, 5.0, 5.5, 6.5, 5.0, 3.0, 1.5, 0.0, -2.5, -5.0, -5.0, -3.0]),
    "techno": (_("Techno"), [5.0, 4.0, 4.0, 3.0, 0.0, -4.5, -10.0, -9.0, -8.0, -5.5, -1.5, 3.0, 6.0, 6.0, 6.0]),
    "ska": (_("Ska"), [-4.5, -8.0, -9.0, -8.5, -8.0, -6.0, 0.0, 1.5, 2.5, 2.5, 3.0, 3.0, 6.0, 6.0, 6.0]),
    "laptop": (_("Laptop"), [-1, -1, -1, -1, -5, -10, -18, -15, -10, -5, -5, -5, -5, 0, 0]),
}


# =============================================================================
# UTILITY FUNCTIONS
# =============================================================================

def interp_bands(src_band, target_band, src_gain):
    """
    Linear interpolation from one band to another.
    All lists must be sorted.
    """
    gain = []
    for i, b in enumerate(target_band):
        if b in src_band:
            gain.append(src_gain[i])
            continue
        idx = sorted(src_band + [b]).index(b)
        idx = min(max(idx, 1), len(src_band) - 1)
        x1, x2 = src_band[idx - 1 : idx + 1]
        y1, y2 = src_gain[idx - 1 : idx + 1]
        g = y1 + ((y2 - y1) * (b - x1)) / float(x2 - x1)
        gain.append(min(12.0, g))
    return gain


def get_config():
    """
    Retrieve and migrate equalizer configuration.
    Returns a dict: { "PresetName": {"gains": [...], "keywords": "", "tag_field": "genre"} }
    """
    presets = {}

    # 1. Try to load new format
    try:
        config_str = config.get("plugins", CONFIG_PRESETS_KEY, "{}")
        presets = ast.literal_eval(config_str)
        if not isinstance(presets, dict):
            raise ValueError("Wrong type")
        # Validate structure (basic check)
        for name, data in presets.items():
            if not isinstance(data, dict) or "gains" not in data:
                raise ValueError("Malformed entry")
    except (config.Error, ValueError, SyntaxError):
        # If new format fails, try to migrate old format
        try:
            old_str = config.get("plugins", CONFIG_OLD_KEY, "[]")
            old_data = ast.literal_eval(old_str)

            if isinstance(old_data, list) and len(old_data) > 0:
                # Old format was likely just a list of gains for "Current" or a dict of lists
                if isinstance(old_data, list):
                    # Old simple list -> Migrate to "Current"
                    presets["Current"] = {"gains": old_data, "keywords": "", "tag_field": "genre"}
                elif isinstance(old_data, dict):
                    # Old dict of lists -> Migrate each
                    for k, v in old_data.items():
                        if isinstance(v, list):
                            presets[k] = {"gains": v, "keywords": "", "tag_field": "genre"}

                # Save migrated data immediately
                config.set("plugins", CONFIG_PRESETS_KEY, str(presets))
                # Optional: Clean old key? Maybe keep it for backup for now.
                print_w("Equalizer: Configuration migrated to new format.")
            else:
                presets = {} # Start fresh
        except Exception:
            presets = {}

    # 2. Auto-import defaults if no custom presets exist (First Run)
    if not presets:
        print_w("Equalizer: First run detected. Importing default presets.")
        for key, (name, gains) in PRESETS.items():
            # Skip 'flat' as it's implicit, or include it? Let's include all except flat to encourage tuning
            if key == "flat":
                continue
            presets[key] = {
                "gains": gains,
                "keywords": "",
                "tag_field": "genre"
            }
        # Save the imported defaults
        config.set("plugins", CONFIG_PRESETS_KEY, str(presets))

    return presets


def get_eq_visualization(gain_values, num_bars=8):
    """
    Generate a compact ASCII/Unicode visualization of the EQ curve.
    """
    if not gain_values:
        return ""

    blocks = ["▁", "▂", "▃", "▄", "▅", "▆", "▇", "█"]
    num_blocks = len(blocks)

    # Sample evenly across the spectrum
    total_bands = len(gain_values)
    sampled_gains = []

    for i in range(num_bars):
        if total_bands == 1:
            idx = 0
        else:
            idx = int((i / (num_bars - 1)) * (total_bands - 1))
        idx = max(0, min(idx, total_bands - 1))
        sampled_gains.append(gain_values[idx])

    # Find min and max of THIS preset for vertical normalization
    min_gain = min(sampled_gains)
    max_gain = max(sampled_gains)
    range_gain = max_gain - min_gain

    visualization = []
    for gain in sampled_gains:
        if range_gain == 0:
            # All bands are equal, use middle block
            block_idx = num_blocks // 2
        else:
            # Normalize relative to this preset's range
            normalized = (gain - min_gain) / range_gain
            block_idx = int(normalized * (num_blocks - 1))
            block_idx = max(0, min(num_blocks - 1, block_idx))

        visualization.append(blocks[block_idx])

    return "".join(visualization)


# =============================================================================
# INSTRUMENT DATA & SPECTRUM VIEW WIDGET
# =============================================================================

# Definition of instruments: (Name, F1, F2, F3, F4, Color(R,G,B))
# F1: Fade-in start, F2: Full opacity start, F3: Full opacity end, F4: Fade-out end
INSTRUMENT_SETS = {
    "standard": [
        (_("Sub-Bass"), 20, 40, 60, 100, (0.7, 0.85, 0.95)),
        (_("Kick Impact"), 40, 60, 100, 250, (0.75, 0.8, 0.95)),
        (_("Bass Line"), 80, 120, 400, 800, (0.75, 0.9, 0.75)),
        (_("Body & Warmth"), 150, 250, 500, 1000, (0.85, 0.95, 0.75)),
        (_("Guitars & Keys"), 200, 400, 2000, 4000, (1.0, 0.95, 0.75)),
        (_("Snare & Clap"), 250, 600, 3000, 6000, (1.0, 0.85, 0.7)),
        (_("Lead Vocals"), 300, 800, 4000, 8000, (1.0, 0.75, 0.75)),
        (_("Clarity"), 2000, 4000, 7000, 10000, (0.95, 0.75, 0.9)),
        (_("Cymbals"), 4000, 7000, 12000, 18000, (0.85, 0.85, 0.85)),
        (_("Air"), 10000, 12000, 16000, 20000, (0.7, 0.95, 0.95)),
    ],
    "rock": [
        (_("Kick Sub"), 30, 50, 80, 150, (0.7, 0.85, 0.95)),
        (_("Electric Bass"), 50, 100, 600, 1500, (0.75, 0.9, 0.75)),
        (_("Low-Mid Guitars"), 150, 250, 500, 800, (0.85, 0.95, 0.75)),
        (_("Guitar Bite"), 1000, 2000, 3500, 5000, (1.0, 0.95, 0.75)),
        (_("Snare Body"), 150, 200, 400, 800, (1.0, 0.85, 0.7)),
        (_("Snare Crack"), 2000, 3000, 5000, 7000, (1.0, 0.75, 0.75)),
        (_("Rock Vocals"), 400, 1000, 3000, 6000, (0.95, 0.75, 0.9)),
        (_("Kick Click"), 2000, 3500, 5000, 8000, (0.85, 0.75, 0.95)),
        (_("Overheads"), 3000, 5000, 10000, 15000, (0.85, 0.85, 0.85)),
        (_("Room Air"), 8000, 12000, 16000, 20000, (0.7, 0.95, 0.95)),
    ],
    "electro": [
        (_("Deep Sub"), 20, 35, 50, 80, (0.7, 0.85, 0.95)),
        (_("Club Kick"), 50, 80, 150, 300, (0.75, 0.8, 0.95)),
        (_("Bass Growl"), 80, 200, 800, 2000, (0.75, 0.9, 0.75)),
        (_("Synth Pads"), 200, 500, 2500, 6000, (0.85, 0.95, 0.75)),
        (_("Lead Synth"), 400, 1000, 4000, 8000, (1.0, 0.95, 0.75)),
        (_("Percs / Toms"), 150, 400, 2000, 5000, (1.0, 0.85, 0.7)),
        (_("Vocal Chops"), 600, 1200, 4000, 7000, (1.0, 0.75, 0.75)),
        (_("FX / Risers"), 1000, 3000, 8000, 15000, (0.95, 0.75, 0.9)),
        (_("Hi-Hats"), 5000, 8000, 12000, 18000, (0.85, 0.85, 0.85)),
        (_("Top Shine"), 12000, 15000, 18000, 22000, (0.7, 0.95, 0.95)),
    ],
    "classical": [
        (_("Timpani & Low Brass"), 30, 60, 150, 400, (0.7, 0.85, 0.95)),
        (_("Double Basses"), 40, 80, 200, 500, (0.75, 0.8, 0.95)),
        (_("Cellos & Bassoons"), 100, 200, 600, 1200, (0.75, 0.9, 0.75)),
        (_("Horns & Violas"), 200, 400, 1000, 3000, (0.85, 0.95, 0.75)),
        (_("Woodwinds"), 400, 800, 3000, 7000, (1.0, 0.95, 0.75)),
        (_("Violins Section"), 600, 1200, 5000, 10000, (1.0, 0.85, 0.7)),
        (_("Trumpets & Oboes"), 1000, 2000, 4000, 8000, (1.0, 0.75, 0.75)),
        (_("Flutes & Piccolos"), 2000, 4000, 8000, 12000, (0.95, 0.75, 0.9)),
        (_("Harps & Percs"), 3000, 6000, 12000, 18000, (0.85, 0.85, 0.85)),
        (_("Orchestral Air"), 10000, 13000, 17000, 22000, (0.7, 0.95, 0.95)),
    ],
    "voice": [
        (_("Low-End Rumble"), 20, 50, 80, 120, (0.7, 0.85, 0.95)),
        (_("Chest Resonance"), 100, 150, 250, 400, (0.75, 0.9, 0.75)),
        (_("Muddiness"), 300, 400, 600, 800, (0.85, 0.95, 0.75)),
        (_("Nasal Range"), 800, 1000, 1500, 2000, (1.0, 0.95, 0.75)),
        (_("Articulation"), 2000, 3000, 4000, 5000, (1.0, 0.85, 0.7)),
        (_("Sibilance (S/T)"), 5000, 6000, 8000, 9000, (1.0, 0.75, 0.75)),
        (_("Voice Presence"), 4000, 7000, 10000, 12000, (0.95, 0.75, 0.9)),
        (_("Background Music"), 100, 500, 3000, 8000, (0.85, 0.8, 0.95)),
        (_("Phone Effect"), 400, 800, 2000, 3500, (0.85, 0.85, 0.85)),
        (_("Breath Air"), 12000, 14000, 17000, 20000, (0.7, 0.95, 0.95)),
    ],
}

# Nom affiché pour chaque set dans le menu déroulant
SET_DISPLAY_NAMES = {
    "standard": _("Standard (General)"),
    "rock": _("Rock / Metal"),
    "electro": _("Electronic / DJ"),
    "classical": _("Classical / Orchestral"),
    "voice": _("Voice / Podcast"),
}

class EqSpectrumView(Gtk.DrawingArea):
    """
    Stacked instrument bands with selectable sets.
    """

    def __init__(self, min_freq=20.0, max_freq=20000.0, slider_freqs=None, set_name="standard"):
        super().__init__()
        self.min_freq = min_freq
        self.max_freq = max_freq
        self.slider_freqs = slider_freqs or []
        self.current_set_name = set_name

        # Update height based on the number of items in the selected set
        num_items = len(INSTRUMENT_SETS.get(set_name, []))
        self.set_size_request(-1, max(1, num_items) * 16)

        self.connect("draw", self.on_draw)

    def on_draw(self, widget, cr):
        alloc = widget.get_allocation()
        width = alloc.width
        height = alloc.height

        cr.set_source_rgba(1, 1, 1, 0)
        cr.paint()

        # Get current instrument list
        instruments = INSTRUMENT_SETS.get(self.current_set_name, INSTRUMENT_SETS["standard"])
        num_instruments = len(instruments)
        if num_instruments == 0: return

        row_height = height / num_instruments
        row_margin = 1

        def freq_to_x(freq):
            if self.max_freq <= self.min_freq: return 0
            if freq <= self.min_freq: return 0.0
            if freq >= self.max_freq: return float(width)
            log_min = math.log(self.min_freq)
            log_max = math.log(self.max_freq)
            log_freq = math.log(freq)
            ratio = (log_freq - log_min) / (log_max - log_min)
            return max(0, min(width, ratio * width))

        # 1. Draw Vertical Guide Lines (Sliders positions)
        cr.set_source_rgba(0.5, 0.5, 0.5, 0.3)
        cr.set_line_width(1)
        cr.set_dash([2, 2])
        for freq in self.slider_freqs:
            x = freq_to_x(freq)
            cr.move_to(x, 0)
            cr.line_to(x, height)
            cr.stroke()
        cr.set_dash([])

        # 2. Draw Instrument Bands
        for i, (name, f1, f2, f3, f4, color) in enumerate(instruments):
            r, g, b = color

            y_start = i * row_height + row_margin
            y_center = y_start + (row_height / 2)
            row_h = row_height - (2 * row_margin)

            x1 = freq_to_x(f1)
            x2 = freq_to_x(f2)
            x3 = freq_to_x(f3)
            x4 = freq_to_x(f4)

            if x4 < 0 or x1 > width: continue

            start_pixel = max(0, int(x1))
            end_pixel = min(width, int(x4) + 1)
            if end_pixel - start_pixel < 1: continue

            for x in range(start_pixel, end_pixel):
                if width == 0: continue
                ratio = x / width
                freq_at_x = self.min_freq * math.exp(ratio * math.log(self.max_freq / self.min_freq))

                alpha = 0.0
                if f2 <= freq_at_x <= f3:
                    alpha = 0.8
                elif f1 <= freq_at_x < f2:
                    alpha = 0.8 * ((freq_at_x - f1) / (f2 - f1))
                elif f3 < freq_at_x <= f4:
                    alpha = 0.8 * ((f4 - freq_at_x) / (f4 - f3))

                if alpha > 0.05:
                    cr.set_source_rgba(r, g, b, alpha)
                    cr.rectangle(x, y_start, 1, row_h)
                    cr.fill()

            # Draw Text Label
            cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL)
            cr.set_font_size(row_h)
            extents = cr.text_extents(name)
            text_w = extents[2]

            ideal_x = (x2 + x3) / 2 - text_w / 2
            padding = 2
            min_text_x = x1 + padding
            max_text_x = x4 - text_w - padding

            final_x = ideal_x
            if final_x < min_text_x: final_x = min_text_x
            if final_x > max_text_x: final_x = max_text_x

            if (max_text_x - min_text_x) > 10 and final_x >= 0 and (final_x + text_w) <= width:
                cr.set_source_rgba(0, 0, 0, 0.9)
                text_y = y_center + (extents[3] / 2) - 2
                cr.move_to(final_x, text_y)
                cr.show_text(name)


# =============================================================================
# STATUSBAR WIDGET: ToggledEqualizerMenu
# =============================================================================

class ToggledEqualizerMenu(Gtk.Box):
    """
    A toggle button with a menu button for equalizer preset selection.
    Mimics the design of ToggledPlayOrderMenu from playorder.py.
    """

    __gsignals__ = {
        "toggled": (GObject.SignalFlags.RUN_LAST, None, ()),
        "changed": (GObject.SignalFlags.RUN_LAST, None, (str,)),
    }

    def __init__(self, enabled=False, tooltip=None):
        super().__init__()
        self.__inhibit = True

        context = self.get_style_context()
        context.add_class(Gtk.STYLE_CLASS_LINKED)

        from quodlibet.qltk.x import (
            SymbolicIconImage,
            RadioMenuItem,
            SeparatorMenuItem,
            HighlightToggleButton,
        )
        from quodlibet.qltk.menubutton import MenuButton
        from quodlibet import qltk

        self._toggle_button = HighlightToggleButton(
            image=SymbolicIconImage(Icons.AUDIO_CARD, Gtk.IconSize.SMALL_TOOLBAR)
        )

        if tooltip:
            self._toggle_button.set_tooltip_text(tooltip)

        self._toggle_button.set_active(enabled)
        self._toggle_button.show_all()
        qltk.remove_padding(self._toggle_button)
        self._toggle_button.set_size_request(26, 26)
        self.pack_start(self._toggle_button, True, True, 0)

        def forward_signal(*args):
            if not self.__inhibit:
                self.emit("toggled")

        self._toggle_button.connect("toggled", forward_signal)

        arrow = MenuButton(arrow=True, down=False)
        arrow.show_all()
        arrow.set_size_request(20, 26)
        qltk.remove_padding(arrow)
        self.pack_start(arrow, True, True, 0)
        self._menu_button = arrow

        self.__current_preset = "flat"
        self.__presets = {}
        self.__rebuild_menu()
        self.__inhibit = False

    @property
    def enabled(self):
        return self._toggle_button.get_active()

    @enabled.setter
    def enabled(self, value):
        self.__inhibit = True
        self._toggle_button.set_active(bool(value))
        if not self.__inhibit:
            self.emit("toggled")
        self.__inhibit = False

    @property
    def presets(self):
        return self.__presets

    @presets.setter
    def presets(self, values):
        self.__presets = values
        if self.__current_preset not in self.__presets and self.__current_preset != "flat":
            self.__current_preset = "flat"
        self.__rebuild_menu()

    @property
    def current_preset(self):
        return self.__current_preset

    @current_preset.setter
    def current_preset(self, value):
        if value != "flat" and value not in PRESETS and value not in self.__presets:
            preset_list = ", ".join(list(PRESETS.keys()) + list(self.__presets.keys()))
            raise ValueError(f"Unknown preset {value!r}. Try: flat, {preset_list}")

        self.__current_preset = value
        if not self.__inhibit:
            self.emit("changed", self.__current_preset)
        self.__rebuild_menu()

    def set_active_by_name(self, name):
        if name == "flat":
            self.current_preset = "flat"
            return
        if name in PRESETS or name in self.__presets:
            self.current_preset = name
            return
        raise ValueError(f"Unknown preset named {name!r}. Try: flat, {list(PRESETS.keys()) + list(self.__presets.keys())}")

    def __rebuild_menu(self):
        from quodlibet.qltk.x import RadioMenuItem, SeparatorMenuItem

        def toggled_cb(item, preset_key):
            if item.get_active():
                self.current_preset = preset_key

        menu = Gtk.Menu()
        group = None

        sorted_presets = sorted(self.__presets.items())

        if not sorted_presets:
            item = Gtk.MenuItem(label=_("No presets available"))
            item.set_sensitive(False)
            menu.append(item)
        else:
            for key, data in sorted_presets:
                if key == "Current":
                    continue

                # Extraire les gains pour la viz
                gains = data["gains"] if isinstance(data, dict) else data
                viz = get_eq_visualization(gains)
                name = key # Le nom est la clé

                label_with_viz = f"{viz}  {name}"

                item = RadioMenuItem(label=label_with_viz, use_underline=True, group=group)
                item.set_active(self.__current_preset == key)
                item.connect("toggled", toggled_cb, key)
                menu.append(item)
                group = item

        menu.show_all()
        self._menu_button.set_menu(menu)


# =============================================================================
# MAIN PLUGIN CLASS (REWRITTEN)
# =============================================================================

class EqualizerStatusbar(EventPlugin):
    """
    Equalizer plugin with statusbar integration and advanced preset management.
    """

    PLUGIN_ID = "equalizer_statusbar"
    PLUGIN_NAME = _("Equalizer (Statusbar)")
    PLUGIN_DESC = _(
        "Advanced equalizer with preset management and auto-selection.\n"
        "Do not use with the original Equalizer plugin."
    )
    PLUGIN_ICON = Icons.AUDIO_CARD
    PLUGIN_VERSION = "2.0"

    def __init__(self):
        super().__init__()
        self._enabled = False
        self._config = get_config() # Charge et migre la config
        self._widget = None
        self._container = None
        self._adjustments = []
        self._current_preset_name = "flat"
        self._inhibit = False

        # UI References
        self._combo_presets = None
        self._btn_add = None
        self._btn_remove = None
        self._btn_import = None
        self._check_auto_gain = None
        self._check_auto_select = None
        self._frame_automation = None
        self._entry_tags = None
        self._entry_keywords = None
        self._spin_priority = None
        self._spectrum_view = None

        # State
        self._auto_gain = config.getboolean("plugins", CONFIG_AUTO_GAIN, True)
        self._auto_select = config.getboolean("plugins", "auto_selection", False)

    @property
    def player_has_eq(self):
        return hasattr(app.player, "eq_bands") and app.player.eq_bands

    def apply(self, preset_name=None):
        """Apply EQ settings."""
        if not self.player_has_eq:
            return

        if not self._enabled:
            levels = [0.0] * len(app.player.eq_bands)
            app.player.eq_values = levels
            return

        target_name = preset_name if preset_name else self._current_preset_name

        if target_name == "flat":
            levels = [0.0] * len(app.player.eq_bands)
        elif target_name in self._config:
            data = self._config[target_name]
            gains = data["gains"] if isinstance(data, dict) else data

            if len(gains) != len(app.player.eq_bands):
                levels = interp_bands(PRESET_BANDS, app.player.eq_bands, gains)
            else:
                levels = gains
        else:
            levels = [0.0] * len(app.player.eq_bands)

        lbands = len(app.player.eq_bands)
        if len(levels) != lbands:
            levels = [0.0] * lbands

        if self._auto_gain:
            max_gain = max(levels) if levels else 0.0
            if max_gain > 0.0:
                levels = [val - max_gain for val in levels]

        app.player.eq_values = levels

    def enabled(self):
        self._enabled = True
        if not self.player_has_eq:
            print_w("Equalizer: Backend does not support equalization.")
            return
        self._create_statusbar_widget()
        self.apply()

    def disabled(self):
        self._enabled = False
        if self._widget:
            self._widget.destroy()
            self._widget = None
        if self.player_has_eq:
            app.player.eq_values = [0.0] * len(app.player.eq_bands)

    def _create_statusbar_widget(self):
        try:
            self.statusbar = app.window.statusbar
            self._container = self.statusbar.get_parent()
        except AttributeError:
            print_e("Equalizer: Could not locate status bar.")
            return

        self._widget = ToggledEqualizerMenu(enabled=True, tooltip=_("Toggle equalizer"))
        self._widget.presets = self._config
        self._widget.connect("toggled", self._on_widget_toggled)
        self._widget.connect("changed", self._on_preset_changed)

        children = self._container.get_children()
        if len(children) > 0:
            self._container.pack_start(self._widget, False, False, 0)
            self._container.reorder_child(self._widget, 1)
        else:
            self._container.pack_start(self._widget, False, False, 0)
        self._widget.show_all()

    def _on_widget_toggled(self, widget):
        self._enabled = widget.enabled
        if not self._enabled:
            if self.player_has_eq:
                app.player.eq_values = [0.0] * len(app.player.eq_bands)
        else:
            self.apply()

    def _on_preset_changed(self, widget, preset_key):
        self._current_preset_name = preset_key
        if self._enabled:
            self.apply()
        # Update UI sliders if preferences window is open
        if self._combo_presets:
            self._combo_presets.set_active_id(preset_key)
        self._update_sliders_from_preset(preset_key)

    def _update_sliders_from_preset(self, name):
        if not self._adjustments: return

        if name == "flat":
            gains = [0.0] * len(self._adjustments)
        elif name in self._config:
            data = self._config[name]
            raw_gains = data["gains"] if isinstance(data, dict) else data
            if len(raw_gains) != len(self._adjustments):
                gains = interp_bands(PRESET_BANDS, app.player.eq_bands, raw_gains)
            else:
                gains = raw_gains
        else:
            return

        for i, val in enumerate(gains):
            if i < len(self._adjustments):
                self._adjustments[i].set_value(val)

    def _save_current_sliders(self):
        """Save current slider positions to the active preset."""
        if self._inhibit or self._current_preset_name == "flat":
            return
        if not self._entry_tags or not self._entry_keywords:
            return

        if self._current_preset_name == "flat" or self._current_preset_name not in self._config:
            return

        levels = [adj.get_value() for adj in self._adjustments]
        self._config[self._current_preset_name]["gains"] = levels
        config.set("plugins", CONFIG_PRESETS_KEY, str(self._config))

        if self._widget:
            self._widget.presets = self._config

    def _save_automation_ui(self):
        """Save automation fields to the current preset config."""

        if self._inhibit or self._current_preset_name == "flat":
            return
        if not self._entry_tags or not self._entry_keywords:
            return

        if self._current_preset_name == "flat" or self._current_preset_name not in self._config:
            return

        if not self._entry_tags or not self._entry_keywords or not self._spin_priority:
            return

        tags = self._entry_tags.get_text()
        keywords = self._entry_keywords.get_text()
        try:
            priority = int(self._spin_priority.get_value())
        except:
            priority = 0

        # Ensure the entry is a dict
        if not isinstance(self._config[self._current_preset_name], dict):
            self._config[self._current_preset_name] = {"gains": self._config[self._current_preset_name]}

        self._config[self._current_preset_name]["tag_field"] = tags
        self._config[self._current_preset_name]["keywords"] = keywords
        self._config[self._current_preset_name]["priority"] = priority

        config.set("plugins", CONFIG_PRESETS_KEY, str(self._config))

    def PluginPreferences(self, win):
        # Safety check for translation function
        # In QuodLibet plugins, '_' is usually imported globally.
        # If the error persists, ensure 'from quodlibet import _' is at the top of the file.

        main_vbox = Gtk.VBox(spacing=12)

        if not self.player_has_eq:
            lbl = Gtk.Label(label=_("Backend does not support equalization."))
            main_vbox.pack_start(lbl, False, True, 0)
            return main_vbox

        # --- ROW 1: OPTIONS ---
        options_box = Gtk.HBox(spacing=20)

        self._check_auto_gain = Gtk.CheckButton(label=_("Automatic gain compensation"))
        self._check_auto_gain.set_active(self._auto_gain)
        self._check_auto_gain.connect("toggled", lambda cb: self._toggle_auto_gain(cb.get_active()))
        options_box.pack_start(self._check_auto_gain, False, False, 0)

        self._check_auto_select = Gtk.CheckButton(label=_("Auto-select EQ by song"))
        self._check_auto_select.set_active(self._auto_select)
        self._check_auto_select.connect("toggled", self._toggle_auto_select_ui)
        options_box.pack_start(self._check_auto_select, False, False, 0)

        main_vbox.pack_start(options_box, False, False, 0)

        # --- ROW 2: TOOLBAR ---
        toolbar_box = Gtk.HBox(spacing=6)

        self._combo_presets = Gtk.ComboBoxText()
        self._combo_presets.connect("changed", self._on_combo_preset_changed)
        toolbar_box.pack_start(self._combo_presets, True, True, 0)

        self._btn_add = Button(_("Add"), Icons.LIST_ADD)
        self._btn_add.connect("clicked", self._on_add_preset)
        toolbar_box.pack_start(self._btn_add, False, False, 0)

        self._btn_remove = Button(_("Remove"), Icons.EDIT_DELETE)
        self._btn_remove.connect("clicked", self._on_remove_preset)
        self._btn_remove.set_sensitive(False)
        toolbar_box.pack_start(self._btn_remove, False, False, 0)

        self._btn_import = Gtk.MenuButton()
        self._btn_import.set_label(_("Import"))
        self._btn_import.set_image(Gtk.Image.new_from_icon_name(Icons.LIST_ADD, Gtk.IconSize.BUTTON))
        self._btn_import.set_always_show_image(True)

        menu = Gtk.Menu()
        for key, (name, gains) in sorted(PRESETS.items()):
            if key == "flat": continue
            viz = get_eq_visualization(gains)
            label_with_viz = f"{viz}  {name}"
            item = Gtk.MenuItem(label=label_with_viz)
            item.connect("activate", self._on_import_preset, key)
            menu.append(item)
        menu.show_all()
        self._btn_import.set_popup(menu)
        toolbar_box.pack_start(self._btn_import, False, False, 0)

        main_vbox.pack_start(toolbar_box, False, False, 0)

        self._refresh_preset_combo()

        # --- ROW 3: SLIDERS ---
        sliders_box = Gtk.HBox(spacing=8)
        sliders_box.set_halign(Gtk.Align.FILL)
        sliders_box.set_hexpand(True)
        self._adjustments = []

        initial_levels = []
        if self._current_preset_name in self._config:
            data = self._config[self._current_preset_name]
            raw = data["gains"] if isinstance(data, dict) else data
            if len(raw) == len(app.player.eq_bands):
                initial_levels = raw
            else:
                initial_levels = interp_bands(PRESET_BANDS, app.player.eq_bands, raw)
        else:
            initial_levels = [0.0] * len(app.player.eq_bands)

        def format_hertz(band):
            if band >= 1000: return _("%.1f kHz") % (band / 1000.0)
            return _("%d Hz") % band

        bands = [format_hertz(b) for b in app.player.eq_bands]

        for i, band in enumerate(bands):
            col_box = Gtk.VBox(spacing=4)
            col_box.set_halign(Gtk.Align.CENTER)
            col_box.set_hexpand(True)

            val_label = Gtk.Label()
            val_label.set_markup(f"<b>{initial_levels[i]:.1f}</b>")
            col_box.pack_start(val_label, False, False, 0)

            adj = Gtk.Adjustment.new(initial_levels[i], -24.0, 12.0, 0.5, 3, 0)

            def update_label(adj, label):
                v = adj.get_value()
                color = 'red' if v > 0 else ('blue' if v < 0 else 'black')
                label.set_markup(f"<b><span foreground='{color}'>{v:.1f}</span></b>")

            def on_slider_change(adj, idx):
                rounded = int(adj.get_value() * 2) / 2.0
                adj.set_value(rounded)
                # Find the label associated (hacky but works in closure)
                # Better: pass label in closure if possible, but here we rely on update_label being called first
                self._save_current_sliders()
                if self._enabled:
                    self.apply()

            adj.connect("value-changed", update_label, val_label)
            adj.connect("value-changed", on_slider_change, i)
            self._adjustments.append(adj)

            vs = Gtk.Scale(adjustment=adj, orientation=Gtk.Orientation.VERTICAL)
            vs.set_draw_value(False)
            vs.set_size_request(40, 160)
            vs.set_inverted(True)
            col_box.pack_start(vs, True, True, 0)

            f_val, f_unit = band.split()[0], band.split()[1]
            l_val = Gtk.Label(label=f_val); l_val.set_width_chars(4)
            l_unit = Gtk.Label(); l_unit.set_markup(f"<small>{f_unit}</small>")
            col_box.pack_start(l_val, False, False, 0)
            col_box.pack_start(l_unit, False, False, 0)

            sliders_box.pack_start(col_box, True, True, 0)

        main_vbox.pack_start(sliders_box, True, True, 12)

        # --- ROW 4: SPECTRUM VIEW ---
        eq_bands = app.player.eq_bands if self.player_has_eq else []
        if len(eq_bands) > 1:
            ratio = (eq_bands[-1] / eq_bands[0]) ** (1.0 / (len(eq_bands)-1))
            half = math.sqrt(ratio)
            v_min, v_max = eq_bands[0]/half, eq_bands[-1]*half
        else:
            v_min, v_max = 20.0, 20000.0

        self._spectrum_view = EqSpectrumView(min_freq=v_min, max_freq=v_max, slider_freqs=eq_bands, set_name="standard")

        overlay = Gtk.Overlay()
        overlay.add(self._spectrum_view)

        set_combo = Gtk.ComboBoxText()
        for k, v in SET_DISPLAY_NAMES.items():
            set_combo.append(k, v)
        set_combo.set_active_id("standard")
        set_combo.set_halign(Gtk.Align.END)
        set_combo.set_valign(Gtk.Align.START)
        set_combo.set_margin_top(5)
        set_combo.set_margin_end(5)
        set_combo.connect("changed", lambda c: setattr(self._spectrum_view, 'current_set_name', c.get_active_id()) or self._spectrum_view.queue_draw())

        overlay.add_overlay(set_combo)
        main_vbox.pack_start(overlay, False, False, 0)

        # --- ROW 5: AUTOMATION ---
        self._frame_automation = Gtk.Frame(label=_("Automation Rules"))
        auto_vbox = Gtk.VBox(spacing=6)
        auto_vbox.set_border_width(6)

        grid = Gtk.Grid()
        grid.set_column_spacing(6)
        grid.set_row_spacing(6)

        grid.attach(Gtk.Label(label=_("Tags to watch (comma separated):")), 0, 0, 1, 1)
        self._entry_tags = Gtk.Entry()
        self._entry_tags.set_placeholder_text("genre, grouping")
        self._entry_tags.connect("changed", lambda e: self._save_automation_ui())
        grid.attach(self._entry_tags, 1, 0, 2, 1)

        grid.attach(Gtk.Label(label=_("Keywords (comma separated):")), 0, 1, 1, 1)
        self._entry_keywords = Gtk.Entry()
        self._entry_keywords.set_placeholder_text("Rock, Metal, Guitar")
        self._entry_keywords.connect("changed", lambda e: self._save_automation_ui())
        grid.attach(self._entry_keywords, 1, 1, 2, 1)

        grid.attach(Gtk.Label(label=_("Priority:")), 0, 2, 1, 1)
        self._spin_priority = Gtk.SpinButton.new_with_range(0, 100, 1)
        self._spin_priority.connect("value-changed", lambda s: self._save_automation_ui())
        grid.attach(self._spin_priority, 1, 2, 1, 1)

        auto_vbox.pack_start(grid, False, False, 0)
        self._frame_automation.add(auto_vbox)

        main_vbox.pack_start(self._frame_automation, False, False, 0)
        #self._frame_automation.set_no_show_all(True)
        if self._auto_select:
            self._frame_automation.show_all()
        else:
            self._frame_automation.hide()

        self._load_automation_ui()

        # Connect combo change to load automation data
        # Note: _on_combo_preset_changed already exists, we need to ensure it calls _load_automation_ui
        # We'll wrap it or call it inside. Since we redefined _on_combo_preset_changed below, it's handled.

        return main_vbox

    # --- HELPERS & CALLBACKS ---

    def _refresh_preset_combo(self):
        if not self._combo_presets: return
        model = self._combo_presets.get_model()
        model.clear()

        self._combo_presets.append("flat", _("Default (Flat)"))

        for key in sorted(self._config.keys()):
            if key == "Current": continue
            self._combo_presets.append(key, key)

        if self._current_preset_name in self._config or self._current_preset_name == "flat":
            self._combo_presets.set_active_id(self._current_preset_name)
            self._btn_remove.set_sensitive(self._current_preset_name != "flat")
        else:
            self._combo_presets.set_active(0)
            self._current_preset_name = "flat"
            self._btn_remove.set_sensitive(False)

    def _toggle_auto_gain(self, active):
        self._auto_gain = active
        config.set("plugins", CONFIG_AUTO_GAIN, str(active))
        if self._enabled: self.apply()

    def _toggle_auto_select_ui(self, check):
        self._auto_select = check.get_active()
        config.set("plugins", "auto_selection", str(self._auto_select))
        if self._frame_automation:
            if self._auto_select:
                self._frame_automation.show_all()
            else:
                self._frame_automation.hide()

    def _on_combo_preset_changed(self, combo):
        # Save automation data for the PREVIOUS preset before switching

        # 1. On récupère le nouvel ID
        new_key = combo.get_active_id()
        if not new_key:
            return

        # 2. Sauvegarde de l'état actuel (l'ancien preset) avant de switcher
        # On ne le fait que si on n'est pas déjà en train de charger
        if not self._inhibit:
            self._save_automation_ui()
            self._save_current_sliders()

        # 3. On active le verrou pour le chargement du nouveau preset
        self._inhibit = True
        try:
            self._current_preset_name = new_key
            self._update_sliders_from_preset(new_key)
            self._load_automation_ui()
            self._btn_remove.set_sensitive(new_key != "flat")
            if self._enabled:
                self.apply(new_key)
        finally:
            # 4. On libère le verrou
            self._inhibit = False


    def _on_add_preset(self, btn):
        # Création de la boîte de dialogue standard
        dialog = Gtk.Dialog(
            title=_("New Preset Name"),
            transient_for=btn.get_toplevel(),
            flags=Gtk.DialogFlags.MODAL | Gtk.DialogFlags.DESTROY_WITH_PARENT
        )

        # Ajout des boutons (Annuler / OK)
        dialog.add_button(Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL)
        dialog.add_button(Gtk.STOCK_OK, Gtk.ResponseType.OK)
        dialog.set_default_response(Gtk.ResponseType.OK)

        # Zone de contenu (VBox interne)
        content_area = dialog.get_content_area()
        content_area.set_spacing(10)
        content_area.set_border_width(15)

        label = Gtk.Label(label=_("Please enter a name for the new preset:"))
        label.set_xalign(0)
        content_area.pack_start(label, False, False, 0)

        entry = Gtk.Entry()
        entry.set_text(_("My Preset"))
        entry.set_activates_default(True) # Permet de valider avec la touche 'Entrée'
        content_area.pack_start(entry, False, False, 0)

        dialog.show_all()
        response = dialog.run()

        if response == Gtk.ResponseType.OK:
            name = entry.get_text().strip()
            # Vérification si le nom est valide et n'existe pas déjà
            if name and name not in self._config:
                levels = [adj.get_value() for adj in self._adjustments]
                self._config[name] = {
                    "gains": levels,
                    "keywords": "",
                    "tag_field": "",
                    "priority": 0
                }
                config.set("plugins", CONFIG_PRESETS_KEY, str(self._config))
                self._refresh_preset_combo()
                self._combo_presets.set_active_id(name)
                self._current_preset_name = name
                self._load_automation_ui()
            elif name in self._config:
                print_w(f"Preset '{name}' already exists.")

        dialog.destroy()

    def _on_remove_preset(self, btn):
        if self._current_preset_name == "flat" or self._current_preset_name not in self._config:
            return
        dialog = Gtk.MessageDialog(
            transient_for=btn.get_toplevel(),
            flags=0,
            message_type=Gtk.MessageType.WARNING,
            buttons=Gtk.ButtonsType.YES_NO,
            text=_("Delete preset '{}'?").format(self._current_preset_name)
        )
        res = dialog.run()
        if res == Gtk.ResponseType.YES:
            del self._config[self._current_preset_name]
            config.set("plugins", CONFIG_PRESETS_KEY, str(self._config))
            self._refresh_preset_combo()
            self._current_preset_name = "flat"
            self._combo_presets.set_active_id("flat")
            self._update_sliders_from_preset("flat")
            self._load_automation_ui()
        dialog.destroy()

    def _on_import_preset(self, btn, preset_key):
        if preset_key in self._config:
            print_w(f"Preset '{preset_key}' already exists.")
            return

        name, gains = PRESETS[preset_key]
        self._config[preset_key] = {
            "gains": gains,
            "keywords": "",
            "tag_field": "",
            "priority": 0
        }
        config.set("plugins", CONFIG_PRESETS_KEY, str(self._config))
        self._refresh_preset_combo()
        self._combo_presets.set_active_id(preset_key)
        self._current_preset_name = preset_key
        self._update_sliders_from_preset(preset_key)
        self._load_automation_ui()

    def _load_automation_ui(self):
        if not self._entry_tags or not self._entry_keywords:
            return

        name = self._current_preset_name

        # Cas du preset "Flat" : on vide et on désactive
        if name == "flat":
            self._entry_tags.set_text("")
            self._entry_keywords.set_text("")
            self._spin_priority.set_value(0)
            for w in [self._entry_tags, self._entry_keywords, self._spin_priority]:
                w.set_sensitive(False)
            return

        # Pour les autres, on active et on charge
        for w in [self._entry_tags, self._entry_keywords, self._spin_priority]:
            w.set_sensitive(True)

        data = self._config.get(name, {})
        if isinstance(data, dict):
            # Utilisation de get() pour éviter les erreurs si la clé manque
            self._entry_tags.set_text(data.get("tag_field", ""))
            self._entry_keywords.set_text(data.get("keywords", ""))
            self._spin_priority.set_value(data.get("priority", 0))
        else:
            # Si c'était juste une liste de gains (ancien format), on vide le reste
            self._entry_tags.set_text("")
            self._entry_keywords.set_text("")
            self._spin_priority.set_value(0)

    def __rightclick(self, hs, event):
        if event.triggers_context_menu():
            hs.set_value(0)
