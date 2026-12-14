# -*- coding: utf-8 -*-
"""
Internationalization (i18n) core module for WeViewCam.
Provides lightweight JSON dictionary lookup, placeholder formatting,
persistent language preference (auto / zh_CN / en_US), and live
Qt signal notification for zero-restart UI retranslation.
"""

import json
import locale
import os
import sys
from typing import Any, Callable, Dict, List, Optional

from core.logger import get_logger

logger = get_logger("i18n")

SUPPORTED_LANGUAGES = ("zh_CN", "en_US")
LANGUAGE_MODES = ("auto", "zh_CN", "en_US")

try:
    from PyQt5.QtCore import QLocale, QObject, QTranslator, pyqtSignal, QLibraryInfo
    from PyQt5.QtWidgets import QApplication, QMessageBox
    from PyQt5 import sip as _sip
    _HAS_PYQT = True
except ImportError:
    _sip = None
    _HAS_PYQT = False


def _get_app_root() -> str:
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _get_locales_dir() -> str:
    candidates = []
    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", "")
        if meipass:
            candidates.append(os.path.join(meipass, "locales"))
        app_root = _get_app_root()
        candidates.append(os.path.join(app_root, "_internal", "locales"))
        candidates.append(os.path.join(app_root, "locales"))
    else:
        candidates.append(os.path.join(_get_app_root(), "locales"))

    for path in candidates:
        if os.path.isdir(path):
            return path
    return candidates[0]


def _get_settings_path() -> str:
    return os.path.join(_get_app_root(), "config", "settings.json")


def _flatten_dict(data: Dict[str, Any], prefix: str = "") -> Dict[str, str]:
    flat: Dict[str, str] = {}
    for k, v in data.items():
        full_key = f"{prefix}.{k}" if prefix else str(k)
        if isinstance(v, dict):
            flat.update(_flatten_dict(v, full_key))
        else:
            flat[full_key] = str(v)
    return flat


def _detect_system_language() -> str:
    """Resolve OS locale to 'zh_CN' or 'en_US'."""
    sys_lang = ""
    if _HAS_PYQT:
        try:
            sys_lang = QLocale.system().name() or ""
        except Exception:
            sys_lang = ""
    if not sys_lang:
        try:
            loc = locale.getlocale()
            sys_lang = (loc[0] or "") if loc else ""
        except Exception:
            sys_lang = ""
    if not sys_lang:
        sys_lang = os.environ.get("LC_ALL") or os.environ.get("LANG") or ""

    if sys_lang.lower().startswith("zh"):
        return "zh_CN"
    return "en_US"


if _HAS_PYQT:
    class _SignalBridge(QObject):
        language_changed = pyqtSignal(str)
else:
    class _SignalBridge:
        def __init__(self):
            self._callbacks: List[Callable[[str], None]] = []

        def connect(self, cb: Callable[[str], None]) -> None:
            if cb not in self._callbacks:
                self._callbacks.append(cb)

        def emit(self, lang: str) -> None:
            for cb in list(self._callbacks):
                try:
                    cb(lang)
                except Exception:
                    pass

        @property
        def language_changed(self):
            return self


class I18nManager:
    """Singleton manager for loading dictionaries and switching languages live."""

    def __init__(self):
        self._bridge = _SignalBridge()
        self._dicts: Dict[str, Dict[str, str]] = {}
        self._warned_keys: set = set()
        self._mode: str = "auto"
        self._current_lang: str = "zh_CN"
        self._qt_translator: Optional[Any] = None
        self._load_all_dictionaries()
        self._load_saved_mode()

    def _ensure_bridge(self):
        if _HAS_PYQT and _sip is not None:
            try:
                if _sip.isdeleted(self._bridge):
                    self._bridge = _SignalBridge()
            except Exception:
                self._bridge = _SignalBridge()
        return self._bridge

    @property
    def language_changed(self):
        return self._ensure_bridge().language_changed

    def _load_all_dictionaries(self) -> None:
        locales_dir = _get_locales_dir()
        for lang in SUPPORTED_LANGUAGES:
            fpath = os.path.join(locales_dir, f"{lang}.json")
            if os.path.isfile(fpath):
                try:
                    with open(fpath, "r", encoding="utf-8") as fh:
                        raw = json.load(fh)
                    if isinstance(raw, dict):
                        self._dicts[lang] = _flatten_dict(raw)
                    else:
                        self._dicts[lang] = {}
                except Exception as e:
                    logger.warning(f"Failed to load locale file {fpath}: {e}")
                    self._dicts[lang] = {}
            else:
                self._dicts[lang] = {}

    def reload_dictionaries(self) -> None:
        self._warned_keys.clear()
        self._load_all_dictionaries()

    def _load_saved_mode(self) -> None:
        settings_path = _get_settings_path()
        mode = "auto"
        if os.path.isfile(settings_path):
            try:
                with open(settings_path, "r", encoding="utf-8") as fh:
                    data = json.load(fh)
                if isinstance(data, dict):
                    saved = data.get("language", "auto")
                    if saved in LANGUAGE_MODES:
                        mode = saved
            except Exception as e:
                logger.warning(f"Failed to read settings.json: {e}")
        self._mode = mode
        self._current_lang = _detect_system_language() if mode == "auto" else mode
        self._apply_qt_translator(self._current_lang)

    def _save_mode(self, mode: str) -> None:
        settings_path = _get_settings_path()
        try:
            os.makedirs(os.path.dirname(settings_path), exist_ok=True)
            data: Dict[str, Any] = {}
            if os.path.isfile(settings_path):
                try:
                    with open(settings_path, "r", encoding="utf-8") as fh:
                        existing = json.load(fh)
                    if isinstance(existing, dict):
                        data = existing
                except Exception:
                    data = {}
            data["language"] = mode
            with open(settings_path, "w", encoding="utf-8") as fh:
                json.dump(data, fh, ensure_ascii=False, indent=2)
        except Exception as e:
            logger.warning(f"Failed to persist language setting: {e}")

    def _apply_qt_translator(self, lang: str) -> None:
        if not _HAS_PYQT:
            return
        app = QApplication.instance()
        if app is None:
            return
        try:
            if self._qt_translator is not None:
                app.removeTranslator(self._qt_translator)
                self._qt_translator = None

            qt_lang = "zh_CN" if lang == "zh_CN" else "en"
            QLocale.setDefault(QLocale(QLocale.Chinese, QLocale.China) if lang == "zh_CN" else QLocale(QLocale.English, QLocale.UnitedStates))
            trans_dir = QLibraryInfo.location(QLibraryInfo.TranslationsPath)
            if trans_dir and os.path.isdir(trans_dir):
                translator = QTranslator(app)
                if translator.load(f"qtbase_{qt_lang}", trans_dir):
                    app.installTranslator(translator)
                    self._qt_translator = translator
        except Exception:
            pass

    def get_mode(self) -> str:
        """Return configured mode: 'auto', 'zh_CN', or 'en_US'."""
        return self._mode

    def get_language(self) -> str:
        """Return active effective language: 'zh_CN' or 'en_US'."""
        return self._current_lang

    def set_language(self, mode: str, persist: bool = True) -> str:
        """Switch language mode ('auto', 'zh_CN', 'en_US') and emit language_changed."""
        if mode not in LANGUAGE_MODES:
            logger.warning(f"Unsupported language mode '{mode}', falling back to 'auto'")
            mode = "auto"

        effective = _detect_system_language() if mode == "auto" else mode
        self._mode = mode
        changed = (effective != self._current_lang)
        self._current_lang = effective

        if persist:
            self._save_mode(mode)

        self._apply_qt_translator(effective)
        self._ensure_bridge().language_changed.emit(effective)
        return effective

    def get_dictionary(self, lang: Optional[str] = None) -> Dict[str, str]:
        target = lang or self._current_lang
        return dict(self._dicts.get(target, {}))

    def tr(self, key: str, **kwargs) -> str:
        """Translate key using active language, falling back to zh_CN."""
        lang_dict = self._dicts.get(self._current_lang, {})
        text = lang_dict.get(key)
        if text is None:
            fallback_dict = self._dicts.get("zh_CN", {})
            text = fallback_dict.get(key)
            if key not in self._warned_keys:
                self._warned_keys.add(key)
                logger.warning(f"Missing i18n key '{key}' for '{self._current_lang}'")
            if text is None:
                return key

        if kwargs:
            try:
                return text.format(**kwargs)
            except Exception as e:
                logger.warning(f"i18n format error for key '{key}': {e}")
        return text


_manager: Optional[I18nManager] = None


def get_i18n() -> I18nManager:
    global _manager
    if _manager is None:
        _manager = I18nManager()
    return _manager


def tr(key: str, **kwargs) -> str:
    return get_i18n().tr(key, **kwargs)


def set_language(mode: str, persist: bool = True) -> str:
    return get_i18n().set_language(mode, persist=persist)


def get_language() -> str:
    return get_i18n().get_language()


def get_language_mode() -> str:
    return get_i18n().get_mode()


def get_language_signal():
    return get_i18n().language_changed


def msg_box_exec(
    parent,
    icon,
    title: str,
    text: str,
    buttons=None,
    default_button=None,
):
    """Show a QMessageBox with standard button labels explicitly localized."""
    if not _HAS_PYQT:
        return None
    if buttons is None:
        buttons = QMessageBox.Ok
    box = QMessageBox(icon, title, text, buttons, parent)
    btn_map = {
        QMessageBox.Ok: "common.ok",
        QMessageBox.Cancel: "common.cancel",
        QMessageBox.Yes: "common.yes",
        QMessageBox.No: "common.no",
        QMessageBox.Close: "common.close",
        QMessageBox.Save: "common.save",
    }
    for std_btn, key in btn_map.items():
        b = box.button(std_btn)
        if b is not None:
            b.setText(tr(key))
    if default_button is not None:
        box.setDefaultButton(default_button)
    return box.exec_()
