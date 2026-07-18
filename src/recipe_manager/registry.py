from typing import Protocol


class _NamedImporter(Protocol):
    name: str


IMPORTER_REGISTRY: dict[str, type[_NamedImporter]] = {}


def register[T: _NamedImporter](cls: type[T]) -> type[T]:
    IMPORTER_REGISTRY[cls.name] = cls
    return cls
