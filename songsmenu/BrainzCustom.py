# Copyright 2005-2010   Joshua Kwan, Michael Ball, Steven Robertson
#                2016   Nick Boultbee
#                2016   Christoph Reiter
#                2026   Yoann Guerin
#
# This program is free software; you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation; either version 2 of the License, or
# (at your option) any later version.

import threading
import time
import os
import json

try:
    import musicbrainzngs
except ImportError as e:
    from quodlibet import plugins
    raise plugins.MissingModulePluginError("musicbrainzngs") from e

from gi.repository import GLib, Gtk, Pango, Gdk
from senf import fsn2text

from quodlibet import _, app, const, util, print_d
from quodlibet.qltk import Dialog, Icons
from quodlibet.qltk.models import ObjectStore
from quodlibet.qltk.views import HintedTreeView, MultiDragTreeView
from quodlibet.plugins import PluginConfig
from quodlibet.plugins.songsmenu import SongsMenuPlugin
from quodlibet.plugins.songshelpers import is_writable, each_song, is_finite
from quodlibet.util import print_exc
from quodlibet.util.i18n import numeric_phrase

# =============================================================================
# UTIL.PY
# =============================================================================

def get_config():
    # Modification of the key to avoid conflicts with the original plugin
    pc = PluginConfig("brainz_custom")

    defaults = pc.defaults
    defaults.set("year_only", False)
    defaults.set("albumartist", True)
    defaults.set("artist_sort", False)
    defaults.set("standard", True)
    defaults.set("labelid2", False)
    defaults.set("recordingdate", True)
    defaults.set("append_language", False)
    defaults.set("append_albumartist", False)
    defaults.set("lang_mapping", '{"eng": "Anglais", "fra": "Français", "spa": "Espagnol", "ger": "Allemand", "ita": "Italien"}')

    return pc

pconfig = get_config()

# =============================================================================
# QUERY.PY
# =============================================================================

class QueryThread:
    """Daemon thread which does HTTP retries and avoids flooding."""

    def __init__(self):
        self.running = True
        self.queue = []
        thread = threading.Thread(target=self.__run)
        thread.daemon = True
        thread.start()

    def add(self, callback, func, *args, **kwargs):
        """Add a func to be evaluated in a background thread.
        Callback will be called with the result from the main thread.
        """
        self.queue.append((callback, func, args, kwargs))

    def stop(self):
        """Stop the background thread."""
        self.running = False

    def __run(self):
        while self.running:
            if self.queue:
                callback, func, args, kwargs = self.queue.pop(0)
                try:
                    res = func(*args, **kwargs)
                except Exception:
                    time.sleep(2)
                    try:
                        res = func(*args, **kwargs)
                    except Exception:
                        print_exc()
                        res = None

                def idle_check(cb, res):
                    if self.running:
                        cb(res)

                GLib.idle_add(idle_check, callback, res)
            time.sleep(1)

# =============================================================================
# MB.PY
# =============================================================================

VARIOUS_ARTISTS_ARTISTID = "89ad4ac3-39f7-470e-963a-56509c546377"

def is_mbid(id_):
    return len(id_) == 36

def search_releases(query):
    """Returns a list of ReleaseResult or raises MusicBrainzError"""
    musicbrainzngs.set_useragent(app.name, const.VERSION)
    return [Release(r) for r in musicbrainzngs.search_releases(query)["release-list"]]

def _get_release(release_id):
    """Returns a release containing all recordings and artists or raises
    MusicBrainzError
    """
    assert is_mbid(release_id)
    return musicbrainzngs.get_release_by_id(
        release_id,
        includes=[
            "recordings", "artists", "artist-credits", "labels",
            "artist-rels", "work-rels", "place-rels",
            "recording-level-rels", "work-level-rels"
        ]
    )["release"]

class Artist:
    def __init__(self, name, sort_name, id_):
        self.name = name
        self.sort_name = sort_name
        self.id = id_

    @property
    def is_various(self):
        return self.id == VARIOUS_ARTISTS_ARTISTID

    @classmethod
    def from_credit(cls, mbcredit):
        artists = []
        for credit in mbcredit:
            try:
                artist = credit["artist"]
            except TypeError:
                pass
            else:
                artists.append(
                    Artist(artist["name"], artist["sort-name"], artist["id"])
                )
        return artists

class ReleaseTrack:
    """Part of a Release, combines per track and per medium data"""

    def __init__(self, mbtrack, discnumber, track_count, disctitle):
        self._mbtrack = mbtrack
        self.discnumber = discnumber
        self.track_count = track_count
        self.disctitle = disctitle

    @property
    def id(self):
        return self._mbtrack["id"]

    @property
    def artists(self):
        return Artist.from_credit(self._mbtrack["artist-credit"])

    @property
    def title(self):
        return self._mbtrack["recording"]["title"]

    @property
    def tracknumber(self):
        return self._mbtrack["position"]

    @property
    def original_date(self):
        """Returns the oldest recording date of the track if available."""
        recording = self._mbtrack.get("recording", {})
        dates = []

        for rel in recording.get("artist-relation-list", []):
            if "begin" in rel:
                dates.append(rel["begin"])

        for rel in recording.get("work-relation-list", []):
            if "begin" in rel:
                dates.append(rel["begin"])

        for rel in recording.get("place-relation-list", []):
            if "begin" in rel:
                dates.append(rel["begin"])

        if dates:
            dates.sort()
            return dates[0]

        return ""

class Release:
    def __init__(self, mbrelease):
        self._mbrelease = mbrelease

    @property
    def labelid(self):
        label_list = self._mbrelease.get("label-info-list", [])
        if not label_list:
            return ""
        return label_list[0].get("catalog-number", "")

    @property
    def id(self):
        return self._mbrelease["id"]

    @property
    def date(self):
        return self._mbrelease.get("date", "")

    @property
    def language(self):
        return self._mbrelease.get("text-representation", {}).get("language", "")

    @property
    def medium_format(self):
        formats = []
        for medium in self._mbrelease["medium-list"]:
            format_ = medium.get("format", "")
            if format_:
                formats.append(format_)
        formats = util.list_unique(formats)
        return "/".join(formats)

    @property
    def country(self):
        return self._mbrelease.get("country", "")

    @property
    def disc_count(self):
        return self._mbrelease["medium-count"]

    @property
    def track_count(self):
        track_count = 0
        for medium in self._mbrelease["medium-list"]:
            if "track-count" in medium:
                track_count += medium["track-count"]
            if "pregap" in medium:
                track_count += 1
        return track_count

    @property
    def tracks(self):
        tracks = []
        for medium in self._mbrelease["medium-list"]:
            disc = medium["position"]
            title = medium.get("title", "")
            track_count = medium["track-count"]
            if "pregap" in medium:
                track_count += 1
                tracks.append(ReleaseTrack(medium["pregap"], disc, track_count, title))
            for track in medium["track-list"]:
                tracks.append(ReleaseTrack(track, disc, track_count, title))
        return tracks

    @property
    def title(self):
        return self._mbrelease["title"]

    @property
    def is_single_artist(self):
        ids = [a.id for a in self.artists]
        for track in self.tracks:
            track_ids = [a.id for a in track.artists]
            if ids != track_ids:
                return False
        return True

    @property
    def is_various_artists(self):
        artists = self.artists
        return len(artists) == 1 and artists[0].is_various

    @property
    def artists(self):
        return Artist.from_credit(self._mbrelease["artist-credit"])

    def fetch_full(self):
        return Release(_get_release(self.id))

# =============================================================================
# WIDGETS.PY
# =============================================================================

def get_artist(album):
    for tag in ["albumartist", "artist", "performer"]:
        names = set()
        for song in album:
            for single in filter(None, song.get(tag, "").split("\n")):
                names.add(single)
        if len(names) == 1:
            return names.pop()
        if len(names) > 1:
            return None
    return None

def get_trackcount(album):
    parts = []
    for song in album:
        parts.extend(song.get("tracknumber", "0").split("/"))

    max_count = len(album)
    for part in parts:
        try:
            tracks = int(part)
        except ValueError:
            continue
        max_count = max(max_count, tracks)

    return max_count

def build_query(album):
    if not album:
        return ""

    alb = '"{}"'.format(album[0].comma("album").replace('"', ""))
    art = get_artist(album)
    if art:
        art_safe = art.replace('"', "")
        alb = f'{alb} AND artist:"{art_safe}"'
    return f"{alb} AND tracks:{get_trackcount(album):d}"

class ResultComboBox(Gtk.ComboBox):
    def __init__(self, model):
        super().__init__(model=model)
        render = Gtk.CellRendererText()
        render.set_fixed_height_from_font(2)

        def celldata(layout, cell, model, iter_, data):
            release = model.get_value(iter_)
            extra_info = ", ".join(
                filter(
                    None,
                    [
                        util.escape(release.date),
                        util.escape(release.country),
                        util.escape(release.medium_format),
                        util.escape(release.labelid),
                    ],
                )
            )

            artist_names = [a.name for a in release.artists]
            disc_count = release.disc_count
            track_count = release.track_count

            discs_text = numeric_phrase("%d disc", "%d discs", disc_count)
            tracks_text = numeric_phrase("%d track", "%d tracks", track_count)

            markup = "{}\n{} - {}, {} ({})".format(
                util.bold(release.title),
                util.escape(", ".join(artist_names)),
                util.escape(discs_text),
                util.escape(tracks_text),
                extra_info,
            )
            cell.set_property("markup", markup)

        self.pack_start(render, True)
        self.set_cell_data_func(render, celldata, None)

class ResultTreeView(HintedTreeView, MultiDragTreeView):
    def __init__(self, album):
        self.album = album
        self._release = None
        self.model = ObjectStore()
        self.model.append_many(album)

        # État des options
        self.use_recording_date = True
        self.col_toggles = {}

        super().__init__(self.model)
        self.set_headers_clickable(True)
        self.set_rules_hint(True)

        self.set_reorderable(False)
        target_entry = Gtk.TargetEntry.new("SAME_TREE_MODEL_ROW", Gtk.TargetFlags.SAME_WIDGET, 0)
        self.enable_model_drag_source(Gdk.ModifierType.BUTTON1_MASK, [target_entry], Gdk.DragAction.MOVE)
        self.enable_model_drag_dest([target_entry], Gdk.DragAction.MOVE)

        self.connect("drag-data-get", self._on_drag_data_get)
        self.connect("drag-data-received", self._on_drag_data_received)

        self.get_selection().set_mode(Gtk.SelectionMode.MULTIPLE)

        mode = Pango.EllipsizeMode

        # Dictionnaire pour stocker les colonnes par leur tag_id (évite les index en dur !)
        self._cols_by_tag = {}

        # Liste des colonnes: (Titre, fonction_données, redimensionnable, ellipsize, identifiant_tag_pour_sauvegarde)
        cols = [
            (_("Match"), self.__match_datafunc, False, mode.END, None),
            (_("Filename"), self.__name_datafunc, True, mode.MIDDLE, None),
            (_("File length"), self.__length_datafunc, False, mode.END, None),
            (_("MB length"), self.__mblength_datafunc, False, mode.END, None),
            (_("Disc"), self.__disc_datafunc, False, mode.END, "disc"),
            (_("Track"), self.__track_datafunc, False, mode.END, "track"),
            (_("Title"), self.__title_datafunc, True, mode.END, "title"),
            (_("Artist"), self.__artist_datafunc, True, mode.END, "artist"),
            (_("Language"), self.__lang_datafunc, False, mode.END, "language"),
            (_("Date"), self.__orig_date_datafunc, False, mode.END, "date"),
        ]

        for title, func, resize, mode, tag_id in cols:
            render = Gtk.CellRendererText()
            render.set_property("ellipsize", mode)
            col = Gtk.TreeViewColumn()

            # Ajout de case à cocher pour toutes les colonnes ayant un tag_id
            if tag_id:
                self._cols_by_tag[tag_id] = col  # On stocke la référence de la colonne
                hbox = Gtk.HBox(spacing=4)
                chk = Gtk.CheckButton()
                chk.set_active(True)
                chk.set_can_focus(False)

                chk.set_receives_default(False)

                lbl = Gtk.Label(label=title)
                hbox.pack_start(chk, False, False, 0)
                hbox.pack_start(lbl, True, True, 0)
                hbox.show_all()
                col.set_widget(hbox)
                self.col_toggles[tag_id] = chk

                col.set_clickable(True)
                col.connect("clicked", lambda c, cb=chk: cb.set_active(not cb.get_active()))
            else:
                col.set_title(title)

            col.pack_start(render, True)
            col.set_cell_data_func(render, func)
            col.set_resizable(resize)
            col.set_expand(resize)
            self.append_column(col)

    def get_active_tags(self):
        """Returns a set of tag IDs that are currently checked in the column headers."""
        return {tag_id for tag_id, chk in self.col_toggles.items() if chk.get_active()}

    def _on_drag_data_get(self, treeview, context, selection_data, info, time):
        selection_data.set(selection_data.get_target(), 8, b"1")

    def _on_drag_data_received(self, treeview, context, x, y, selection_data, info, time):
        model = treeview.get_model()
        selection = treeview.get_selection()

        model_paths = selection.get_selected_rows()[1]
        if not model_paths:
            context.finish(False, False, time)
            return

        objs_to_move = [model[p][0] for p in model_paths]

        drop_info = treeview.get_dest_row_at_pos(x, y)
        dest_index = len(model)

        if drop_info:
            path, position = drop_info
            dest_index = path.get_indices()[0]

            selected_indices = [p.get_indices()[0] for p in model_paths]
            if dest_index in selected_indices:
                context.finish(True, False, time)
                return

            if position in (Gtk.TreeViewDropPosition.AFTER, Gtk.TreeViewDropPosition.INTO_OR_AFTER):
                dest_index += 1

        all_objs = [row[0] for row in model]

        remaining_objs = [obj for obj in all_objs if obj not in objs_to_move]

        count_before_dest = sum(1 for obj in objs_to_move if all_objs.index(obj) < dest_index)

        final_dest_index = dest_index - count_before_dest

        final_dest_index = max(0, min(final_dest_index, len(remaining_objs)))

        for i, obj in enumerate(objs_to_move):
            remaining_objs.insert(final_dest_index + i, obj)

        def update_model():
            self.model.clear()
            self.model.append_many(remaining_objs)

            selection.unselect_all()
            for i, obj in enumerate(remaining_objs):
                if obj in objs_to_move:
                    selection.select_path(Gtk.TreePath(i))

            return False

        GLib.idle_add(update_model)

        context.finish(True, False, time)

    def iter_tracks(self):
        tracks = self._tracks
        for idx, (song,) in enumerate(self.model):
            if song is None:
                continue
            if idx >= len(tracks):
                continue
            track = tracks[idx]
            yield (self._release, track, song)

    def update_release(self, full_release):
        if full_release is not None:
            tracks = full_release.tracks
        else:
            tracks = []

        for _i in range(len(self.model), len(tracks)):
            self.model.append((None,))
        for _i in range(len(self.model), len(tracks), -1):
            if self.model[-1][0] is not None:
                break
            itr = self.model.get_iter_from_string(str(len(self.model) - 1))
            self.model.remove(itr)

        self._release = full_release

        for row in self.model:
            self.model.row_changed(row.path, row.iter)

        has_artists = bool(list(filter(lambda t: t.artists, tracks)))

        # On utilise maintenant le dictionnaire pour cibler les bonnes colonnes dynamiquement
        if "artist" in self._cols_by_tag:
            self._cols_by_tag["artist"].set_visible(has_artists)

        if "language" in self._cols_by_tag:
            self._cols_by_tag["language"].set_visible(bool(full_release))

        if "date" in self._cols_by_tag:
            self._cols_by_tag["date"].set_visible(bool(full_release))

        if "disc" in self._cols_by_tag:
            self._cols_by_tag["disc"].set_visible(bool(full_release) and bool(full_release.disc_count > 1))

        self.columns_autosize()

    @property
    def _tracks(self):
        if self._release is None:
            return []
        return self._release.tracks

    def __match_datafunc(self, col, cell, model, itr, data):
        """Calcule un indice de confiance (Match) basé sur la durée."""
        idx = model.get_path(itr)[0]
        song = model[itr][0]

        if not song or idx >= len(self._tracks):
            cell.set_property("text", "")
            return

        mb_track = self._tracks[idx]
        if not mb_track:
            cell.set_property("text", "")
            return

        # Quod Libet stocke la durée brute en secondes via le tag virtuel "~#length"
        local_length = song.get("~#length")

        mb_length_ms = None
        if hasattr(mb_track, '_mbtrack') and isinstance(mb_track._mbtrack, dict):
            mb_length_ms = mb_track._mbtrack.get('length')

        if local_length and mb_length_ms:
            local_sec = float(local_length)
            mb_sec = float(mb_length_ms) / 1000.0

            diff = abs(local_sec - mb_sec)

            # Algorithme basique: 100% si parfait, perd 2% par seconde d'écart
            score = max(0, 100 - (diff * 2))

            # Code couleur pour une meilleure lisibilité visuelle
            if score >= 98:
                color = "green"
            elif score >= 90:
                color = "orange"
            else:
                color = "red"

            cell.set_property("markup", f"<span foreground='{color}'>{int(score)}%</span>")
        else:
            cell.set_property("text", "?")

    def __name_datafunc(self, col, cell, model, itr, data):
        song = model[itr][0]
        if song:
            cell.set_property("text", fsn2text(song("~basename")))
        else:
            cell.set_property("text", "")

    def __track_datafunc(self, col, cell, model, itr, data):
        idx = model.get_path(itr)[0]
        if idx >= len(self._tracks):
            cell.set_property("text", "")
        else:
            cell.set_property("text", self._tracks[idx].tracknumber)

    def __disc_datafunc(self, col, cell, model, itr, data):
        idx = model.get_path(itr)[0]
        if idx >= len(self._tracks):
            cell.set_property("text", "")
        else:
            cell.set_property("text", self._tracks[idx].discnumber)

    def __title_datafunc(self, col, cell, model, itr, data):
        idx = model.get_path(itr)[0]
        if idx >= len(self._tracks):
            cell.set_property("text", "")
        else:
            cell.set_property("text", self._tracks[idx].title)

    def __artist_datafunc(self, col, cell, model, itr, data):
        idx = model.get_path(itr)[0]
        if idx >= len(self._tracks):
            cell.set_property("text", "")
        else:
            names = [a.name for a in self._tracks[idx].artists]
            cell.set_property("text", ", ".join(names))

    def __length_datafunc(self, col, cell, model, itr, data):
        """Affiche la durée du fichier local"""
        song = model[itr][0]

        if song:
            #print_d(f"Durée : {song('~length', '')}")
            cell.set_property("text", song("~length", ""))
        else:
            cell.set_property("text", "--:--")

    def __mblength_datafunc(self, col, cell, model, itr, data):
        """Affiche la durée récupérée sur MusicBrainz"""

        idx = model.get_path(itr)[0]
        if idx >= len(self._tracks):
            cell.set_property("text", "")
        else:
            if self._tracks[idx]:
                length_ms = None
                if hasattr(self._tracks[idx], '_mbtrack') and isinstance(self._tracks[idx]._mbtrack, dict):
                    length_ms = self._tracks[idx]._mbtrack.get('length')
                    if length_ms:
                        secondes = int(length_ms) // 1000
                        minutes = secondes // 60
                        secondes_restantes = secondes % 60
                        duree_texte = f"{minutes}:{secondes_restantes:02d}"
                        cell.set_property("text", duree_texte)
                        #print_d(f"Durée MB : {length_ms} - {duree_texte}")

    def __lang_datafunc(self, col, cell, model, itr, data):
        if self._release:
            #cell.set_property("text", self._release.language)
            cell.set_property("text", translate_language(self._release.language))
        else:
            cell.set_property("text", "")

    def __orig_date_datafunc(self, col, cell, model, itr, data):
        idx = model.get_path(itr)[0]
        if idx >= len(self._tracks):
            cell.set_property("text", "")
            return

        date = ""
        # On lit l'état de l'option (date spécifique vs date release)
        if self.use_recording_date:
            date = self._tracks[idx].original_date

        if not date and self._release:
            date = self._release.date

        # Reflet de la préférence year_only sur l'affichage TreeView
        if date and pconfig.getboolean("year_only"):
            date = date.split("-")[0]

        cell.set_property("text", date)

def build_song_data(release, track, use_rec_date=True):
    """Returns a dict of tags to apply to a song."""
    meta = {}

    def join(l):
        return "\n".join(l)

    meta["tracknumber"] = "%s/%d" % (track.tracknumber, track.track_count)
    if release.disc_count > 1:
        meta["discnumber"] = "%s/%d" % (track.discnumber, release.disc_count)
    else:
        meta["discnumber"] = ""
    meta["title"] = track.title
    meta["musicbrainz_releasetrackid"] = track.id
    meta["musicbrainz_trackid"] = ""

    meta["discsubtitle"] = track.disctitle

    meta["album"] = release.title

    # Prise en compte de l'option de date
    track_date = track.original_date if use_rec_date else ""
    meta["date"] = track_date if track_date else release.date

    if release.language:
        #meta["language"] = release.language
        meta["language"] = translate_language(release.language)


    meta["musicbrainz_albumid"] = release.id
    meta["labelid"] = release.labelid

    if not release.is_single_artist and not release.is_various_artists:
        artists = release.artists
        meta["albumartist"] = join([a.name for a in artists])
        meta["albumartistsort"] = join([a.sort_name for a in artists])
        meta["musicbrainz_albumartistid"] = join([a.id for a in artists])
    else:
        meta["albumartist"] = ""
        meta["albumartistsort"] = ""
        meta["musicbrainz_albumartistid"] = ""

    meta["artist"] = join([a.name for a in track.artists])
    meta["artistsort"] = join([a.sort_name for a in track.artists])
    meta["musicbrainz_artistid"] = join([a.id for a in track.artists])
    meta["musicbrainz_releasetrackid"] = track.id

    if meta["albumartist"] == meta["albumartistsort"]:
        meta["albumartistsort"] = ""
    if meta["artist"] == meta["artistsort"]:
        meta["artistsort"] = ""

    for key, value in meta.items():
        meta[key] = str(value)

    return meta

def apply_options(meta, year_only, albumartist, artistsort, musicbrainz, labelid):
    if year_only and "date" in meta:
        meta["date"] = meta["date"].split("-", 1)[0]
    if not albumartist:
        meta["albumartist"] = ""
    if not artistsort:
        meta["albumartistsort"] = ""
        meta["artistsort"] = ""
    if not musicbrainz:
        for key in meta:
            if key.startswith("musicbrainz_"):
                meta[key] = ""
    if not labelid:
        meta["labelid"] = ""

def apply_to_song(meta, song):
    for key, value in meta.items():
        if not value:
            song.remove(key)
        else:
            assert isinstance(value, str)
            song[key] = value

def sort_key(song):
    return util.human_sort_key(fsn2text(song("~filename")))

class SearchWindow(Dialog):
    def __init__(self, parent, album):
        self.album = album
        self.album.sort(key=sort_key)

        self._resultlist = ObjectStore()
        self._releasecache = {}
        self._qthread = QueryThread()
        self.current_release = None

        super().__init__(_("MusicBrainz lookup"))

        self.add_button(_("_Cancel"), Gtk.ResponseType.REJECT)
        self.add_icon_button(_("_Save"), Icons.DOCUMENT_SAVE, Gtk.ResponseType.ACCEPT)

        self.set_default_size(1300, 600)
        self.set_border_width(5)
        self.set_transient_for(parent)

        save_button = self.get_widget_for_response(Gtk.ResponseType.ACCEPT)
        save_button.set_sensitive(False)

        vb = Gtk.VBox()
        vb.set_spacing(8)

        # -- Search Bar --
        hb = Gtk.HBox()
        hb.set_spacing(8)
        sq = self.search_query = Gtk.Entry()
        sq.connect("activate", self._do_query)

        sq.set_text(build_query(album))

        lbl = Gtk.Label(label=_("_Query:"))
        lbl.set_use_underline(True)
        lbl.set_mnemonic_widget(sq)
        stb = self.search_button = Gtk.Button(label=_("S_earch"), use_underline=True)
        stb.connect("clicked", self._do_query)
        hb.pack_start(lbl, False, True, 0)
        hb.pack_start(sq, True, True, 0)
        hb.pack_start(stb, False, True, 0)
        vb.pack_start(hb, False, True, 0)

        # -- Helpers Buttons Row --
        helpers_box = Gtk.HBox()
        helpers_box.set_spacing(4)

        ref_song = self.album[0] if self.album else None

        def create_helper_btn(label, tag_key=None, prefix="", is_filename=False):
            btn = Gtk.Button(label=label)
            btn.set_can_focus(False)

            enabled = True
            if not is_filename and tag_key and ref_song:
                val = ref_song.get(tag_key, "")
                if not val:
                    enabled = False

            btn.set_sensitive(enabled)
            btn.connect("clicked", self._on_helper_clicked, tag_key, prefix, is_filename)
            return btn

        helpers_box.pack_start(create_helper_btn("[Artist]", "artist", ' AND artist:'), False, False, 0)
        helpers_box.pack_start(create_helper_btn("[Album]", "album", ' AND release:'), False, False, 0)
        helpers_box.pack_start(create_helper_btn("[Album Artist]", "albumartist", ' AND artist:'), False, False, 0)
        helpers_box.pack_start(create_helper_btn("[Tracks]", "tracknumber", ' AND tracks:'), False, False, 0)
        helpers_box.pack_start(create_helper_btn("[Filename]", is_filename=True, prefix=' '), False, False, 0)

        vb.pack_start(helpers_box, False, True, 0)

        self.result_combo = ResultComboBox(self._resultlist)
        self.result_combo.connect("changed", self._result_changed)
        vb.pack_start(self.result_combo, False, True, 0)

        # -- Options Additionnelles --
        opt_box = Gtk.HBox()
        self.chk_use_rec_date = Gtk.CheckButton(label=_("Use recording dates if available"))
        self.chk_use_rec_date.set_active(True)
        self.chk_use_rec_date.connect("toggled", self._on_rec_date_toggled)
        opt_box.pack_start(self.chk_use_rec_date, False, False, 0)
        vb.pack_start(opt_box, False, True, 0)

        rhb = Gtk.HBox()
        rl = Gtk.Label()
        rl.set_markup(_("Results <i>(drag to reorder)</i>"))
        rl.set_alignment(0, 0.5)
        rhb.pack_start(rl, False, True, 0)
        rl = self.result_label = Gtk.Label(label="")
        rhb.pack_end(rl, False, True, 0)
        vb.pack_start(rhb, False, True, 0)
        sw = Gtk.ScrolledWindow()
        sw.set_shadow_type(Gtk.ShadowType.IN)
        sw.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.ALWAYS)
        rtv = self.result_treeview = ResultTreeView(self.album)
        rtv.set_border_width(8)
        sw.add(rtv)
        vb.pack_start(sw, True, True, 0)

        self.get_action_area().set_border_width(4)
        self.get_content_area().pack_start(vb, True, True, 0)
        self.connect("response", self._on_response)
        self.connect("destroy", self._on_destroy)

        stb.emit("clicked")
        self.get_child().show_all()

    def _on_rec_date_toggled(self, btn):
        """Met à jour le TreeView lorsque l'option de date change."""
        self.result_treeview.use_recording_date = btn.get_active()
        for row in self.result_treeview.model:
            self.result_treeview.model.row_changed(row.path, row.iter)

    def _on_helper_clicked(self, btn, tag_key, prefix, is_filename):
        if not self.album:
            return

        song = self.album[0]
        text_to_append = ""

        if is_filename:
            fpath = song("~filename")
            dname = os.path.dirname(fpath)
            dname_display = fsn2text(dname)
            text_to_append = f'{prefix}"{dname_display}"'

        elif tag_key == "tracknumber":
            count = get_trackcount(self.album)
            text_to_append = f'{prefix}{count}'
        elif tag_key:
            val = song.get(tag_key, "")
            if val:
                val = val.replace('"', '')
                text_to_append = f'{prefix}"{val}"'

        if text_to_append:
            pos = self.search_query.get_position()
            selection = self.search_query.get_selection_bounds()

            if selection:
                self.search_query.delete_text(selection[0], selection[1])
                pos = selection[0]

            current_text = self.search_query.get_text()
            if pos > 0 and current_text[pos-1] != " " and not text_to_append.startswith(" "):
                 text_to_append = " " + text_to_append

            self.search_query.insert_text(text_to_append, pos)
            self.search_query.set_position(pos + len(text_to_append))
            self.search_query.grab_focus()

    def _on_destroy(self, *args):
        self._qthread.stop()

    def _on_response(self, widget, response):
        if response != Gtk.ResponseType.ACCEPT:
            self.destroy()
            return
        self._save()

    def _save(self):
        year_only = pconfig.getboolean("year_only")
        albumartist = pconfig.getboolean("albumartist")
        artistsort = pconfig.getboolean("artist_sort")
        musicbrainz = pconfig.getboolean("standard")
        labelid = pconfig.getboolean("labelid2")
        recordingdate = pconfig.getboolean("recordingdate")
        append_lang = pconfig.getboolean("append_language")
        append_albumartist = pconfig.getboolean("append_albumartist")

        use_rec_date = self.chk_use_rec_date.get_active()
        active_tags = self.result_treeview.get_active_tags()

        recordingdate_tag = ""
        if recordingdate:
            if self.current_release and "date" in active_tags:
                rec_years = set()
                for track in self.current_release.tracks:
                    if track.original_date:
                        year = track.original_date.split("-")[0]
                        if year and len(year) == 4 and year.isdigit():
                            rec_years.add(year)

                if rec_years:
                    min_year = min(rec_years)
                    max_year = max(rec_years)
                    if min_year != max_year:
                        recordingdate_tag = f"{min_year}-{max_year}"

        for release, track, song in self.result_treeview.iter_tracks():
            meta = build_song_data(release, track, use_rec_date)

            if recordingdate and recordingdate_tag:
                meta["recordingdate"] = recordingdate_tag

            if "disc" not in active_tags:
                meta.pop("discnumber", None)
                meta.pop("discsubtitle", None)
            if "track" not in active_tags:
                meta.pop("tracknumber", None)
            if "title" not in active_tags:
                meta.pop("title", None)
            if "artist" not in active_tags:
                meta.pop("artist", None)
                meta.pop("artistsort", None)
                meta.pop("musicbrainz_artistid", None)
                meta.pop("albumartist", None)
                meta.pop("albumartistsort", None)
                meta.pop("musicbrainz_albumartistid", None)
            if "language" not in active_tags:
                meta.pop("language", None)
            if "date" not in active_tags:
                meta.pop("date", None)
                meta.pop("recordingdate", None)

            apply_options(
                meta, year_only, albumartist, artistsort, musicbrainz, labelid
            )

            if append_lang and "language" in meta and "language" in song:
                anciennes_langues = song.get("language", [])
                if isinstance(anciennes_langues, str):
                    anciennes_langues = [anciennes_langues]
                elif not isinstance(anciennes_langues, list):
                    anciennes_langues = list(anciennes_langues)

                nouvelles_langues = meta["language"].split('\n')
                for lang in nouvelles_langues:
                    if lang and lang not in anciennes_langues:
                        anciennes_langues.append(lang)
                meta["language"] = "\n".join(anciennes_langues)

            if append_albumartist and "albumartist" in meta and "albumartist" in song:
                anciens_artistes = song.get("albumartist", [])
                if isinstance(anciens_artistes, str):
                    anciens_artistes = [anciens_artistes]
                elif not isinstance(anciens_artistes, list):
                    anciens_artistes = list(anciens_artistes)

                nouveaux_artistes = meta["albumartist"].split('\n')
                for art in nouveaux_artistes:
                    if art and art not in anciens_artistes:
                        anciens_artistes.append(art)
                meta["albumartist"] = "\n".join(anciens_artistes)

            apply_to_song(meta, song)

        self.destroy()

    def _do_query(self, *args):
        query = self.search_query.get_text()

        if not query:
            self.result_label.set_markup(util.bold(_("Please enter a query.")))
            self.search_button.set_sensitive(True)
            return

        self.result_label.set_markup(util.italic(_("Searching…")))
        self._qthread.add(self._process_results, search_releases, query)

    def _process_results(self, results):
        self._resultlist.clear()
        self.search_button.set_sensitive(True)

        if results is None:
            self.result_label.set_text(_("Error encountered. Please retry."))
            self.search_button.set_sensitive(True)
            return

        self._resultlist.append_many(results)

        if len(results) > 0:
            self.result_label.set_markup(util.italic(_("Loading result…")))
            self.result_combo.set_active(0)
        else:
            self.result_label.set_markup(_("No results found."))

    def _result_changed(self, combo):
        idx = combo.get_active()
        if idx == -1:
            return
        release = self._resultlist[idx][0]

        if release.id in self._releasecache:
            self._update_result(self._releasecache[release.id])
        else:
            self.result_label.set_markup(util.italic(_("Loading result…")))
            self.result_treeview.update_release(None)
            self._qthread.add(self._update_result, release.fetch_full)

    def _update_result(self, full_release):
        if full_release is None:
            self.result_label.set_text(_("Error encountered. Please retry."))
            return

        self.result_label.set_text("")
        self._releasecache.setdefault(full_release.id, full_release)

        self.result_treeview.update_release(full_release)
        self.current_release = full_release
        save_button = self.get_widget_for_response(Gtk.ResponseType.ACCEPT)
        save_button.set_sensitive(True)


# =============================================================================
# LANGUAGE WIDGETS
# =============================================================================

def translate_language(code):
    """Traduit un code ISO (ou autre) selon le mapping défini dans les préférences."""
    if not code:
        return ""
    try:
        mapping = json.loads(pconfig.get("lang_mapping"))
        # On essaie de traduire, sinon on renvoie le code original
        return mapping.get(code.lower(), code)
    except Exception:
        return code

class LangMappingBox(Gtk.VBox):
    """Widget pour gérer le mapping des langues dans les préférences."""
    def __init__(self):
        super().__init__(spacing=4)
        self.set_border_width(4)

        lbl = Gtk.Label(xalign=0)
        lbl.set_markup(util.bold(_("Correspondance des langues (ex: eng -> Anglais) :")))
        self.pack_start(lbl, False, False, 0)

        # Modèle : [Code ISO, Nom Affiché]
        self.store = Gtk.ListStore(str, str)
        self._load_data()

        self.tree = Gtk.TreeView(model=self.store)
        self.tree.set_rules_hint(True)

        # Colonne Code ISO
        renderer1 = Gtk.CellRendererText(editable=True)
        renderer1.connect("edited", self._on_code_edited)
        col1 = Gtk.TreeViewColumn("Code", renderer1, text=0)
        col1.set_min_width(80)
        self.tree.append_column(col1)

        # Colonne Nom
        renderer2 = Gtk.CellRendererText(editable=True)
        renderer2.connect("edited", self._on_name_edited)
        col2 = Gtk.TreeViewColumn("Traduction", renderer2, text=1)
        col2.set_expand(True)
        self.tree.append_column(col2)

        sw = Gtk.ScrolledWindow()
        sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        sw.set_min_content_height(150)
        sw.add(self.tree)
        self.pack_start(sw, True, True, 0)

        # Boutons d'action
        bbox = Gtk.HBox(spacing=4)
        add_btn = Gtk.Button(label=_("Ajouter"))
        add_btn.connect("clicked", self._on_add_clicked)
        rem_btn = Gtk.Button(label=_("Supprimer"))
        rem_btn.connect("clicked", self._on_remove_clicked)
        bbox.pack_start(add_btn, True, True, 0)
        bbox.pack_start(rem_btn, True, True, 0)
        self.pack_start(bbox, False, False, 0)

    def _load_data(self):
        try:
            data = json.loads(pconfig.get("lang_mapping"))
            for k, v in sorted(data.items()):
                self.store.append([k, v])
        except Exception:
            pass

    def _save_data(self):
        data = {}
        for row in self.store:
            if row[0]: data[row[0].strip().lower()] = row[1].strip()
        pconfig.set("lang_mapping", json.dumps(data))

    def _on_code_edited(self, renderer, path, new_text):
        self.store[path][0] = new_text
        self._save_data()

    def _on_name_edited(self, renderer, path, new_text):
        self.store[path][1] = new_text
        self._save_data()

    def _on_add_clicked(self, btn):
        itr = self.store.append(["", ""])
        path = self.store.get_path(itr)
        self.tree.set_cursor(path, self.tree.get_column(0), True)

    def _on_remove_clicked(self, btn):
        selection = self.tree.get_selection()
        model, itr = selection.get_selected()
        if itr:
            model.remove(itr)
            self._save_data()

# =============================================================================
# __INIT__.PY (Classe principale du plugin)
# =============================================================================

class BrainzCustom(SongsMenuPlugin):
    PLUGIN_ID = "MusicBrainz_2"
    PLUGIN_NAME = _("Recherche MusicBrainz 2")
    PLUGIN_ICON = Icons.MEDIA_OPTICAL
    PLUGIN_DESC = _("Re-tags an album based on a MusicBrainz search.")

    plugin_handles = each_song(is_writable, is_finite)

    def plugin_albums(self, albums):
        if not albums:
            return

        def win_finished_cb(widget, *args):
            if albums:
                start_processing(albums.pop(0))
            else:
                self.plugin_finish()

        def start_processing(disc):
            win = SearchWindow(self.plugin_window, disc)
            win.connect("destroy", win_finished_cb)
            win.show()

        start_processing(albums.pop(0))

    @classmethod
    def PluginPreferences(cls, win):
        items = [
            ("year_only", _('Only use year for "date" tag')),
            ("albumartist", _('Write "_albumartist" when needed')),
            ("artist_sort", _("Write sort tags for artist names")),
            ("standard", _("Write _standard MusicBrainz tags")),
            ("labelid2", _('Write "labelid" tag')),
            ("recordingdate", _('Write "recordingdate" tag (first & last year)')),
            ("append_language", _('Append values to "language" tag instead of replacing')),
            ("append_albumartist", _('Append values to "albumartist" tag instead of replacing')),
        ]

        vb = Gtk.VBox()
        vb.set_spacing(8)

        for key, label in items:
            ccb = pconfig.ConfigCheckButton(label, key, populate=True)
            vb.pack_start(ccb, True, True, 0)

        vb.pack_start(LangMappingBox(), True, True, 0)

        return vb
