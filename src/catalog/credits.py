"""Credits taken from provider details and the typed detail rows."""

from catalog.models import Credit
from catalog.normalize import fold_text

# provider "details" key to the role shown on creator pages
ROLES = {
    "director": "director",
    "created_by": "creator",
    "studios": "studio",
    "companies": "company",
    "author": "author",
    "authors": "author",
    "people": "creator",
}
DETAIL_ROWS = (
    ("book", "authors", "author"),
    ("comic", "authors", "author"),
    ("boardgame", "designers", "designer"),
    ("visual_novel", "developers", "developer"),
)


def names(value):
    """Return the names in a string, a list of strings or a list of {name}."""
    if isinstance(value, str):
        value = value.split(",")
    if not isinstance(value, list | tuple):
        return []
    found = (v.get("name", "") if isinstance(v, dict) else v for v in value)
    return [n.strip()[:200] for n in found if isinstance(n, str) and n.strip()]


def record(work, details):
    """Add the credits a provider knows about this work."""
    found = [
        (role, name)
        for source, role in ROLES.items()
        for name in names((details or {}).get(source))
    ]
    for relation, field, role in DETAIL_ROWS:
        row = getattr(work, relation, None)
        found += [(role, name) for name in names(getattr(row, field, ""))]
    if found:
        Credit.objects.bulk_create(
            [
                Credit(work=work, name=name, key=fold_text(name)[:200], role=role)
                for role, name in found
            ],
            ignore_conflicts=True,
        )
