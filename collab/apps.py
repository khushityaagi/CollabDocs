from django.apps import AppConfig


class CollabConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "collab"

    def ready(self):
        from . import signals  # noqa: F401  (registers the receivers)
