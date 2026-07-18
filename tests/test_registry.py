from recipe_manager.registry import IMPORTER_REGISTRY, register


def test_register_adds_class_by_name():
    @register
    class DummyImporter:
        name = "dummy"

    assert IMPORTER_REGISTRY["dummy"] is DummyImporter
