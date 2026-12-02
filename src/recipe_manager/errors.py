from collections.abc import Sequence


class RecipeManagerError(Exception):
    """Base for all expected recipe-manager failures."""


class ConfigError(RecipeManagerError):
    pass


class ExtractionError(RecipeManagerError):
    pass


class SourceNotFound(RecipeManagerError):
    pass


class AmbiguousMatch(RecipeManagerError):
    def __init__(self, message: str, candidates: Sequence[object]) -> None:
        super().__init__(message)
        self.candidates = candidates


class ExportError(RecipeManagerError):
    pass
