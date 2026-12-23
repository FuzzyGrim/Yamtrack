from django.urls import path
from django.views.generic import RedirectView

from listens import (
    games_live,
    lastfm_connect,
    views,
)
from listens import (
    pages_commentary as c,
)
from listens import (
    pages_detail as d,
)
from listens import (
    pages_history as h,
)
from listens import (
    pages_journal as j,
)
from listens import (
    pages_lyrics as ly,
)
from listens import (
    pages_tools as t,
)

urlpatterns = [
    path("<str:username>/music", views.music, name="ml_music"),
    path("<str:username>/music/artist", views.artist, name="ml_artist"),
    path("<str:username>/music/rewind/<int:year>", views.rewind, name="ml_rewind"),
    path("<str:username>/music/missing-art", views.missing_art, name="ml_missing_art"),
    path("<str:username>/music/import", views.import_music, name="ml_import_music"),
    path("<str:username>/music/add", views.add_listen, name="ml_add_listen"),
    path("<str:username>/music/artists", h.artists, name="ml_artists"),
    path("<str:username>/music/albums", h.albums, name="ml_albums"),
    path("<str:username>/music/songs", h.songs, name="ml_songs"),
    path("<str:username>/music/artist/<int:pk>", d.artist_page, name="ml_artist_page"),
    path("<str:username>/music/album/<int:pk>", d.album_page, name="ml_album_page"),
    path("<str:username>/music/song/<int:pk>", d.track_page, name="ml_track_page"),
    path(
        "<str:username>/music/album/<int:pk>/work", d.album_work, name="ml_album_work"
    ),
    path(
        "<str:username>/music/album/<int:pk>/soundtrack-of",
        d.album_soundtrack_of,
        name="ml_album_soundtrack_of",
    ),
    path("<str:username>/music/song/<int:pk>/lyrics", ly.lyrics_page, name="ml_lyrics"),
    path(
        "<str:username>/music/song/<int:pk>/lyrics/card.png",
        ly.lyrics_card,
        name="ml_lyrics_card",
    ),
    path("<str:username>/music/commentary", c.commentary, name="ml_commentary"),
    path("<str:username>/music/take/<str:kind>/<int:pk>", c.take_save, name="ml_take"),
    path("<str:username>/music/note/<int:pk>", c.note_add, name="ml_note_add"),
    path("<str:username>/music/note/<int:pk>/edit", c.note_edit, name="ml_note_edit"),
    path(
        "<str:username>/music/take/<int:pk>/card.png",
        c.take_share,
        name="ml_take_share",
    ),
    path(
        "<str:username>/music/note/<int:pk>/card.png",
        c.note_share,
        name="ml_note_share",
    ),
    path(
        "<str:username>/music/note/<int:pk>/delete",
        c.note_delete,
        name="ml_note_delete",
    ),
    path(
        "<str:username>/music/artist/<int:pk>/merge",
        c.artist_merge,
        name="ml_artist_merge",
    ),
    path("<str:username>/music/now", t.now_page, name="ml_now"),
    path("<str:username>/music/now/card", t.now_card, name="ml_now_card"),
    path("<str:username>/connections", t.connections, name="ml_connections"),
    path("ml/lastfm/connect", lastfm_connect.connect, name="ml_lastfm_connect"),
    path("ml/lastfm/callback", lastfm_connect.callback, name="ml_lastfm_callback"),
    path(
        "<str:username>/music/connections",
        RedirectView.as_view(pattern_name="ml_connections"),
    ),
    path("<str:username>/music/cover/<int:pk>", t.cover, name="ml_cover"),
    path("ml/music/", views.legacy_music),
    path("ml/now/strip", t.now_strip, name="ml_now_strip"),
    path("ml/games/playing", games_live.playing, name="ml_games_playing"),
    path("ml/games/titles", games_live.titles, name="ml_games_titles"),
    path(
        "<str:username>/music/journal/<str:day>",
        j.day_delete,
        name="ml_journal_day_delete",
    ),
    path(
        "<str:username>/music/note/<int:pk>/remove",
        j.note_remove,
        name="ml_note_remove",
    ),
    path(
        "<str:username>/music/take/<int:pk>/remove",
        j.take_remove,
        name="ml_take_remove",
    ),
    path("ml/now/art/<str:kind>/<str:ident>", t.now_art, name="ml_now_art"),
]
