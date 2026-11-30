"""ViewModel backing the QML SmartNumpadDialog.

Bridges the plain-data :class:`NumpadSettings` to QML: given a ``settingName``
it reports whether predefined values exist, the title, the options and limits,
and (only for the manual tab) persists the chosen value as ``last_value``.
It also holds how the keypad shows the sign: ``separateSignKeys``, a setting.

The manual tab uses an instance with ``persist=True`` so picking a value is
remembered; the conversational tab uses ``persist=False`` so it only reads the
predefined values and never writes ``last_value``.

A spindle speed - an entry flagged LIMITED_BY_WORKHOLDING, a MergedSetting
so made - is held to ``rpm_cap``: the current workholding's Max RPM.
"""

from dataclasses import dataclass
from typing import Callable, Optional, Tuple

from PyQt6.QtCore import QObject, pyqtProperty, pyqtSignal, pyqtSlot

from teachinlathe.core.settings_repository import NUMPAD_SEPARATE_SIGN_KEYS, settings_repository
from teachinlathe.ui.common.touchable_input.numpad_settings import NumpadSettings


#: A JSON entry's flag: a spindle speed, held to the current workholding's
#: Max RPM (rpm_cap) - the predefined values above it disabled, a value typed
#: above it brought down to it.
LIMITED_BY_WORKHOLDING = "limited_by_workholding"


@dataclass(frozen=True)
class MergedSetting:
    """A virtual setting whose options are the de-duplicated union of several
    JSON entries'."""

    sources: Tuple[str, ...]
    description: str
    #: As the entries' LIMITED_BY_WORKHOLDING: a spindle speed.
    limited_by_workholding: bool = False


class NumpadDialogViewModel(QObject):
    separateSignKeysChanged = pyqtSignal()

    # The conversational spindle fields are not tied to a gear, so they
    # combine both gears' value lists; a workholding's Max RPM offers the
    # spindle's speeds without being held to the current one's.
    MERGED_SETTINGS = {
        "spindle.rpm": MergedSetting(("spindle.rpm_1", "spindle.rpm_2"),
                                     "Enter spindle target RPM", limited_by_workholding=True),
        "spindle.max_rpm": MergedSetting(("spindle.css_max_rpm_1", "spindle.css_max_rpm_2"),
                                         "Enter spindle Max RPM", limited_by_workholding=True),
        "workholding.max_rpm": MergedSetting(("spindle.rpm_1", "spindle.rpm_2"),
                                             "Enter the workholding's Max RPM"),
    }

    def __init__(self, parent=None, persist=True, app_settings=None,
                 rpm_cap: Optional[Callable[[], int]] = None):
        """*rpm_cap*: what gives the most the spindle may turn at now (the
        current workholding's Max RPM); None, no cap."""
        super().__init__(parent)
        self._rpm_cap = rpm_cap
        self._settings = NumpadSettings.instance()
        self._persist = persist
        self._app_settings = settings_repository() if app_settings is None else app_settings
        self._app_settings.notify(NUMPAD_SEPARATE_SIGN_KEYS,
                                  lambda _value: self.separateSignKeysChanged.emit())

    # The sign as two keys, "-" and "+" (Input beside "+"), or as one "±"
    # (Input under the digits, the keypad's width).
    @pyqtProperty(bool, notify=separateSignKeysChanged)
    def separateSignKeys(self):
        return bool(self._app_settings.get(NUMPAD_SEPARATE_SIGN_KEYS))

    @separateSignKeys.setter
    def separateSignKeys(self, separate):
        self._app_settings.set(NUMPAD_SEPARATE_SIGN_KEYS, separate)

    @pyqtSlot(str, result='QVariantMap')
    def configFor(self, setting_name):
        """Return everything QML needs to render the dialog for *setting_name*."""
        config = self._config(setting_name)
        config["capValue"] = self._cap_for(setting_name)
        return config

    def _cap_for(self, setting_name):
        """The most *setting_name* may be, or None."""
        if self._rpm_cap is None or not self._limited_by_workholding(setting_name):
            return None
        return int(self._rpm_cap())

    def _limited_by_workholding(self, setting_name) -> bool:
        merged = self.MERGED_SETTINGS.get(setting_name)
        if merged is not None:
            return merged.limited_by_workholding
        entry = self._settings.get(setting_name)
        return bool(entry and entry.get(LIMITED_BY_WORKHOLDING, False))

    def _config(self, setting_name):
        merged = self.MERGED_SETTINGS.get(setting_name)
        if merged is not None:
            return self._merged_config(merged)

        entry = self._settings.get(setting_name)
        if entry is None:
            return {
                "hasConfig": False,
                "hasOptions": False,
                "options": [],
                "description": "",
                "valueType": "",
                "currentValue": None,
            }

        options = entry.get("options") or []
        return {
            "hasConfig": True,
            "hasOptions": isinstance(options, list) and len(options) > 0,
            "options": list(options),
            "description": entry.get("description", "") or "",
            "minValue": entry.get("min_value"),
            "maxValue": entry.get("max_value"),
            "defaultValue": entry.get("default_value"),
            "currentValue": self._settings.current_value(setting_name),
            "valueType": entry.get("value_type", "") or "",
        }

    def _merged_config(self, merged: MergedSetting):
        union = set()
        for key in merged.sources:
            entry = self._settings.get(key)
            if entry:
                union.update(entry.get("options") or [])
        options = sorted(union)
        return {
            "hasConfig": True,
            "hasOptions": len(options) > 0,
            "options": options,
            "description": merged.description,
            "minValue": options[0] if options else None,
            "maxValue": options[-1] if options else None,
            "defaultValue": None,
            "currentValue": None,
            "valueType": "",
        }

    @pyqtSlot(str, "QVariant")
    def commitValue(self, setting_name, value):
        """Persist *value* as the key's ``last_value`` (manual tab only)."""
        if not self._persist:
            return
        self._settings.set_last_value(setting_name, value)
