"""Testy logiky Netgear Mobile Monitor.

Spuštění z kořene repozitáře:  python -m unittest discover -s tests -t .

Při importu tohoto balíčku se APPDATA (a XDG_CONFIG_HOME) přesměruje do
dočasné složky – DŘÍV, než kterýkoli test importuje `config`. Uživatelova
data (%APPDATA%\\NetgearMonitor: nastavení s heslem, kniha spotřeby, BTS DB)
se tak nikdy nečtou ani nepřepisují. Dočasná složka se po skončení smaže.
"""

import atexit
import copy
import json
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMP_APPDATA = tempfile.mkdtemp(prefix="nm-tests-")
os.environ["APPDATA"] = TEMP_APPDATA
os.environ["XDG_CONFIG_HOME"] = TEMP_APPDATA
atexit.register(shutil.rmtree, TEMP_APPDATA, True)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import config  # noqa: E402  (až po přesměrování APPDATA)
import i18n  # noqa: E402


def _inside_temp(path):
    """True, když `path` leží v dočasné APPDATA testů."""
    root = os.path.normcase(os.path.abspath(TEMP_APPDATA))
    path = os.path.normcase(os.path.abspath(path))
    return os.path.commonpath([root, path]) == root


# Ne `assert` – ten by `python -O` vypustil. Kdyby `config` naimportoval někdo
# dřív než tento balíček, cesta by mířila na skutečná data: testy pak nesmí běžet.
if not _inside_temp(config.CONFIG_PATH):
    raise RuntimeError(f"config míří mimo dočasnou složku testů: {config.CONFIG_PATH}")

GB = 1000 ** 3
_FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")
_fixture_cache = {}


def reset_config(**values):
    """Čisté nastavení v dočasné složce (smaže i knihu spotřeby).

    S `values` je rovnou uloží (`config.save`). Složku mimo dočasnou APPDATA
    odmítne smazat (RuntimeError)."""
    folder = os.path.dirname(config.CONFIG_PATH)
    if not _inside_temp(folder):
        raise RuntimeError(f"reset_config: {folder} není v dočasné složce testů")
    shutil.rmtree(folder, ignore_errors=True)
    config._cache = None
    i18n._lang = None
    if values:
        config.save(values)


def fixture(name):
    """JSON z tests/fixtures/<name> – při každém volání nová kopie."""
    if name not in _fixture_cache:
        with open(os.path.join(_FIXTURES, name), encoding="utf-8") as f:
            _fixture_cache[name] = json.load(f)
    return copy.deepcopy(_fixture_cache[name])


def counters(home, roam, day=1):
    """Minimální model.json s počítadly spotřeby routeru."""
    return {"wwan": {"dataUsage": {"generic": {
        "dataTransferred": home, "dataTransferredRoaming": roam, "billingDay": day}}}}
