"""Mutation-capable integration tests must use disposable demo installations."""

from storage import MODE, PROJECT


def pytest_sessionstart(session):
    if MODE != "demo" or not PROJECT.startswith("orvia-qa"):
        raise RuntimeError(
            "Use a separate orvia-qa* project and volume for integration tests."
        )
