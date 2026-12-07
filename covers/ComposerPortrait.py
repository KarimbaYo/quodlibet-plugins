# Copyright 2026 Yoann Guerin
#
# This program is free software; you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation; either version 2 of the License, or
# (at your option) any later version.

from hashlib import sha1

from quodlibet import _
from quodlibet.plugins.cover import cover_dir
from quodlibet.util.cover.http import ApiCoverSourcePlugin, escape_query_value
from quodlibet.util.path import escape_filename
from quodlibet.util import print_d, print_w


class ComposerPortrait(ApiCoverSourcePlugin):
    """
    A cover source plugin that fetches an image of the Artist (Composer)
    instead of the Album cover.

    It acts as a fallback (very low priority) and uses the French Wikipedia API
    to find an image for the artist/composer, facilitating matches for French tags
    (e.g. "Tchaïkovsky").
    """

    PLUGIN_ID = "composer-portrait"
    PLUGIN_NAME = _("Composer Portrait")
    PLUGIN_DESC = _("Downloads artist images from Wikipedia when no album cover is found.")
    PLUGIN_VERSION = "1.4"

    def __init__(self, song, cancellable=None):
        super().__init__(song, cancellable)
        print_d(f"ComposerPortrait: Instance created for {song.get('~filename')}")

    @property
    def _artist_name(self):
        """
        Determines the best tag to use for the search.
        Try 'composer' first, then 'albumartist', then 'artist'.
        Takes the first name if multiple are present (comma-separated).
        """
        for tag in ["composer", "albumartist", "artist"]:
            val = self.song.get(tag)
            if val:
                # Clean up to keep only the first individual if multiple are listed
                first_name = val.split(',')[0].strip()
                return first_name
        return None

    @classmethod
    def priority(cls):
        # Very low priority (0.05).
        # This ensures the plugin only runs if no local cover, embedded image,
        # or higher priority internet source is found.
        return 0.05

    @classmethod
    def group_by(cls, song):
        """
        Group by ARTIST name instead of Album Key.
        This prevents searching/downloading the same image multiple times
        for different tracks or albums by the same composer.
        """
        # We duplicate the logic of _artist_name here because group_by
        # is a classmethod and does not have access to 'self'.
        artist = song.get("composer") or song.get("albumartist") or song.get("artist")
        if artist:
            return artist.split(',')[0].strip()
        # Fallback to standard grouping if no artist found
        return song.album_key

    @property
    def cover_filename(self):
        """
        Save the image based on the ARTIST hash instead of the Album hash.
        This creates a centralized cache for all tracks by the same artist.
        """
        key = sha1()
        data = self._artist_name
        if not data:
            return super().cover_filename

        if not isinstance(data, bytes):
            data = data.encode("utf-8")

        # Prefix to avoid collisions if an album happens to be named exactly like the artist
        key.update(b"artist_face_" + data)
        return escape_filename(key.hexdigest())

    @property
    def url(self):
        """
        Constructs the Wikipedia API URL (French).
        """
        artist = self._artist_name
        if not artist:
            print_d("ComposerPortrait: Skipping - No artist/composer tag found")
            return None

        print_d(f"ComposerPortrait: Searching French Wikipedia for '{artist}'")

        # Using fr.wikipedia.org to better handle French names and accents
        base = "https://fr.wikipedia.org/w/api.php"
        # pithumbsize=500 requests a 500px thumbnail.
        params = "?action=query&titles={0}&prop=pageimages&format=json&pithumbsize=500&redirects=1"

        return base + params.format(escape_query_value(artist))

    def _handle_search_response(self, message, json_dict, data=None):
        """
        Parses the JSON response from Wikipedia.
        """
        if not json_dict:
            print_d("ComposerPortrait: Server did not return valid JSON")
            return self.emit("search-complete", [])

        try:
            pages = json_dict.get("query", {}).get("pages", {})
            for page_id, page_data in pages.items():
                if "thumbnail" in page_data:
                    image_url = page_data["thumbnail"]["source"]
                    print_d(f"ComposerPortrait: Found image URL for '{self._artist_name}': {image_url}")

                    result = [{"cover": image_url}]
                    return self.emit("search-complete", result)

                if "missing" in page_data:
                    print_d(f"ComposerPortrait: Wikipedia page not found for '{self._artist_name}'")

        except Exception as e:
            print_w(f"ComposerPortrait: Error parsing Wikipedia response: {e}")

        return self.emit("search-complete", [])
