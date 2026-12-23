"""The last searches (docs/design.md, rule 4): which terms are kept, in
the account file on this device only. No GTK."""

KEPT = 5


def merged(*lists):
    """The terms of `lists`, newest first, each once (ignoring case, as
    first met), at most KEPT."""
    terms = {}
    for term in (term for terms_ in lists for term in terms_):
        terms.setdefault(term.casefold(), term)
    return list(terms.values())[:KEPT]


def keep(connection, term):
    """`term` led to something: it is the newest search now."""
    _store(connection, merged([term], connection.account.recent_searches))


def clear(connection):
    """Forget them all; returns them for restore()."""
    terms = connection.account.recent_searches
    _store(connection, [])
    return terms


def restore(connection, terms):
    """Take a clear() back; what was searched since stays the newest."""
    _store(connection, merged(connection.account.recent_searches, terms))


def _store(connection, terms):
    if terms != connection.account.recent_searches:
        connection.account.recent_searches = terms
        connection.save()
