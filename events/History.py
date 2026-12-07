#
# History: a plugin to keep history of played songs.
# Copyright (C) 2025 Yoann GUERIN
#
# This program is free software; you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation; either version 2 of the License, or
# (at your option) any later version.

import os
import json
from datetime import datetime

from gi.repository import Gtk

from quodlibet import _, print_d, app
from quodlibet.plugins import PluginConfig, IntConfProp
from quodlibet.plugins.events import EventPlugin
from quodlibet.plugins.gui import UserInterfacePlugin
from quodlibet.qltk import Icons
from quodlibet.qltk.x import ScrolledWindow

class Config:
    _config = PluginConfig(__name__)
    DEFAULT_LENGTH = 200
    history_length = IntConfProp(_config, "history_length", DEFAULT_LENGTH)

CONFIG = Config()

class History(EventPlugin, UserInterfacePlugin):

    PLUGIN_ID = 'history'
    PLUGIN_NAME = _("Historique")
    PLUGIN_ICON = Icons.EDIT
    PLUGIN_DESC = _("Conserve un historique des écoutes dans un panneau")
    PLUGIN_VERSION = "0.2"

    historyFile = ""

    STORE_TYPES = (str, str, str, str, str)

    scrolled_window = None
    tree_view = None
    list_store = None
    historyFile = os.path.expanduser("~") + "/.quodlibet_history.json"

    def enabled(self):
        self.list_store = Gtk.ListStore(*self.STORE_TYPES)
        self.tree_view = Gtk.TreeView(model=self.list_store)

        column_titles = [_("Time"), _("Title"), _("Artist"), _("Album")]
        for i, title in enumerate(column_titles):
            renderer = Gtk.CellRendererText(ellipsize=3)
            col = Gtk.TreeViewColumn(title, renderer, text=i)
            col.set_resizable(True)
            col.set_sort_column_id(i)
            if title == _("Title"):
                col.set_expand(True)
            self.tree_view.append_column(col)

        self.scrolled_window = Gtk.ScrolledWindow()
        self.scrolled_window.set_policy(Gtk.PolicyType.AUTOMATIC,
                                        Gtk.PolicyType.AUTOMATIC)
        self.scrolled_window.add(self.tree_view)
        self.scrolled_window.show_all()

        self.load_history()
        self.add_entry(message=_("QuodLibet Started"))

        self.tree_view.connect("row-activated", self.on_row_activated)

    def create_sidebar(self):
        vbox = Gtk.VBox(margin=5)
        vbox.pack_start(self.scrolled_window, True, True, 0)
        vbox.show_all()
        return vbox

    def disabled(self):
        self.add_entry(message=_("QuodLibet Closing"))
        if self.scrolled_window:
            self.scrolled_window.destroy()
        self.list_store = None
        self.tree_view = None

    def plugin_on_song_started(self, song):
        if song:
            self.add_entry(song=song)
        else:
            self.add_entry(message=_("Playback Stopped"))

    def add_entry(self, song=None, message=None):
        if not self.list_store:
            return

        now = datetime.now().strftime("%d/%m %H:%M:%S")

        if song:
            artist = song.get("artist", song.get("albumartist", _("Inconnu")))
            title = song.get("title", _("Inconnu"))
            album = song.get("album", _("Inconnu"))
            song_uri = song.get("~uri")
        else:
            artist = ""
            title = message or _("Event")
            album = ""
            song_uri = None

        self.list_store.prepend([now, title, artist, album, song_uri])
        self.trim_store()
        self.save_history()

    def trim_store(self):
        """Ensures the ListStore does not exceed the configured size."""
        try:
            max_len = int(CONFIG.history_length)
        except ValueError:
            max_len = Config.DEFAULT_LENGTH

        while len(self.list_store) > max_len:
            last_iter = self.list_store.iter_nth_child(None,
                                            len(self.list_store) - 1)
            if last_iter:
                self.list_store.remove(last_iter)
            else:
                break

    def load_history(self):
        if not os.path.exists(self.historyFile):
            print_d("History file not found, will create a new one.")
            return

        self.list_store.clear()
        loaded_entries = []

        try:
            with open(self.historyFile, 'r', encoding='utf-8') as f:
                for line in f:
                    try:
                        data = json.loads(line)

                        loaded_entries.append([
                            data.get("time", ""),
                            data.get("title", ""),
                            data.get("artist", ""),
                            data.get("album", ""),
                            data.get("uri", "")
                        ])
                    except json.JSONDecodeError:
                        print_d(f"Error reading JSON line: {line}")

            try:
                max_len = int(CONFIG.history_length)
            except ValueError:
                max_len = Config.DEFAULT_LENGTH

            final_entries = loaded_entries[-max_len:]

            for entry in final_entries:
                self.list_store.append(entry)

        except Exception as e:
            print_d(f"Error loading history file: {e}")

    def save_history(self):
        if not self.list_store:
            return

        try:
            with open(self.historyFile, 'w', encoding='utf-8') as f:
                for row in self.list_store:
                    song_uri = row[4]

                    data = {
                        "time": row[0],
                        "title": row[1],
                        "artist": row[2],
                        "album": row[3],
                        "uri": song_uri
                    }
                    f.write(json.dumps(data) + "\n")

        except Exception as e:
            print_d(f"Error saving history file: {e}")

    def on_row_activated(self, treeview, path, column):
        """Called on double-click on a row."""
        try:
            tree_iter = self.list_store.get_iter(path)
            if tree_iter:
                uri = self.list_store.get_value(tree_iter, 4)
                if uri:
                    song = app.library.get(uri)
                    if song:
                        app.window.present()
                        if hasattr(app.window.browser, "scroll"):
                            app.window.browser.scroll(song)

                        app.window.browser.songs_selected(
                            [song], is_sorted=False)

                        app.window.browser.songs_activated()
                    else:
                        print_d(f"Song with URI not found in library: {uri}")
                else:
                    print_d("Row activated, but no URI associated.")

        except Exception as e:
            print_d(f"Error on row activation: {e}")


    @classmethod
    def PluginPreferences(self, parent):

        def on_length_changed(spin_button):
            new_val = spin_button.get_value_as_int()
            CONFIG.history_length = new_val

            plugin = app.plugins.get("history")
            if plugin and plugin.list_store:
                plugin.trim_store()
                plugin.save_history()

        vbox = Gtk.VBox(spacing=6, margin=6)

        hbox = Gtk.HBox(spacing=6)
        label = Gtk.Label(label=_("Size of history:"))
        hbox.pack_start(label, False, False, 0)

        adjustment = Gtk.Adjustment(
            value=CONFIG.history_length,
            lower=10,
            upper=10000,
            step_incr=10,
            page_incr=100,
            page_size=0
        )

        spin_button = Gtk.SpinButton(adjustment=adjustment, climb_rate=1, digits=0)
        spin_button.connect('value-changed', on_length_changed)
        hbox.pack_start(spin_button, True, True, 0)

        vbox.pack_start(hbox, False, False, 0)

        info_label = Gtk.Label(label=_("Number of songs to keep in history"))
        info_label.set_halign(Gtk.Align.START)
        info_label.get_style_context().add_class("dim-label")
        vbox.pack_start(info_label, False, False, 0)

        vbox.show_all()
        return vbox
