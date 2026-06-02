"""
travel/apps.py
──────────────
Registers the Travel module as a Horilla app.
URL patterns are injected dynamically in ready() — same pattern as leave, payroll etc.
"""

from django.apps import AppConfig


class TravelConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "travel"
    verbose_name = "Travel & Expense"

    def ready(self):
        from django.urls import include, path

        from horilla.horilla_apps import SIDEBARS
        from horilla.horilla_settings import APPS
        from horilla.urls import urlpatterns
        from travel import signals  # noqa: F401 — connect signals

        # Register with Horilla's app registry
        if "travel" not in APPS:
            APPS.append("travel")

        # Register in sidebar navigation (drives the left-hand menu)
        if "travel" not in SIDEBARS:
            SIDEBARS.append("travel")

        # Mount URL patterns under /travel/
        urlpatterns.append(
            path("travel/", include("travel.urls.urlpatterns")),
        )
        super().ready()
