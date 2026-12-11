"""Das gebaute zugang-Paket in vendor/ ist genau das, was installiert und geprueft wird."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

import gefuehl
import melden
import zugang

VENDOR = Path(__file__).resolve().parent.parent / "vendor"


def test_die_pruefsumme_stimmt_mit_dem_paket_ueberein():
    for zeile in (VENDOR / "SHA256SUMS").read_text(encoding="utf-8").splitlines():
        summe, name = zeile.split()
        assert hashlib.sha256((VENDOR / name).read_bytes()).hexdigest() == summe, name


def test_genau_eine_version_liegt_dort_und_es_ist_die_installierte():
    pakete = sorted(VENDOR.glob("zugang-*.whl"))
    assert len(pakete) == 1
    assert re.match(r"zugang-(.+?)-py3", pakete[0].name).group(1) == zugang.__version__
    pyproject = (VENDOR.parent / "pyproject.toml").read_text(encoding="utf-8")
    assert f'"zugang=={zugang.__version__}"' in pyproject


def test_gefuehl_liegt_genau_einmal_dort_und_ist_die_installierte():
    pakete = sorted(VENDOR.glob("gefuehl-*.whl"))
    assert len(pakete) == 1
    assert re.match(r"gefuehl-(.+?)-py3", pakete[0].name).group(1) == gefuehl.__version__
    pyproject = (VENDOR.parent / "pyproject.toml").read_text(encoding="utf-8")
    assert f'"gefuehl=={gefuehl.__version__}"' in pyproject


def test_melden_liegt_genau_einmal_dort_und_ist_die_installierte():
    pakete = sorted(VENDOR.glob("melden-*.whl"))
    assert len(pakete) == 1
    assert re.match(r"melden-(.+?)-py3", pakete[0].name).group(1) == melden.__version__
    pyproject = (VENDOR.parent / "pyproject.toml").read_text(encoding="utf-8")
    assert f'"melden=={melden.__version__}"' in pyproject
