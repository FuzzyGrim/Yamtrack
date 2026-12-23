"""Ratings of a title's parts, with equal neighbours joined: "S1-S5 9.0"."""

from app.models import TV, Anime, AnimeEpisode, AnimeLink, Season


def ranges(scores, prefix):
    """Turn {number: score} into [(label, score)], joining equal neighbours."""
    out = []
    for number, score in sorted(scores.items()):
        if out and out[-1][2] == score and number == out[-1][1] + 1:
            out[-1][1] = number
        else:
            out.append([number, number, score])
    return [
        (f"{prefix}{a}" if a == b else f"{prefix}{a}-{prefix}{b}", score)
        for a, b, score in out
    ]


def season_scores(user, item, own_score):
    """Return {season number: score} of an anime and the seasons linked under it."""
    links = list(
        AnimeLink.objects.filter(
            user=user, parent=item, kind=AnimeLink.Kind.SEASON
        ).order_by("number", "child__title")
    )
    if not links:
        return None
    rated = dict(
        Anime.objects.filter(
            user=user, item_id__in=[x.child_id for x in links], score__isnull=False
        ).values_list("item_id", "score")
    )
    scores = {} if own_score is None else {1: own_score}
    for index, link in enumerate(links, start=2):
        if link.child_id in rated:
            scores[link.number or index] = rated[link.child_id]
    return scores


def parts(media):
    """Return [(label, score)] for a title whose per-part ratings are switched on."""
    if not getattr(media, "show_parts", False):
        return []
    if isinstance(media, TV):
        rows = media.seasons.filter(
            score__isnull=False, item__season_number__gt=0
        ).values_list("item__season_number", "score")
        return ranges(dict(rows), "S")
    if isinstance(media, Season):
        # ordered oldest first, so the latest watch of an episode wins
        rows = media.episodes.filter(score__isnull=False).order_by("created_at")
        return ranges(dict(rows.values_list("item__episode_number", "score")), "E")
    if isinstance(media, Anime):
        seasons = season_scores(media.user, media.item, media.score)
        if seasons is not None:
            return ranges(seasons, "S")
        rows = AnimeEpisode.objects.filter(
            user=media.user, item=media.item, score__isnull=False
        )
        return ranges(dict(rows.values_list("number", "score")), "E")
    return []
