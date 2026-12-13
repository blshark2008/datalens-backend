from __future__ import annotations

import logging
from typing import Any

import attr

from dl_core.base_models import BaseAttrsDataModel
from dl_core.us_entry import USEntry

LOGGER = logging.getLogger(__name__)


@attr.s
class AppSettingsDataModel(BaseAttrsDataModel):
    """Data model for global application settings (e.g., logo config)."""

    settings: dict = attr.ib(factory=dict)
    updated_at: str | None = attr.ib(default=None)


class AppSettingsEntry(USEntry):
    """US Entry for global application settings stored in the database."""

    scope = "app_settings"
    type_ = "app_settings"
    dir_name = ""

    @attr.s
    class DataModel(BaseAttrsDataModel):
        settings: dict = attr.ib(factory=dict)
        updated_at: str | None = attr.ib(default=None)

    def get_logo_config(self) -> dict:
        """Get logo configuration from settings."""
        return self.data.settings.get("logo", {})

    def set_logo_config(self, config: dict) -> None:
        """Set logo configuration in settings."""
        if not self.data.settings:
            self.data.settings = {}
        self.data.settings["logo"] = config

    def get_setting(self, key: str, default: Any = None) -> Any:
        """Get a specific setting by key."""
        return self.data.settings.get(key, default)

    def set_setting(self, key: str, value: Any) -> None:
        """Set a specific setting by key."""
        if not self.data.settings:
            self.data.settings = {}
        self.data.settings[key] = value
