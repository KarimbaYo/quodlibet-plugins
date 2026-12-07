# Copyright 2026 Yoann Guerin
#
# This program is free software; you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation; either version 2 of the License, or
# (at your option) any later version.

import re

from gi.repository import Gtk, GObject

from quodlibet import _, print_d
from quodlibet.plugins.editing import RenameFilesPlugin
from quodlibet.qltk import Icons


class RenamingRLanguages(Gtk.HBox, RenameFilesPlugin):
    PLUGIN_ID = "RenamingRLanguages"
    PLUGIN_NAME = _("Renaming Languages")
    PLUGIN_DESC_MARKUP = _(
        "Insère la langue avant '//' ou sous le genre, si le genre est présent."
    )
    PLUGIN_ICON = Icons.EDIT_FIND_REPLACE

    __gsignals__ = {"changed": (GObject.SignalFlags.RUN_LAST, None, ())}
    _order = 0.1
    active = True

    TARGET_GENRES = ("Traditionnel", "Chanson", "Hip-Hop", "Romantique", "Moderne")
    # Le motif capture le contenu entre les $$$, en ignorant un slash final éventuel à l'intérieur
    # Ex: $$$Afrique/$$$ -> groupe 1 = "Afrique/"
    LANG_PATTERN = re.compile(r"\$\$\$(.+?)\$\$\$")

    def __init__(self):
        super().__init__()
        label = Gtk.Label(label=_("La langue est placée avant '//' ou sous le dossier de genre (si présent)."))
        self.pack_start(label, True, True, 0)

    def filter(self, orig_or_tag, value):
        try:
            print_d(f"Traitement entrée L : {value}")

            # 1. Extraction de la langue
            lang_match = self.LANG_PATTERN.search(value)
            language = None

            if lang_match:
                raw_lang = lang_match.group(1)
                # On nettoie le slash trailing si l'utilisateur a mis $$$Afrique/$$$
                language = "_"+raw_lang.rstrip('/')

                # On retire le marqueur complet du chemin
                # Cela peut créer des doubles slashes (ex: MP3///Contemporain) qu'on nettoiera plus tard localement
                value = re.sub(r'\$\$\$.+?\$\$\$/?', '', value)

            # Si pas de langue détectée, on retourne la valeur telle quelle
            if not language:
                print_d(f"Traitement sortie L0 : {value}")
                return value

            # On cherche "__Compilations" comme un dossier entier (entouré de /)
            check_path = f"/{value}/"
            if "_Compilations/" in check_path:
                value = re.sub(r'/+', '/', value)
                print_d(f"Traitement sortie L4 : {value}")
                return value

            # 2. Vérification CRITIQUE : Le genre cible est-il présent ?
            # On cherche dans TOUTE la valeur (après suppression du marqueur)
            found_genre = None
            for genre in self.TARGET_GENRES:
                # Astuce pour matcher les bords de chaîne ou les slashes
                check_path = f"/{value}/"
                if f"/{genre}/" in check_path:
                    found_genre = genre
                    break

            # 3. Décision : On agit UNIQUEMENT si le genre a été trouvé
            if found_genre:
                # Cas A : Il y a un double slash "//"
                if "//" in value:
                    # On sépare avant et après le double slash
                    parts = value.split("//", 1)
                    before = parts[0]
                    after = parts[1]

                    # Nettoyage spécifique : retirer les slashes en trop à la fin de 'before'
                    # causés par la suppression du marqueur (ex: MP3/// -> MP3/)
                    before = re.sub(r'/+$', '', before)

                    # Reconstruction : avant + / + langue + // + après
                    print_d(f"Traitement sortie L1 : {before}/{language}//{after}")
                    return f"{before}/{language}//{after}"

                # Cas B : Pas de double slash, on met en sous-dossier du genre
                else:
                    target = f"/{found_genre}/"
                    replacement = f"/{found_genre}/{language}/"
                    # Remplacement unique de la première occurrence du genre
                    print_d(f"Traitement sortie L2 : {value.replace(target, replacement, 1)}...")
                    return value.replace(target, replacement, 1)

            else:
                # CAS EXCLU : Le genre cible n'est PAS présent.
                # On ne doit JAMAIS ajouter la langue.
                # On retourne le chemin nettoyé du marqueur, mais sans ajouter la langue.
                # On nettoie juste les triples slashes potentiels restants pour la propreté
                value = re.sub(r'/+', '/', value)
                print_d(f"Traitement sortie L3 : {value}")
                #print_d(f"Langue '{language}' ignorée : genre '{found_genre}' non trouvé.")
                return value

        except Exception as e:
            print_d(f"Erreur dans le plugin de langue : {e}")
            # En cas d'erreur, retour sécuritaire de la valeur originale
            return value
