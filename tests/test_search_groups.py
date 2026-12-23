"""What a search asks of the server and how the hits are grouped
(issue #116), without widgets."""
from ephyra import search_groups


class Library:
    """Jellyfin.items() over a list, with the requests it got."""

    def __init__(self, items):
        self.library, self.requests = items, []

    def items(self, search, recursive, start, limit, types):
        self.requests.append(types)
        found = [i for i in self.library if i["Type"] in types.split(",")
                 and search in i["Name"].lower()]
        return {"Items": found[start:start + limit], "TotalRecordCount": len(found)}


def hits(kind, count, name="Night"):
    return [{"Id": f"{kind}{n}", "Type": kind, "Name": f"{name} {n:03}"}
            for n in range(count)]


def call(fn, done):
    """connection.call, answered at once."""
    try:
        result, error = fn(), None
    except OSError as e:
        result, error = None, e
    done(result, error)


def fetched(library, wanted=lambda: True):
    """(answers, error) of a search for "night"."""
    told = []
    search_groups.fetch(call, library, "night", lambda *result: told.append(result),
                        wanted)
    assert len(told) == 1
    return told[0]


def test_a_search_with_few_hits_is_one_request():
    library = Library(hits("Episode", 3) + hits("Movie", 1) + hits("Audio", 2))
    groups = search_groups.grouped(fetched(library)[0], [])
    assert [(g.title, len(g.items), g.complete) for g in groups] == [
        ("Movies", 1, True), ("Episodes", 3, True), ("Songs", 2, True)]
    assert len(library.requests) == 1


def test_many_episodes_do_not_crowd_out_a_film():
    library = Library(hits("Episode", 90) + hits("Movie", 1, "The Night")
                      + hits("Series", 2) + hits("BoxSet", 1))
    groups = search_groups.grouped(fetched(library)[0], [])
    assert [(g.title, len(g.items), g.total) for g in groups] == [
        ("Movies", 1, 1), ("Shows", 2, 2), ("Episodes", search_groups.FIRST, 90),
        ("Collections", 1, 1)]
    assert [g.complete for g in groups] == [True, True, False, True]


def test_an_outdated_search_asks_no_more():
    library = Library(hits("Episode", 90))
    fetched(library, lambda: False)
    assert len(library.requests) == 1


def test_the_kinds_are_asked_for_at_the_same_time():
    library, calls, told = Library(hits("Episode", 90)), [], []
    current = True
    search_groups.fetch(lambda *asked: calls.append(asked), library, "night",
                        lambda *result: told.append(result), lambda: current)
    call(*calls.pop())
    # All are on their way before one of them is answered.
    assert len(calls) == len(search_groups.KINDS) and not told
    for asked in calls[:-1]:
        call(*asked)
    assert len(library.requests) == 6 and not told
    # One still waiting for a free worker is not sent for an old term.
    current = False
    call(*calls[-1])
    assert len(library.requests) == 6 and len(told) == 1


def test_a_failed_request_keeps_what_the_first_one_found():
    library = Library(hits("Movie", 30) + hits("Series", 2) + hits("Episode", 90))
    ask_library = library.items

    def items(**query):
        if query["types"] == "Series":
            raise OSError("gone")
        return ask_library(**query)
    library.items = items
    answers, error = fetched(library)
    assert isinstance(error, OSError)
    groups = search_groups.grouped(answers, [])
    # The shows are from the first answer (60 of 122 hits), with Show All
    # because more may exist; the others were asked for by themselves.
    assert [(g.title, len(g.found), g.complete) for g in groups] == [
        ("Movies", search_groups.FIRST, False), ("Shows", 2, False),
        ("Episodes", search_groups.FIRST, False)]


def test_the_hits_on_the_phone_follow_the_servers_of_their_kind():
    phone = [{"Id": "p1", "Type": "Movie", "Name": "Night Bus"},
             {"Id": "p2", "Type": "Video", "Name": "Night Clip"},
             {"Id": "p3", "Type": "Series", "Name": "Night Shift"}]
    answers = {"Movie": (hits("Movie", 1), 1), "Episode": (hits("Episode", 1), 1)}
    groups = search_groups.grouped(answers, phone)
    assert [(g.title, [i["Id"] for i in g.items]) for g in groups] == [
        ("Movies", ["Movie0", "p1", "p2"]), ("Shows", ["p3"]), ("Episodes", ["Episode0"])]
