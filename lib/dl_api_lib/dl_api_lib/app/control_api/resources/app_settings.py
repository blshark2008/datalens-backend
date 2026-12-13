from __future__ import annotations

import datetime
import typing

from marshmallow import Schema
from marshmallow import fields as ma_fields

from dl_api_lib.api_decorators import schematic_request
from dl_api_lib.app.control_api.resources import API
from dl_api_lib.app.control_api.resources.base import BIResource
from dl_constants import USEntryMode

# Logo config entry path in US
LOGO_ENTRY_PATH = "/app_settings/logo"


class LogoConfigSchema(Schema):
    logoText = ma_fields.String(default="", allow_none=True)
    logoIcon = ma_fields.String(default="", allow_none=True)
    installationInfo = ma_fields.String(default="", allow_none=True)


class GetLogoConfigResponseSchema(Schema):
    result = ma_fields.Nested(LogoConfigSchema())


class UpdateLogoConfigRequestSchema(Schema):
    logoText = ma_fields.String(default="", allow_none=True)
    logoIcon = ma_fields.String(default="", allow_none=True)
    installationInfo = ma_fields.String(default="", allow_none=True)


class UpdateLogoConfigResponseSchema(Schema):
    result = ma_fields.Nested(LogoConfigSchema())


ns = API.namespace("app-settings", path="/app-settings")


def _get_or_create_logo_entry(us_manager):
    """Get existing logo entry or create a new one."""
    from dl_core.base_models import PathEntryLocation
    from dl_core.us_app_settings import AppSettingsEntry

    try:
        # Try to get existing entry
        entries = list(us_manager.get_collection(
            entry_cls=AppSettingsEntry,
            entry_scope="app_settings",
            entry_type="app_settings",
        ))
        if entries:
            return entries[0]
    except Exception:
        pass

    # Create new entry
    entry = AppSettingsEntry(
        data=AppSettingsEntry.DataModel(settings={"logo": {}}, updated_at=None),
        entry_key=PathEntryLocation(path=LOGO_ENTRY_PATH),
    )
    entry.scope = "app_settings"
    entry.type_ = "app_settings"
    us_manager.create(entry, mode=USEntryMode.publish)
    return entry


@ns.route("/logo-config")
class LogoConfigResource(BIResource):
    @schematic_request(ns=ns, responses={200: ("Success", GetLogoConfigResponseSchema())})
    def get(self) -> typing.Mapping[str, typing.Any]:
        """Get current logo configuration from US database."""
        us_manager = self.get_regular_us_manager()
        entry = _get_or_create_logo_entry(us_manager)
        
        logo_config = entry.get_logo_config()
        return {
            "result": {
                "logoText": logo_config.get("logoText", ""),
                "logoIcon": logo_config.get("logoIcon", ""),
                "installationInfo": logo_config.get("installationInfo", ""),
            }
        }

    @schematic_request(
        ns=ns,
        body=UpdateLogoConfigRequestSchema(),
        responses={200: ("Success", UpdateLogoConfigResponseSchema())},
    )
    def post(self, body: typing.Mapping[str, typing.Any]) -> typing.Mapping[str, typing.Any]:
        """Update logo configuration in US database."""
        us_manager = self.get_regular_us_manager()
        entry = _get_or_create_logo_entry(us_manager)
        
        logo_config = entry.get_logo_config()
        if "logoText" in body:
            logo_config["logoText"] = body["logoText"] or ""
        if "logoIcon" in body:
            logo_config["logoIcon"] = body["logoIcon"] or ""
        if "installationInfo" in body:
            logo_config["installationInfo"] = body["installationInfo"] or ""
        
        entry.set_logo_config(logo_config)
        entry.data.updated_at = datetime.datetime.utcnow().isoformat()
        
        us_manager.update(entry, mode=USEntryMode.publish)
        
        return {
            "result": {
                "logoText": logo_config.get("logoText", ""),
                "logoIcon": logo_config.get("logoIcon", ""),
                "installationInfo": logo_config.get("installationInfo", ""),
            }
        }
