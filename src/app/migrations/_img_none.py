"""Placeholder image URL that items were saved with before migration 0067.

Yamtrack used to hotlink it from TMDB. The migrations up to 0067 run on items
that still hold this URL, so they must look for it and not for
``settings.IMG_NONE``, which has changed since then.
"""

OLD_IMG_NONE = (
    "https://www.themoviedb.org/assets/2/v4/glyphicons/basic/"
    "glyphicons-basic-38-picture-grey-"
    "c2ebdbb057f2a7614185931650f8cee23fa137b93812ccb132b9df511df1cfac.svg"
)
