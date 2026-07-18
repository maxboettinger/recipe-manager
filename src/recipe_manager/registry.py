IMPORTER_REGISTRY: dict[str, type] = {}


def register(cls: type) -> type:
    IMPORTER_REGISTRY[cls.name] = cls
    return cls
