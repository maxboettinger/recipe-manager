import pytest

from recipe_manager.registry import IMPORTER_REGISTRY, register


@pytest.fixture(autouse=True)
def _restore_registry():
    snapshot = dict(IMPORTER_REGISTRY)
    yield
    IMPORTER_REGISTRY.clear()
    IMPORTER_REGISTRY.update(snapshot)


def test_register_adds_class_by_name():
    @register
    class DummyImporter:
        name = "dummy"

    assert IMPORTER_REGISTRY["dummy"] is DummyImporter
