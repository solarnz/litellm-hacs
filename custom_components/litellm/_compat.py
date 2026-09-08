"""Compatibility layer for schema serialization across HA versions.

Home Assistant 2026.9 replaced the `voluptuous_openapi` library with
Probatio (`probatio`). Both expose the same call signature and the same
`UNSUPPORTED` sentinel contract for custom serializers:

- HA >= 2026.9: `probatio.to_openapi`
- HA <= 2026.8: `voluptuous_openapi.convert`

The sentinel identity matters: serializers provided by Home Assistant
(`llm.selector_serializer`, `llm_api.custom_serializer`) return the
`UNSUPPORTED` constant of whichever library the running HA version ships,
so this shim imports both the converter and the sentinel from the same
module to keep the contract consistent.
"""

try:  # HA >= 2026.9
    from probatio import UNSUPPORTED, to_openapi
except ImportError:  # HA <= 2026.8
    from voluptuous_openapi import UNSUPPORTED, convert as to_openapi

__all__ = ["UNSUPPORTED", "to_openapi"]
