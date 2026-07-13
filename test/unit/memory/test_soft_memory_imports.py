from importlib import import_module


def test_soft_memory_api_and_adapter_package_import_without_cycle() -> None:
    api = import_module("src.infrastructure.api.soft_memory")
    package = import_module("src.infrastructure.memory")

    assert api.PostgresSoftMemoryService is not None
    assert package.RunSoftMemoryProposalHook is not None
