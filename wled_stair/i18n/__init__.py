from __future__ import annotations

from importlib import import_module
from pkgutil import iter_modules
from typing import Dict, Tuple

DEFAULT_LANGUAGE = "en"
PREFERRED_ORDER = ("ru", "en")


def _load_translations() -> Dict[str, dict]:
    loaded: Dict[str, dict] = {}
    for module_info in iter_modules(__path__):  # type: ignore[name-defined]
        if module_info.name.startswith("_"):
            continue
        module = import_module(f"{__name__}.{module_info.name}")
        lang_id = getattr(module, "LANGUAGE_ID", None)
        translations = getattr(module, "TRANSLATIONS", None)
        if isinstance(lang_id, str) and isinstance(translations, dict):
            loaded[lang_id] = translations
    if DEFAULT_LANGUAGE not in loaded:
        raise RuntimeError(f"Missing default i18n language: {DEFAULT_LANGUAGE}")
    return loaded


TRANSLATIONS_BY_LANGUAGE = _load_translations()


def _build_supported_languages() -> Tuple[str, ...]:
    ordered = [lang for lang in PREFERRED_ORDER if lang in TRANSLATIONS_BY_LANGUAGE]
    extras = sorted(lang for lang in TRANSLATIONS_BY_LANGUAGE if lang not in ordered)
    return tuple(ordered + extras)


SUPPORTED_LANGUAGE_IDS = _build_supported_languages()

