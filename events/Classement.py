#
# Classement: a Quod Libet plugin for sorting my library.
# Copyright (C) 2022 Yoann GUERIN
#
# This program is free software; you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation; either version 2 of the License, or
# (at your option) any later version.

from gi.repository import Gtk

from quodlibet import _, print_d, app
from quodlibet.plugins.events import EventPlugin
from quodlibet.plugins.gui import UserInterfacePlugin
from quodlibet.qltk import Icons, add_css, Button, ToggleButton
from quodlibet.qltk.x import ScrolledWindow, SymbolicIconImage, \
    SmallImageButton, SmallImageToggleButton, MenuItem, RadioMenuItem

class Classement(EventPlugin, UserInterfacePlugin):

    PLUGIN_ID = 'classement'
    PLUGIN_NAME = "Classement"
    PLUGIN_DESC = "Permet de ranger plus facilement les albums"
    genres = {
         "Ambient":None
        ,"Blues":None
        ,"Celtique":None
        ,"Chanson":None
        ,"Classique":None
        ,"Dub":None
        ,"Electro":None
        ,"Folk":None
        ,"Funk":None
        ,"Hip-Hop":None
        ,"Jazz":None
        ,"Latin":None
        ,"New Age":None
        ,"Pop":None
        ,"Reggae":None
        ,"Rock":None
        ,"Ska":None
        ,"Soul":None
        ,"Swing":None
        ,"Tarantelle":None
        ,"Traditionnel":None
        ,"Tribal":None
        ,"Tzigane":None
        ,"Divers":None
    }
    moods = {
         "Planant":None
        ,"Calme":None
        ,"Cool":None
        ,"Dansant":None
        ,"Énervé":None
        ,"Épique":None
        ,"Expérimental":None
        ,"Psychédélique":None
        ,"Progressif":None
        ,"Kitch":None
        ,"Sombre":None
        ,"Joyeux":None
        ,"Solo":None
        ,"Chant":None
        ,"Chambre":None
        ,"Orchestral":None
        ,"Opéra":None
    }
    languages = {
         "Anglais":None
        ,"Français":None
        ,"Italien":None
        ,"Oriental":None
        ,"Turc":None
        ,"Espagnol":None
        ,"Various":None
    }
    songs = []
    selectedGenres = []
    selectedMoods = []
    selectedLanguages = []
    selectedDate = 0
    selectedCompilation = False
    selectedLive = False
    selectedMusicbrainz = False
    selectedMix = False
    selectedIncomplete = False
    selectedCorrupted = False
    buttonCssOff = "* { padding: 0px; background:#EEE; color: #555; }"
    buttonCssOn  = "* { padding: 0px; background:#759; color: #FFF; }"

    def enabled(self):
        self.scrolled_window = Gtk.ScrolledWindow()
        self.scrolled_window.set_policy(Gtk.PolicyType.AUTOMATIC,
                                        Gtk.PolicyType.AUTOMATIC)
        self.adjustment = self.scrolled_window.get_vadjustment()

        col  = Gtk.VBox()
        cols = Gtk.HBox(spacing=1)
        col1 = Gtk.VBox()
        col2 = Gtk.VBox()

        self.sortGenreBut = Button("Tri Genres & Groupes")
        self.sortGenreBut.connect("clicked", self.sort_genres)
        add_css(self.sortGenreBut, "* { padding: 0px; background:#070; color: #FFF; }")
        col.pack_end(self.sortGenreBut, False, False, 0)

        self.majButton = Button("Mise à jour")
        self.majButton.connect("clicked", self.maj_songs)
        add_css(self.majButton, "* { padding: 0px; background:#D00; color: #FFF; }")
        col.pack_end(self.majButton, False, False, 0)

        #self._label = Gtk.Label("Rien...")
        #col.pack_end(self._label, False, False, 3)

        titre1 = Gtk.Label("Genres :")
        titre1.set_markup("<b>Genres :</b>")
        col1.pack_start(titre1, False, False, 2)

        for genreName in self.genres:
            self.genres[genreName] = Gtk.ToggleButton(genreName)
            self.genres[genreName].set_active(False)
            self.genres[genreName].connect("toggled", self.on_genre_toggle)
            add_css(self.genres[genreName], self.buttonCssOff)
            col1.pack_start(self.genres[genreName], False, False, 0)

        titre2 = Gtk.Label("Mood :")
        titre2.set_markup("<b>Mood :</b>")
        col2.pack_start(titre2, False, False, 2)

        for moodName in self.moods:
            if (moodName == "Solo"):
                titre2b = Gtk.Label("Classique :")
                titre2b.set_markup("<b>Classique :</b>")
                col2.pack_start(titre2b, False, False, 2)
            self.moods[moodName] = Gtk.ToggleButton(moodName)
            self.moods[moodName].set_active(False)
            self.moods[moodName].connect("toggled", self.on_mood_toggle)
            add_css(self.moods[moodName], self.buttonCssOff)
            col2.pack_start(self.moods[moodName], False, False, 0)

        spacer = Gtk.Box()
        col2.pack_start(spacer, False, False, 3)

        titre3 = Gtk.Label()
        titre3.set_markup("<b>Langues :</b>")
        col2.pack_start(titre3, False, False, 2)
        for languageName in self.languages:
            self.languages[languageName] = Gtk.ToggleButton(languageName)
            self.languages[languageName].set_active(False)
            self.languages[languageName].connect("toggled", self.on_language_toggle)
            add_css(self.languages[languageName], self.buttonCssOff)
            col2.pack_start(self.languages[languageName], False, False, 0)

        spacer2 = Gtk.Box()
        col1.pack_end(spacer2, False, False, 3)
        self.compil = Gtk.CheckButton("Compilation")
        self.compil.set_active(False)
        #self.compil.connect("toggled", self.on_genre_toggle)
        col1.pack_end(self.compil, False, False, 1)

        self.musicbrainz = Gtk.CheckButton("Musicbrainz")
        self.musicbrainz.set_active(False)
        col1.pack_end(self.musicbrainz, False, False, 1)

        self.incomplete = Gtk.CheckButton("Incomplet")
        self.incomplete.set_active(False)
        col1.pack_end(self.incomplete, False, False, 1)

        self.corrupted = Gtk.CheckButton("Corrompu")
        self.corrupted.set_active(False)
        col1.pack_end(self.corrupted, False, False, 1)

        dateBox = Gtk.HBox()
        self.date = Gtk.Entry()
        self.date.set_width_chars(4)
        self.date.set_max_length(4)
        self.date.set_max_width_chars(4)
        add_css(self.date, "* { padding:0px 4px; }")
        #self.date.connect("toggled", self.on_genre_toggle)
        titreDate = Gtk.Label("Date :")
        dateBox.pack_start(titreDate, True, True, 0)
        dateBox.pack_end(self.date, False, False, 0)
        col2.pack_end(dateBox, False, False, 1)

        self.live = Gtk.CheckButton("Live")
        self.live.set_active(False)
        col2.pack_end(self.live, False, False, 1)

        self.mix = Gtk.CheckButton("DJ-Mix")
        self.mix.set_active(False)
        col2.pack_end(self.mix, False, False, 1)

        cols.pack_start(col1, True, True, 0)
        cols.pack_start(col2, True, True, 0)
        col.pack_start(cols, True, True, 3)

        self.scrolled_window.add(col)
        self.scrolled_window.show()

    def on_genre_toggle(self, button):
        tGenre = button.get_label()
        if button.get_active():
            add_css(button, self.buttonCssOn)
            if (tGenre not in self.selectedGenres):
                self.selectedGenres.append(tGenre)
        else:
            if (len(self.selectedGenres)>1):
                add_css(button, self.buttonCssOff)
                if (tGenre in self.selectedGenres):
                    self.selectedGenres.remove(tGenre)
            else:
                button.set_active(False)

    def on_mood_toggle(self, button):
        tMood = button.get_label()
        if button.get_active():
            add_css(button, self.buttonCssOn)
            if (tMood not in self.selectedMoods):
                self.selectedMoods.append(tMood)
        else:
            if (len(self.selectedMoods)>1):
                add_css(button, self.buttonCssOff)
                if (tMood in self.selectedMoods):
                    self.selectedMoods.remove(tMood)
            else:
                button.set_active(False)

    def on_language_toggle(self, button):
        tLanguage = button.get_label()
        if button.get_active():
            add_css(button, self.buttonCssOn)
            if (tLanguage not in self.selectedLanguages):
                self.selectedLanguages.append(tLanguage)
        else:
            add_css(button, self.buttonCssOff)
            if (tLanguage in self.selectedLanguages):
                self.selectedLanguages.remove(tLanguage)

    def maj_songs(self, button):
        if (len(self.songs)>0 and len(self.songs)<500 and len(self.selectedGenres)>0):
            newDate = 0
            if (self.date.get_text()):
                newDate = int(self.date.get_text())
            newCompil = self.compil.get_active()
            newLive = self.live.get_active()
            newMix = self.mix.get_active()
            newMusicbrainz = self.musicbrainz.get_active()
            newIncomplete = self.incomplete.get_active()
            newCorrupted = self.corrupted.get_active()
            #currentGenres = self.songs[0]["genre"];
            self.selectedGenres.sort();
            newGenres    = '\n'.join(self.selectedGenres)
            newMoods     = '\n'.join(self.selectedMoods)
            newLanguages = '\n'.join(self.selectedLanguages)
            #self._label.set_text("Mise-à-jour : " + str(len(self.songs)) + " morceaux " + str(newCompil)+ " " + str(len(self.selectedMoods)) + " moods " + str(len(self.selectedLanguages)) + " langues")
            for song in self.songs:
                newTypes = []
                newStates = []
                if "musicbrainz_albumtype" in song:
                    newTypes = song["musicbrainz_albumtype"].splitlines()
                if "state" in song:
                    newStates = song["state"].splitlines()
                song["genre"] = newGenres
                song["mood"] = newMoods
                song["language"] = newLanguages
                if (newDate>100):
                    song["date"] = str(newDate)
                if (newLive):
                    newTypes.append("live")
                if (newMix):
                    newTypes.append("dj-mix")
                if (newLive or newMix):
                    newTypes = list(set(newTypes))
                    newTypes = '\n'.join(newTypes)
                    song["musicbrainz_albumtype"] = newTypes
                if (newMusicbrainz and "musicbrainz_albumid" not in song):
                    song["musicbrainz_albumid"] = "00000000-0000-0000-0000-000000000000"
                if (newIncomplete):
                    newStates.append("incomplete")
                if (newCorrupted):
                    newStates.append("corrupted")
                if (newIncomplete or newCorrupted):
                    newStates = list(set(newStates))
                    newStates = '\n'.join(newStates)
                    song["state"] = newStates
                if (newCompil):
                    song["compilation"] = "1"
                else:
                    if ("compilation" in song):
                        song.remove("compilation")

                song._needs_write = True
                song.write()

    def sort_genres(self, button):
        if (len(self.songs)>0):
            for song in self.songs:
                selectedGenres = []
                inGenres = []
                selectedGroupings = []
                inGroupings = []
                selectedLanguages = []
                inLanguages = []
                if "genre" in song:
                    inGenres = song["genre"].splitlines()
                    for inGenre in inGenres:
                        if (inGenre not in selectedGenres):
                            selectedGenres.append(inGenre)
                selectedGenres.sort();
                if "Classique" in selectedGroupings:
                    selectedGroupings.remove("Classique")
                    selectedGroupings.insert(0, "Classique")
                if "Tarantelle" in selectedGroupings:
                    selectedGroupings.remove("Tarantelle")
                    selectedGroupings.insert(0, "Tarantelle")
                if "Folk" in selectedGenres:
                    selectedGenres.remove("Folk")
                    selectedGenres.append("Folk")
                if "Jazz" in selectedGenres:
                    selectedGenres.remove("Jazz")
                    selectedGenres.append("Jazz")
                if "Rock" in selectedGenres:
                    selectedGenres.remove("Rock")
                    selectedGenres.append("Rock")
                if "Electro" in selectedGenres:
                    selectedGenres.remove("Electro")
                    selectedGenres.append("Electro")
                if "Traditionnel" in selectedGenres:
                    selectedGenres.remove("Traditionnel")
                    selectedGenres.append("Traditionnel")
                if "Chanson" in selectedGenres:
                    selectedGenres.remove("Chanson")
                    selectedGenres.append("Chanson")
                if "Pop" in selectedGenres:
                    selectedGenres.remove("Pop")
                    selectedGenres.append("Pop")
                newGenres    = '\n'.join(selectedGenres)
                song["genre"] = newGenres

                if "grouping" in song:
                    inGroupings = song["grouping"].splitlines()
                    for inGrouping in inGroupings:
                        if (inGrouping not in selectedGroupings):
                            selectedGroupings.append(inGrouping)
                selectedGroupings.sort();
                if "Rockabilly" in selectedGroupings:
                    selectedGroupings.remove("Rockabilly")
                    selectedGroupings.insert(0, "Rockabilly")
                if "Baroque (1600-1750)" in selectedGroupings:
                    selectedGroupings.remove("Baroque (1600-1750)")
                    selectedGroupings.insert(0, "Baroque (1600-1750)")
                if "Classique (1750-1830)" in selectedGroupings:
                    selectedGroupings.remove("Classique (1750-1830)")
                    selectedGroupings.insert(0, "Classique (1750-1830)")
                if "Contemporain (1950-2000)" in selectedGroupings:
                    selectedGroupings.remove("Contemporain (1950-2000)")
                    selectedGroupings.insert(0, "Contemporain (1950-2000)")
                if "Moderne (1900-1950)" in selectedGroupings:
                    selectedGroupings.remove("Moderne (1900-1950)")
                    selectedGroupings.insert(0, "Moderne (1900-1950)")
                if "Renaissance (1400-1600)" in selectedGroupings:
                    selectedGroupings.remove("Renaissance (1400-1600)")
                    selectedGroupings.insert(0, "Renaissance (1400-1600)")
                if "Romantique (1800-1900)" in selectedGroupings:
                    selectedGroupings.remove("Romantique (1800-1900)")
                    selectedGroupings.insert(0, "Romantique (1800-1900)")
                newGroupings    = '\n'.join(selectedGroupings)
                song["grouping"] = newGroupings

                if "language" in song:
                    inLanguages = song["language"].splitlines()
                    for inLanguage in inLanguages:
                        if (inLanguage not in selectedLanguages):
                            selectedLanguages.append(inLanguage)
                selectedLanguages.sort();
                if "Français" in selectedLanguages:
                    selectedLanguages.remove("Français")
                    selectedLanguages.append("Français")
                if "Oriental" in selectedLanguages:
                    selectedLanguages.remove("Oriental")
                    selectedLanguages.append("Oriental")
                if "Anglais" in selectedLanguages:
                    selectedLanguages.remove("Anglais")
                    selectedLanguages.append("Anglais")
                newLanguages    = '\n'.join(selectedLanguages)
                song["language"] = newLanguages

                song._needs_write = True
                song.write()

    def create_sidebar(self):
        vbox = Gtk.VBox(margin=0)
        vbox.pack_start(self.scrolled_window, True, True, 0)
        vbox.show_all()
        return vbox

    def disabled(self):
        self.scrolled_window.destroy()

    def get_genres(self):
        self.selectedGenres = []
        inGenres = []
        if (len(self.songs)>0):
            for song in self.songs:
                if "genre" in song:
                    inGenres = song["genre"].splitlines()
                    for inGenre in inGenres:
                        if (inGenre not in self.selectedGenres):
                            self.selectedGenres.append(inGenre)
            for genreName in self.genres:
                if (genreName in self.selectedGenres):
                    self.genres[genreName].set_active(True)
                else:
                    self.genres[genreName].set_active(False)
                self.genres[genreName].set_sensitive(True)
                self.on_genre_toggle(self.genres[genreName])
        else:
            for genreName in self.genres:
                self.genres[genreName].set_sensitive(False)

        #self._label.set_text(str(len(self.songs)) + " morceaux " + str(len(inGenres)) + " genres")

    def get_moods(self):
        self.selectedMoods = []
        inMoods = []
        if (len(self.songs)>0):
            for song in self.songs:
                if "mood" in song:
                    inMoods = song["mood"].splitlines()
                    for inMood in inMoods:
                        if (inMood not in self.selectedMoods):
                            self.selectedMoods.append(inMood)
            for moodName in self.moods:
                if (moodName in self.selectedMoods):
                    self.moods[moodName].set_active(True)
                else:
                    self.moods[moodName].set_active(False)
                self.moods[moodName].set_sensitive(True)
                self.on_mood_toggle(self.moods[moodName])
        else:
            for moodName in self.moods:
                self.moods[moodName].set_sensitive(False)

        #self._label.set_text(str(len(self.songs)) + " morceaux " + str(len(inMoods)) + " moods")

    def get_languages(self):
        self.selectedLanguages = []
        inLanguages = []
        if (len(self.songs)>0):
            for song in self.songs:
                if "language" in song:
                    inLanguages = song["language"].splitlines()
                    for inLanguage in inLanguages:
                        if (inLanguage not in self.selectedLanguages):
                            self.selectedLanguages.append(inLanguage)
            for languageName in self.languages:
                if (languageName in self.selectedLanguages):
                    self.languages[languageName].set_active(True)
                else:
                    self.languages[languageName].set_active(False)
                self.languages[languageName].set_sensitive(True)
                self.on_language_toggle(self.languages[languageName])
        else:
            for languageName in self.languages:
                self.languages[languageName].set_sensitive(False)

        #self._label.set_text(str(len(self.songs)) + " morceaux " + str(len(inLanguages)) + " langues")

    def get_others(self):
        self.selectedCompilation = False
        self.selectedMusicbrainz = False
        self.selectedLive = False
        self.selectedMix = False
        self.selectedIncomplete = False
        self.selectedCorrupted = False
        #self.selectedDate = 0
        if (len(self.songs)>0):
            for song in self.songs:
                if "state" in song:
                    inStates = song["state"].splitlines()
                    for state in inStates:
                        if state == "incomplete":
                            self.selectedIncomplete = True
                        if state == "corrupted":
                            self.selectedCorrupted = True
                if "compilation" in song:
                    self.selectedCompilation = bool(int(song["compilation"][:1]))
                if "musicbrainz_albumtype" in song:
                    inTypes = song["musicbrainz_albumtype"].splitlines()
                    for typ in inTypes:
                        if typ == "live":
                            self.selectedLive = True
                        if typ == "dj-mix":
                            self.selectedMix = True
                if "musicbrainz_albumid" in song:
                    if song["musicbrainz_albumid"] == "00000000-0000-0000-0000-000000000000":
                        self.selectedMusicbrainz = True
        #        if "date" in song:
        #            if (int(song["date"][:4])>100):
        #                self.selectedDate = int(song["date"][:4])
        self.compil.set_active(self.selectedCompilation)
        self.live.set_active(self.selectedLive)
        self.mix.set_active(self.selectedMix)
        self.musicbrainz.set_active(self.selectedMusicbrainz)
        self.incomplete.set_active(self.selectedIncomplete)
        self.corrupted.set_active(self.selectedCorrupted)
        #if (self.selectedDate>100):
        #    self.date.set_text(str(self.selectedDate))
        #else:
        #    self.date.set_text("")

    def plugin_on_songs_selected(self, songs):
        for genreName in self.genres:
            self.genres[genreName].set_active(False)
            add_css(self.genres[genreName], self.buttonCssOff)

        for moodName in self.moods:
            self.moods[moodName].set_active(False)
            add_css(self.moods[moodName], self.buttonCssOff)

        for languageName in self.languages:
            self.languages[languageName].set_active(False)
            add_css(self.languages[languageName], self.buttonCssOff)

        self.songs = songs
        self.get_genres()
        self.get_moods()
        self.get_languages()
        #self.get_compildate()
        self.get_others()
        self.date.set_text("")
