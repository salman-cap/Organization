"""Domain constants shared by models, schemas and services."""

from __future__ import annotations

from typing import Final

# Content workflow (plan §3.5): draft → in_review → published → archived.
PUBLICATION_STATES: Final = ("draft", "in_review", "published", "archived")
# Independent of publication: a published item can be withdrawn by making it private (D10).
VISIBILITIES: Final = ("public", "private")

DEFAULT_PUBLICATION_STATE: Final = "draft"
DEFAULT_VISIBILITY: Final = "private"
