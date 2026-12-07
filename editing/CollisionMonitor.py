# Copyright 2026 Yoann Guerin
#
# This program is free software; you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation; either version 2 of the License, or
# (at your option) any later version.

from gi.repository import Gtk, GObject, GLib

from quodlibet import _, print_d
from quodlibet.plugins.editing import RenameFilesPlugin
from quodlibet.qltk import Icons

class CollisionMonitor(Gtk.Box, RenameFilesPlugin):
    PLUGIN_ID = "CollisionMonitor"
    PLUGIN_NAME = _("Renaming Collision Monitor")
    PLUGIN_DESC = _(
        "Monitors generated paths in real-time during renaming and "
        "provides a visual alert with an example if multiple files result in the same path."
    )
    PLUGIN_ICON = Icons.DIALOG_WARNING

    # A very high order ensures this plugin runs AFTER all others,
    # including built-in ones (which usually have an order between 1 and 2).
    _order = 99

    __gsignals__ = {"changed": (GObject.SignalFlags.RUN_LAST, None, ())}
    active = True

    def __init__(self):
        super().__init__()
        self.set_orientation(Gtk.Orientation.HORIZONTAL)
        self.set_spacing(6)
        self.set_border_width(4)

        # Plugin UI: a warning icon and a status label
        self._warning_icon = Gtk.Image.new_from_icon_name(Icons.DIALOG_WARNING, Gtk.IconSize.BUTTON)
        self._status_label = Gtk.Label()
        self._status_label.set_halign(Gtk.Align.START)
        # Allow the label to wrap if the path is very long
        self._status_label.set_line_wrap(True)
        self._status_label.set_max_width_chars(60)
        self._status_label.set_ellipsize(3) # Pango.EllipsizeMode.END

        self.pack_start(self._warning_icon, False, False, 0)
        self.pack_start(self._status_label, True, True, 0)

        self._hide_warning() # Initial state

    def filter_list(self, origs, names):
        """
        Intercepts the final list of generated paths, looks for duplicates,
        captures the first example, then returns the list intact.
        """
        seen = {} # Changed to dict to store count and easily identify duplicates
        duplicates = []
        first_example = None

        for path in names:
            if not path:
                continue
            if path in seen:
                duplicates.append(path)
                print_d(f"Collision : {path}")
                # Capture the first duplicate found if not already set
                if first_example is None:
                    first_example = path
            else:
                seen[path] = True

        # We use GLib.idle_add to ensure UI updates happen on the main thread
        if duplicates:
            GLib.idle_add(self._show_warning, len(duplicates), first_example)
        else:
            GLib.idle_add(self._hide_warning)

        # We don't modify anything, just pass the paths along
        return names

    def _show_warning(self, dup_count, example_path):
        """Displays the alert in bold red with the first example path"""
        self._warning_icon.show()

        # Escape potential HTML chars in the path to avoid breaking the markup
        safe_path = GLib.markup_escape_text(example_path)

        msg = _("WARNING: {0} path collisions detected! Risk of overwriting files.").format(dup_count)
        detail = _("Example: {0}").format(safe_path)

        self._status_label.set_markup(
            f"<span foreground='red' weight='bold'>{msg}</span>\n<span foreground='red'>{detail}</span>"
        )
        return False

    def _hide_warning(self):
        """Displays the normal status"""
        self._warning_icon.hide()
        msg = _("Monitoring active: no path conflicts.")
        self._status_label.set_markup(f"<span foreground='green'>{msg}</span>")
        return False
