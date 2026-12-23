"""Book taxonomy: from research papers and academic works to story books."""

ORDER = (
    ("Fanfic", ("fan fiction", "fanfiction", "fanfic", "archive of our own")),
    ("Research paper", ("research paper", "journal article", "preprint", "arxiv")),
    ("Textbook", ("textbook", "course book", "study guide")),
    ("Academic", ("academic", "monograph", "scholarly", "university press")),
    ("Reference", ("reference", "encyclopedia", "dictionary", "handbook", "manual")),
    ("Graphic novel", ("graphic novel", "comics")),
    ("Children's story book", ("juvenile", "children", "picture book", "storybook")),
    ("Poetry", ("poetry", "poems")),
    ("Biography", ("biography", "memoir", "autobiography")),
    ("Non-fiction", ("nonfiction", "non-fiction", "history", "science", "essays")),
    ("Fiction", ("fiction", "novel", "fantasy", "mystery", "romance", "thriller")),
)
OTHER = "Other"
# Categories the sidebar shows together as academic reading.
ACADEMIC = ("Research paper", "Academic", "Textbook")


def classify(subjects):
    """Return the first taxonomy name whose words appear in the subjects, else Other."""
    text = " ".join(str(s).lower() for s in subjects or [])
    for name, words in ORDER:
        if any(word in text for word in words):
            return name
    return OTHER


def names():
    """Return every taxonomy name, in order, for filter chips."""
    return [name for name, _ in ORDER] + [OTHER]
