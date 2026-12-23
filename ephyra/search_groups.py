"""What a search found, by kind: films before episodes, however many
episodes match (docs/design.md, rule 4). Pure, no GTK."""
from dataclasses import dataclass, field

# One request finds everything in most searches. When there is more, each
# kind is asked for by itself, so that episodes cannot crowd out a film.
TOGETHER = 60
# For the two lines on the search page: more than two lines of eight
# posters, the most in its 1400 px clamp.
FIRST = 24
# (heading, item type, card shape), in the order on the page.
KINDS = (("Movies", "Movie", "poster"),
         ("Shows", "Series", "poster"),
         ("Episodes", "Episode", "landscape"),
         ("Albums", "MusicAlbum", "poster"),
         ("Songs", "Audio", "poster"),
         ("Collections", "BoxSet", "poster"))


@dataclass
class Group:
    title: str
    kind: str
    shape: str
    # The first of the server's `total` hits, by name. `total` is too
    # high when the kind could not be asked for by itself (fetch).
    found: list = field(default_factory=list)
    total: int = 0
    # Hits only on the phone; they follow the server's.
    phone: list = field(default_factory=list)

    @property
    def items(self):
        return self.found + self.phone

    @property
    def complete(self):
        return len(self.found) >= self.total


def ask(jellyfin, term, types, start=0, limit=TOGETHER):
    return jellyfin.items(search=term, recursive=True, start=start,
                          limit=limit, types=types)


def fetch(call, jellyfin, term, done, wanted=lambda: True):
    """Asks the server through `call` (connection.call), then done(answers,
    error) on the main loop with {item type: (first hits, how many there
    are)}. The kinds are asked for at the same time, not at all once
    wanted() is false: the term has changed. Of a kind whose request
    failed, `answers` keeps what the first one found; `error` is the
    first failure."""
    answers, errors, waiting = {}, [], {kind for _t, kind, _s in KINDS}

    def together(result, error):
        if error is not None:
            done(answers, error)
            return
        items = (result or {}).get("Items") or []
        # Hits not among `items`; each kind may have all of them.
        unseen = max((result or {}).get("TotalRecordCount", 0) - len(items), 0)
        for _title, kind, _shape in KINDS:
            found = [i for i in items if i.get("Type") == kind]
            answers[kind] = (found, len(found) + unseen)
        if not unseen or not wanted():
            done(answers, None)
            return
        for _title, kind, _shape in KINDS:
            alone(kind)

    def alone(kind):
        def answered(result, error):
            if error is not None:
                errors.append(error)
            elif result is not None:
                found = result.get("Items") or []
                answers[kind] = (found, result.get("TotalRecordCount", len(found)))
            waiting.discard(kind)
            if not waiting:
                done(answers, errors[0] if errors else None)
        # Asked again in the worker: it may have waited for a free one.
        call(lambda: ask(jellyfin, term, kind, limit=FIRST) if wanted() else None,
             answered)

    call(lambda: ask(jellyfin, term, ",".join(kind for _t, kind, _s in KINDS)),
         together)


def grouped(answers, phone):
    """The Groups with hits: the server's `answers` (fetch) and the items
    on the `phone`; a video of another type there counts as a film."""
    groups = {kind: Group(title, kind, shape, *answers.get(kind, ([], 0)))
              for title, kind, shape in KINDS}
    for item in phone:
        groups.get(item.get("Type"), groups["Movie"]).phone.append(item)
    return [group for group in groups.values() if group.items]
