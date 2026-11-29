"""The options form is in groups; the options are stored flat. These go from one to the other, as a client does."""

from __future__ import annotations

from custom_components.comelit_vip.config_flow import SECTIONS


def grouped(flat: dict) -> dict:
    """Return ``flat`` as the form sends it: every group, each with the fields of its own that were filled in."""
    known = {key for _name, _collapsed, keys in SECTIONS for key in keys}
    assert set(flat) <= known, set(flat) - known
    return {name: {key: flat[key] for key in keys if key in flat} for name, _collapsed, keys in SECTIONS}


def shown(form: dict) -> dict:
    """Return every field at the value the form shows, flat: what a client holds that only has the defaults."""
    values = {}
    for group in form["data_schema"].schema.values():
        for key in group.schema.schema:
            if callable(getattr(key, "default", None)) and key.default() is not None:
                values[str(key)] = key.default()
    return values
