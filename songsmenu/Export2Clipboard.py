# Copyright 2026 Yoann GUERIN
#
# This program is free software; you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation; either version 2 of the License, or
# (at your option) any later version.

"""
Plugin: Export Selection to Clipboard
Description: Copies formatted tags of selected songs to the clipboard
             using customizable patterns for header and tracks.
"""

from gi.repository import Gtk, Gdk
from quodlibet import _, app, qltk, util
from quodlibet.plugins.songsmenu import SongsMenuPlugin
from quodlibet.plugins import PluginConfig
from quodlibet.pattern import Pattern
from quodlibet.qltk import Icons
from quodlibet.qltk.textedit import TextView, TextBuffer
from quodlibet.qltk.x import ScrolledWindow, Button

# Plugin Configuration Setup
PLUGIN_ID = "export_clipboard"
_pconfig = PluginConfig(PLUGIN_ID)

# Set defaults
_pconfig.defaults.set("header_pattern", "<albumartist|<albumartist>|<artist>> - <album>\n(<recordingdate|<recordingdate>|<date|<date>|<year>>>)")
_pconfig.defaults.set("track_pattern", "<tracknumber>. <artist> - <title> - <length>")


class ExportToClipboardPlugin(SongsMenuPlugin):
    PLUGIN_ID = PLUGIN_ID
    PLUGIN_NAME = _("Export to Clipboard")
    PLUGIN_DESC = _("Copies formatted tags of selected songs to the clipboard "
                    "using customizable patterns for header and tracks.")
    PLUGIN_ICON = Icons.EDIT_COPY

    def plugin_songs(self, songs):
        if not songs:
            return

        header_pattern_str = _pconfig.gettext("header_pattern")
        track_pattern_str = _pconfig.gettext("track_pattern")

        try:
            header_pattern = Pattern(header_pattern_str)
            track_pattern = Pattern(track_pattern_str)
        except ValueError as e:
            dialog = qltk.ErrorMessage(
                qltk.get_top_parent(self),
                _("Invalid Pattern"),
                _("There is an error in your pattern configuration:\n%s") % str(e)
            )
            dialog.run()
            dialog.destroy()
            return

        output_lines = []

        if songs:
            first_song = songs[0]
            try:
                header_text = header_pattern % first_song
                if header_text.strip():
                    output_lines.append(header_text)
                    output_lines.append("")
            except Exception as e:
                util.print_exc()
                output_lines.append(f"Error: {e}")
                output_lines.append("")

        for song in songs:
            try:
                track_text = track_pattern % song
                if track_text.strip():
                    output_lines.append(track_text)
            except Exception as e:
                util.print_exc()
                output_lines.append(f"{song.get('tracknumber', '?')}. {song.get('title', 'Unknown')}")

        final_output = "\n".join(output_lines)
        clipboard = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
        clipboard.set_text(final_output, -1)
        clipboard.store()

    @classmethod
    def PluginPreferences(cls, parent):
        """
        Builds the preferences UI.
        FIX: Use standard Gtk.Frame instead of qltk.Frame to avoid internal Align conflicts.
        """
        vbox = Gtk.VBox(spacing=0)
        #vbox.set_border_width(30)

        def build_pattern_section(label_text, config_key):
            # 1. Use STANDARD Gtk.Frame, NOT qltk.Frame
            # qltk.Frame injects an Align widget automatically, causing the crash.
            frame = Gtk.Frame(label=label_text)
            frame.set_shadow_type(Gtk.ShadowType.NONE)
            frame.set_label_align(0.0, 0.5)

            # Margins for the frame content
            # frame.set_margin_start(12)
            # frame.set_margin_end(12)
            frame.set_margin_top(6)
            frame.set_margin_bottom(6)

            # 2. Internal container
            inner_vbox = Gtk.VBox(spacing=6)
            # inner_vbox.set_margin_top(6)
            # inner_vbox.set_margin_bottom(6)

            # 3. Text Area
            text_buffer = TextBuffer()
            current_val = _pconfig.gettext(config_key)
            text_buffer.set_text(current_val)

            text_view = TextView(buffer=text_buffer)
            text_view.set_size_request(-1, 80)

            sw = ScrolledWindow()
            sw.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
            sw.set_shadow_type(Gtk.ShadowType.ETCHED_IN)
            sw.add(text_view)

            inner_vbox.pack_start(sw, True, True, 0)

            # 4. Revert Button
            btn_box = Gtk.HBox()
            revert_btn = Button(_("Revert to default"), Icons.DOCUMENT_REVERT)
            revert_btn.set_tooltip_text(_("Reset pattern to default value"))

            def on_revert_clicked(btn):
                default_val = _pconfig.defaults.gettext(config_key)
                text_buffer.set_text(default_val)

            revert_btn.connect("clicked", on_revert_clicked)
            btn_box.pack_start(revert_btn, False, False, 0)

            inner_vbox.pack_start(btn_box, False, False, 0)

            # 5. Connect save on change
            def on_textbuffer_changed(buffer):
                start, end = buffer.get_bounds()
                text = buffer.get_text(start, end, True)
                _pconfig.settext(config_key, text)

            text_buffer.connect("changed", on_textbuffer_changed)

            # 6. Add the internal vbox to the standard Frame
            frame.add(inner_vbox)

            return frame

        # Header Section
        header_frame = build_pattern_section(
            _("Global Information (Header)"),
            "header_pattern"
        )
        vbox.pack_start(header_frame, True, True, 0)

        # Track Section
        track_frame = build_pattern_section(
            _("Track Information (List)"),
            "track_pattern"
        )
        vbox.pack_start(track_frame, True, True, 0)

        vbox.show_all()
        return vbox
