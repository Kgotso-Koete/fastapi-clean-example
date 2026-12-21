from abc import abstractmethod
from typing import Protocol

from app.base.core.common.value_objects.utc_datetime import UtcDatetime


class UtcClock(Protocol):
    """
    Port for reading the current time, for code in core/common (docs/plans/17-security.md,
    Decision 25).

    It has the same shape as core/commands/ports/utc_timer.py's UtcTimer, on purpose: the import
    rule "cqrs: common must not import commands" keeps core/common from using that one, and moving
    it would change the original author's code and every file that imports it. Ports are
    Protocols, so the existing SystemUtcTimer adapter already fits this one too, and the DI
    container hands out the same object under both names.
    """

    @property
    @abstractmethod
    def now(self) -> UtcDatetime: ...
