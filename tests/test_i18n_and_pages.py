import re
from pathlib import Path

from medifact.services.i18n import STRINGS, missing_keys, rtl, t

ROOT = Path(__file__).resolve().parent.parent


def test_every_string_has_both_languages():
    assert missing_keys() == {"missing_in_ur": [], "missing_in_en": []}
    assert all(v.strip() for lang in STRINGS.values() for v in lang.values())


def test_t_and_rtl():
    assert t("login", "en") == "Log in"
    assert t("login", "ur") != "Log in"
    assert 'dir="rtl"' in rtl("x")


def test_every_page_requires_login_first():
    for page in sorted((ROOT / "pages").glob("*.py")):
        code = page.read_text(encoding="utf-8")
        body = [ln for ln in code.splitlines() if ln and not ln.startswith(("import", "from", '"""', "#"))]
        first_statement = next(ln for ln in body if not ln.startswith(" "))
        assert first_statement.startswith("uid = require_login()"), page.name


def test_no_hardcoded_windows_paths():
    for f in list((ROOT / "medifact").rglob("*.py")) + list((ROOT / "pages").glob("*.py")) + [ROOT / "app.py"]:
        code = f.read_text(encoding="utf-8")
        if f.name == "config.py":
            continue  # holds the documented Windows Tesseract default only
        assert not re.search(r"[A-Z]:\\\\", code), f
