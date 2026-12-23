"""A scraper that repairs its own selectors when a site is redesigned."""

from selfmend.errors import CannotMendError, SelfmendError
from selfmend.scraper import FieldSpec, Result, Scraper, Spec

__all__ = ["CannotMendError", "FieldSpec", "Result", "Scraper", "SelfmendError", "Spec"]

__version__ = "0.1.0"
