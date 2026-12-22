"""
Which backend answers search (docs/plans/11-search.md, Step 10; SCH.D4.OP.J1.A1).

Base's SearchProvider makes it from SEARCH_BACKEND. It lives here, in base's outbound, and not as
the settings class itself, because a module may not import base's settings (the unit-order import
rule), yet the organizations module chooses its own search adapter by the same one setting.
"""

from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True, slots=True, kw_only=True)
class SearchBackend:
    name: Literal["postgres", "elasticsearch"]

    @property
    def is_elasticsearch(self) -> bool:
        return self.name == "elasticsearch"
