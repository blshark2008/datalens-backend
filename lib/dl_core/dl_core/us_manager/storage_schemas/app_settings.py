from __future__ import annotations

from typing import Any

from marshmallow import fields as ma_fields

from dl_core.base_models import BaseAttrsDataModel
from dl_core.us_manager.storage_schemas.base import DefaultStorageSchema


class AppSettingsStorageSchema(DefaultStorageSchema):
    """Storage schema for AppSettingsEntry."""

    TARGET_CLS = BaseAttrsDataModel

    settings = ma_fields.Dict(keys=ma_fields.String(), values=ma_fields.Raw(), allow_none=True)
    updated_at = ma_fields.String(allow_none=True)

    def to_object(self, data: dict) -> BaseAttrsDataModel:
        return BaseAttrsDataModel(**{k: v for k, v in data.items() if v is not None or k in ("settings",)})
