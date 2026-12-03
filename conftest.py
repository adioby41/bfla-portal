import pytest


@pytest.fixture(autouse=True)
def _plain_static_storage(settings):
    # В тестах collectstatic не запускается, манифест WhiteNoise не нужен.
    settings.STORAGES = {
        **settings.STORAGES,
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    }


@pytest.fixture(autouse=True)
def _temporary_media(settings, tmp_path):
    # Загружаемые в тестах файлы (положения, обложки, документы) — во временную папку, а не в настоящий media/
    settings.MEDIA_ROOT = tmp_path / "media"


@pytest.fixture(autouse=True)
def _clear_cache():
    # Кэш в памяти процесса живёт между тестами: готовый HTML вкладки «Результаты» не должен переходить в другой тест
    from django.core.cache import cache

    cache.clear()
    yield
