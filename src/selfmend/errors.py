"""Errors a user can act on. The CLI prints the message and exits with 2."""


class SelfmendError(Exception):
    pass


class CannotMendError(SelfmendError):
    """The page changed and no repair is convincing. Better no data than wrong data."""
