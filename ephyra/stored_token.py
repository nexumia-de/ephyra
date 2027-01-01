"""The access token in the keyring and the account it belongs to
(docs/connection.md#the-token-and-its-account). A keyring whose unlock
prompt was dismissed keeps the token it had: it neither takes a new one nor
lets the old one go. So the account file says which token is its own, and
whether one is still to be removed. No GTK."""
import hashlib
import logging

from phosh_toolkit import tasks

from ephyra import keyring

log = logging.getLogger("ephyra.stored_token")


def digest(account, token):
    """What the account file keeps of a token: nothing that gives away the
    token, which is long and random."""
    text = "\n".join((account.server_id, account.user_id, token))
    return hashlib.sha256(text.encode()).hexdigest()


def belongs(account, token):
    """Whether `token` was stored for the server and user of `account`.
    Files of versions up to 0.8.0 don't say; theirs is taken as it is."""
    return account.token_digest in ("", digest(account, token))


class StoredToken:
    """Stores and removes the token of `account`, in workers since the
    unlock prompt blocks, one after the other: a Sign Out that still waits
    for the keyring must not remove the token of the sign-in after it."""

    def __init__(self, store, account):
        self._store, self._account = store, account
        self._work = None       # the last change

    def _change(self, work, done):
        self._work = tasks.Answer(work, done, after=self._work)

    def store(self, token, done, first):
        """first() and then store the token; done(result, error). bind()
        is up to the caller, once the account has its server and user."""
        def work():
            first()
            keyring.store(keyring.TOKEN, token)
        # It replaces one that was left; forget_left() must not take it.
        self._account.token_left = False
        self._change(work, done)

    def bind(self, token):
        """`token` is the account's from now on, once that is saved."""
        self._account.token_digest = digest(self._account, token)

    def bind_old(self, token):
        """bind() and save a token an earlier version stored."""
        if not self._account.token_digest:
            self.bind(token)
            self._save()

    def forget(self):
        """Remove the token. The account notes that it is still there until
        the keyring says it is gone; saving that note is up to the caller.
        The digest stays: without one any token would belong()."""
        self._account.token_left = True
        self._change(lambda: keyring.clear(keyring.TOKEN), self._on_cleared)

    def forget_left(self):
        """forget() a token the keyring refused to remove, if it answers
        now: not worth an unlock prompt of its own."""
        if self._account.token_left and keyring.KEYRING.answers:
            self.forget()

    def _on_cleared(self, gone, _error):
        if gone and self._account.token_left:
            self._account.token_left = False
            self._save()

    def _save(self):
        try:
            self._store.save(self._account)
        except OSError as e:
            log.warning("account not saved: %s", e)
