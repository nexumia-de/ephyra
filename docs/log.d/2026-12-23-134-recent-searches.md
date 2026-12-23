* **Update**: #134, [visual design](../design.md) rule 4 and [connection](../connection.md): the empty search page lists the last five searches; a tap searches again, Clear has Undo. New `recent_searches.py` (which terms are kept, pure) and `recent_searches_view.py` (the rows); `Account.recent_searches` in the account file, empty when the file has no such field.
* **Decision**: a `401` (the server ended the session) forgets the terms like Sign Out: whoever signs in next may be someone else. An Undo still on screen after that does nothing.
* **Decision**: a tap on a recent search does not move it to the top; opening something from its results does, as for a typed one.
* Tests: `tests/test_recent_searches.py`; screenshots at 360×720 (light, dark) and 1000×700. Not tested on a phone.
