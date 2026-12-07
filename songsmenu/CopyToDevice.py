# Copyright 2025 Yoann Guerin
#
# This program is free software; you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation; either version 2 of the License, or
# (at your option) any later version.

import os
import shutil
from gi.repository import Gtk, GLib, Gdk, Pango, GObject, Gio

from quodlibet import _
from quodlibet.pattern import FileFromPattern
from quodlibet.plugins import PluginConfig, ConfProp, BoolConfProp
from quodlibet.plugins.songsmenu import SongsMenuPlugin
from quodlibet.plugins.songshelpers import each_song, is_a_file
from quodlibet.qltk import Icons
from quodlibet.qltk.entry import UndoEntry
from quodlibet.qltk.notif import Task
from quodlibet.qltk.window import Dialog
from quodlibet.qltk.msg import ErrorMessage
from quodlibet.util import copool
from quodlibet.util.dprint import print_d, print_e
from quodlibet.util.path import limit_path, strip_win32_incompat_from_path


class ExportDialog(Dialog):
    """
    A unified dialog with simple device selector on the left and settings/preview on the right.
    """

    def __init__(self, parent, pattern, last_dir, overwrite, songs):
        super().__init__(
            title=_("Copy to Device"),
            transient_for=parent,
            use_header_bar=True,
        )
        self.songs = songs
        self.selected_directory = last_dir if last_dir and os.path.isdir(last_dir) else None

        self.set_default_size(1000, 600)
        self.set_border_width(0)

        paned = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
        paned.set_position(220)

        self.sidebar = Gtk.PlacesSidebar()
        self.sidebar.set_open_flags(Gtk.PlacesOpenFlags.NORMAL)
        self.sidebar.set_show_recent(False)
        self.sidebar.set_show_trash(False)
        self.sidebar.set_local_only(True)

        self.sidebar.connect("open-location", self._on_location_opened)

        scroll_left = Gtk.ScrolledWindow()
        scroll_left.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll_left.add(self.sidebar)

        paned.pack1(scroll_left, resize=False, shrink=False)

        right_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        right_box.set_border_width(12)

        # Pattern Input
        pattern_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        lbl_pat = Gtk.Label(label=_("Folder structure pattern:"), xalign=0)
        self.pattern_entry = UndoEntry()
        self.pattern_entry.set_text(pattern)
        self.pattern_entry.set_placeholder_text("<artist>/<album>/<tracknumber>. <title>")
        pattern_box.pack_start(lbl_pat, False, False, 0)
        pattern_box.pack_start(self.pattern_entry, False, False, 0)
        right_box.pack_start(pattern_box, False, False, 0)

        # Preview List
        lbl_prev = Gtk.Label(label=_("Preview:"), xalign=0)
        right_box.pack_start(lbl_prev, False, False, 0)

        self.store = Gtk.ListStore(str, str)
        self.treeview = Gtk.TreeView(model=self.store)
        self.treeview.set_headers_visible(False) # Hide header as requested

        col_text = Gtk.TreeViewColumn(_("Destination Paths"))
        cell_text = Gtk.CellRendererText()
        cell_text.set_property("ellipsize", Pango.EllipsizeMode.START)
        col_text.pack_start(cell_text, True)
        col_text.add_attribute(cell_text, "text", 0)
        col_text.add_attribute(cell_text, "foreground", 1)
        self.treeview.append_column(col_text)

        scroll_right = Gtk.ScrolledWindow()
        scroll_right.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        scroll_right.add(self.treeview)
        right_box.pack_start(scroll_right, True, True, 0)

        # Options
        self.chk_overwrite = Gtk.CheckButton(label=_("Overwrite existing files"))
        self.chk_overwrite.set_active(overwrite)

        right_box.pack_end(self.chk_overwrite, False, False, 0)

        paned.pack2(right_box, resize=True, shrink=False)
        self.get_content_area().pack_start(paned, True, True, 0)

        # Buttons
        self.add_button(_("_Cancel"), Gtk.ResponseType.CANCEL)
        self.btn_copy = self.add_button(_("_Copy"), Gtk.ResponseType.OK)
        context = self.btn_copy.get_style_context()
        context.add_class("suggested-action")

        self.pattern_entry.connect("changed", self._refresh_preview)
        self.chk_overwrite.connect("toggled", self._refresh_preview)

        if self.selected_directory:
            f = Gio.File.new_for_path(self.selected_directory)
            self.sidebar.set_location(f)

        self._refresh_preview()
        self.show_all()

    def _on_location_opened(self, sidebar, location, flags):
        """Called when user clicks a volume/folder in the sidebar."""
        path = location.get_path()
        if path:
            self.selected_directory = path
            self._refresh_preview()

    def _refresh_preview(self, *args):
        """Update the validation state and the preview list."""
        directory = self.selected_directory
        pattern_text = self.pattern_entry.get_text()
        has_dir = directory and os.path.isdir(directory)
        has_pat = bool(pattern_text)

        self.set_response_sensitive(Gtk.ResponseType.OK, has_dir and has_pat)

        self.store.clear()
        if not has_dir:
            self.store.append([_("Please select a destination device on the left."), "#555555"])
            return

        if not has_pat:
            return

        try:
            full_pattern_str = os.path.join(directory, pattern_text)
            pattern = FileFromPattern(full_pattern_str)
        except ValueError:
            self.store.append([_("Invalid Pattern"), "#c0392b"])
            return

        overwrite = self.chk_overwrite.get_active()

        for i, song in enumerate(self.songs):
            if i >= 50:
                break

            try:
                dest_path = pattern.format(song)
                dest_path = strip_win32_incompat_from_path(dest_path)
            except Exception:
                dest_path = os.path.join(directory, os.path.basename(song["~filename"]))

            orig_path = song["~filename"]
            _root, ext = os.path.splitext(orig_path)
            if not dest_path.lower().endswith(ext.lower()):
                dest_path += ext

            exists = os.path.exists(dest_path)

            if exists:
                if overwrite:
                    color = "#DD0000"
                    text = f"{dest_path} ({_('Overwrite')})"
                else:
                    color = "#00CC00"
                    text = f"{dest_path} ({_('Exists - Skipped')})"
            else:
                color = None
                text = dest_path

            self.store.append([text, color])


class Config:
    """
    Configuration handler for the plugin.
    Stores the last used pattern, directory and options.
    """
    _config = PluginConfig(__name__)

    DEFAULT_PATTERN = "<artist>/<album>/<tracknumber>. <title>"

    default_pattern = ConfProp(_config, "default_pattern", DEFAULT_PATTERN)
    last_dir = ConfProp(_config, "last_directory", None)
    overwrite = BoolConfProp(_config, "overwrite", False)


CONFIG = Config()


class CopyToDevicePlugin(SongsMenuPlugin):
    PLUGIN_ID = "CopytoDevice"
    PLUGIN_NAME = _("Copy to Device / USB")
    PLUGIN_DESC = _("Copy selected files to a specific device (USB drive) "
                    "using a configurable structure.")
    PLUGIN_ICON = Icons.DRIVE_REMOVABLE_MEDIA

    plugin_handles = each_song(is_a_file)

    def __copy_songs(self, task, songs, directory, pattern_obj, overwrite, parent=None):
        """
        Generator for copool to copy songs to the folder in background.
        """
        self.__cancel = False
        total = len(songs)
        skipped = 0

        print_d(f"Starting copy of {total} songs to {directory}")

        for i, song in enumerate(songs):
            if self.__cancel:
                print_d("Copy operation cancelled.")
                break

            source_path = song["~filename"]

            try:
                dest_path = pattern_obj.format(song)
                dest_path = strip_win32_incompat_from_path(dest_path)
            except Exception as e:
                print_e(f"Error formatting pattern for {source_path}: {e}")
                dest_path = os.path.join(directory, os.path.basename(source_path))

            _root, ext = os.path.splitext(source_path)
            if not dest_path.lower().endswith(ext.lower()):
                dest_path += ext

            dest_dir = os.path.dirname(dest_path)

            task.update(float(i) / total)

            if os.path.exists(dest_path) and not overwrite:
                print_d(f"Skipping existing file: {dest_path}")
                skipped += 1
                yield True
                continue

            try:
                if not os.path.exists(dest_dir):
                    os.makedirs(dest_dir, exist_ok=True)

                shutil.copy2(source_path, dest_path)

            except Exception as e:
                print_e(f"Unable to copy file {source_path} to {dest_path}: {e}")

                GLib.idle_add(
                    lambda msg=str(e): ErrorMessage(
                        parent,
                        _("Copy failed"),
                        _("Error copying file:\n{}\n\n{}").format(
                            limit_path(source_path), msg)
                    ).run()
                )
                break

            yield True

        print_d(f"Copy finished. Skipped {skipped} files.")
        task.finish()

    def __cancel_copy(self):
        """Tell the copool to stop copying songs"""
        self.__cancel = True

    def plugin_songs(self, songs):
        """
        Entry point when the menu item is clicked.
        """
        pattern_text = CONFIG.default_pattern
        last_dir = CONFIG.last_dir
        overwrite = CONFIG.overwrite

        dialog = ExportDialog(self.plugin_window, pattern_text, last_dir, overwrite, songs)

        response = dialog.run()

        if response == Gtk.ResponseType.OK:
            directory = dialog.selected_directory
            raw_pattern = dialog.pattern_entry.get_text()
            overwrite = dialog.chk_overwrite.get_active()

            if directory:
                CONFIG.default_pattern = raw_pattern
                CONFIG.last_dir = directory
                CONFIG.overwrite = overwrite

                full_pattern_str = os.path.join(directory, raw_pattern)

                try:
                    pattern = FileFromPattern(full_pattern_str)
                except ValueError:
                    try:
                        full_default = os.path.join(directory, CONFIG.DEFAULT_PATTERN)
                        pattern = FileFromPattern(full_default)
                    except ValueError:
                        pattern = FileFromPattern(os.path.join(directory, "<~basename>"))

                task = Task(
                    "Copying",
                    _("Copying files to device..."),
                    stop=self.__cancel_copy
                )

                copool.add(
                    self.__copy_songs,
                    task,
                    songs,
                    directory,
                    pattern,
                    overwrite,
                    self.plugin_window,
                    funcid="copy-to-device-usb",
                )

        dialog.destroy()
