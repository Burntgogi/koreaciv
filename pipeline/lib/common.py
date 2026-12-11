"""경로·입출력 공통 함수."""
import json
import os
from pathlib import Path

from . import profile

ROOT = str(Path(__file__).resolve().parents[2])
RAW = os.path.join(ROOT, "data", "raw")
BUILD = os.path.join(ROOT, "data", "build")
SITE_ROOT = profile.site_directory(ROOT, profile.PROFILE)
SITE_DATA = str(profile.check_output(SITE_ROOT / "data"))

for _d in (BUILD, SITE_DATA):
    os.makedirs(_d, exist_ok=True)


def raw(*p):
    return os.path.join(RAW, *p)


def build(*p):
    return os.path.join(BUILD, *p)


def profile_cache(*p):
    folder = profile.check_output(Path(BUILD, "profiles", profile.PROFILE))
    folder.mkdir(parents=True, exist_ok=True)
    return str(profile.check_output(folder.joinpath(*p)))


def site(*p):
    return str(profile.check_output(Path(SITE_DATA).joinpath(*p)))


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save_json(path, obj, compact=True):
    with open(path, "w", encoding="utf-8") as f:
        if compact:
            json.dump(obj, f, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        else:
            json.dump(obj, f, ensure_ascii=False, indent=1, allow_nan=False)
    return os.path.getsize(path)


def rnd(v, nd):
    """반올림. None·NaN 은 None (JSON null = 자료 없음)."""
    if v is None or v != v:
        return None
    r = round(float(v), nd)
    return int(r) if nd == 0 else r
