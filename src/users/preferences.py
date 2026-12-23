"""The simple preferences: what the settings form may save, and what is valid.

Add a checkbox or a select here, not in the view.
"""

from app.models import MediaTypes
from users.models import (
    CardFontChoices,
    DateFormatChoices,
    QuickWatchDateChoices,
    TimeFormatChoices,
    TimeUnitChoices,
    WeekStartDayChoices,
)

FLAGS = (
    "clickable_media_cards",
    "obfuscate_unseen_episodes",
    "progress_bar",
    "hide_completed_recommendations",
    "hide_zero_rating",
    "show_adult_titles",
    "low_data",
)

MAX_GOAL = 10_000
# Starting points: which media libraries are on
PRESETS = {
    "screen": ("tv", "season", "movie", "anime"),
    "play": ("game", "boardgame"),
    "all": tuple(MediaTypes.values),
}


def apply_preset(user, preset):
    """Turn on the libraries of a preset and the rest off."""
    wanted = PRESETS[preset]
    fields = []
    for media_type in MediaTypes.values:
        name = f"{media_type}_enabled"
        if hasattr(user, name):
            setattr(user, name, media_type in wanted)
            fields.append(name)
    user.save(update_fields=fields)


CHOICES = {
    "quick_watch_date": QuickWatchDateChoices,
    "date_format": DateFormatChoices,
    "time_format": TimeFormatChoices,
    "week_start_day": WeekStartDayChoices,
    "time_unit": TimeUnitChoices,
    "card_font": CardFontChoices,
}


def apply(user, post):
    """Copy a submitted settings form onto a user, ignoring unknown values."""
    for name in FLAGS:
        setattr(user, name, name in post)
    for name, choices in CHOICES.items():
        value = post.get(name)
        if value in choices.values:
            setattr(user, name, value)
    goals = dict(user.goals)
    for key, value in post.items():
        if key.startswith("goal_") and key[5:] in MediaTypes.values:
            goals.pop(key[5:], None)
            if value.isdecimal() and 0 < int(value) <= MAX_GOAL:
                goals[key[5:]] = int(value)
    user.goals = goals
