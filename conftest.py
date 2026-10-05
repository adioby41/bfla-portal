import pytest


@pytest.fixture(autouse=True)
def _plain_static_storage(settings):
    # В тестах collectstatic не запускается, манифест WhiteNoise не нужен.
    settings.STORAGES = {
        **settings.STORAGES,
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    }
