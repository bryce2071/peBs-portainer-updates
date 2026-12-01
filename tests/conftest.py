"""Tests ohne Home Assistant: die reine Logik und die Abfragen (mit nachgebauter HTTP-Sitzung).

Das Paket ``portainer_updates`` wird ohne seine ``__init__.py`` geladen (die braucht Home Assistant); so lassen
sich ``logik`` und ``api`` samt ihrer relativen Importe direkt prüfen.
"""

from __future__ import annotations

import asyncio
import inspect
import sys
import types
from pathlib import Path

import pytest

HIER = Path(__file__).resolve().parent
PAKET = HIER.parent / "custom_components" / "portainer_updates"
sys.path.insert(0, str(HIER))

import aiohttp_attrappe  # noqa: E402
import ha_attrappe  # noqa: E402

aiohttp_attrappe.installieren()
ha_attrappe.installieren()
if "portainer_updates" not in sys.modules:
    paket = types.ModuleType("portainer_updates")
    paket.__path__ = [str(PAKET)]  # type: ignore[attr-defined]
    sys.modules["portainer_updates"] = paket


@pytest.hookimpl(tryfirst=True)
def pytest_pyfunc_call(pyfuncitem: pytest.Function) -> bool | None:
    """async-Tests ohne Zusatzpaket: jeweils in einer eigenen Ereignisschleife ausführen."""
    if inspect.iscoroutinefunction(pyfuncitem.obj):
        argumente = {name: pyfuncitem.funcargs[name] for name in pyfuncitem._fixtureinfo.argnames}
        asyncio.run(pyfuncitem.obj(**argumente))
        return True
    return None
