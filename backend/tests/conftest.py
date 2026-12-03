import pytest


def pytest_addoption(parser):
    parser.addoption("--integration", action="store_true", help="run the isolated, real-service tests")


def pytest_configure(config):
    config.addinivalue_line("markers", "integration: requires dedicated PostgreSQL and Redis instances")


def pytest_collection_modifyitems(config, items):
    integration = config.getoption("--integration")
    selected, deselected = [], []
    for item in items:
        target = selected if bool(item.get_closest_marker("integration")) == integration else deselected
        target.append(item)
    items[:] = selected
    config.hook.pytest_deselected(items=deselected)
