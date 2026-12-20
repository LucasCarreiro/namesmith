from __future__ import annotations


class NamesmithError(Exception):
    pass


class RuleError(NamesmithError):
    pass


class TemplateError(RuleError):
    def __init__(self, message: str, position: int | None = None) -> None:
        super().__init__(message)
        self.position = position


class PlanError(NamesmithError):
    pass


class JournalError(NamesmithError):
    pass


class CollectError(NamesmithError):
    pass
