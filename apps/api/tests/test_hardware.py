"""Hardware compatibility check: rules on made-up machines, the real machine's report, and who may see it."""
import copy

import pytest
from fastapi.testclient import TestClient

from app import admin as admin_cli
from app import hardware, mediatools
from app.config import settings
from app.main import app
from tests.signup import register

PW = "correct-horse-1"
GOOD = {"os": "Windows 11", "os_version": "x", "arch": "AMD64", "cpu": "Test CPU", "cores": 8, "ram_gb": 16.0,
        "disk_free_gb": 200.0, "gpus": ["Test GPU"], "live_studio": True,
        "ffmpeg": {"found": True, "version": "9.1", "encoders": [
            {"name": "h264_nvenc", "vendor": "NVIDIA", "codec": "H.264", "listed": True, "works": True},
            {"name": "hevc_nvenc", "vendor": "NVIDIA", "codec": "H.265", "listed": True, "works": False}]},
        "transcription": {"available": True, "model": "base.en", "device": "cpu"}}


def checks(**changes):
    f = copy.deepcopy(GOOD)
    for k, v in changes.items():
        f[k] = v
    return {c["key"]: c for c in hardware.assess(f)}


def test_a_capable_machine_passes_everything():
    c = checks()
    assert all(x["status"] == "pass" for x in c.values()), c
    assert "NVIDIA" in c["gpu_encode"]["detail"] and "h264_nvenc" in c["gpu_encode"]["detail"]


def test_missing_ffmpeg_fails_and_no_gpu_encoder_only_warns():
    assert checks(ffmpeg={"found": False, "version": None, "encoders": []})["ffmpeg"]["status"] == "fail"
    no_hw = {**GOOD["ffmpeg"], "encoders": [{**e, "works": False} for e in GOOD["ffmpeg"]["encoders"]]}
    c = checks(ffmpeg=no_hw)
    assert c["gpu_encode"]["status"] == "warn" and "libx264" in c["gpu_encode"]["detail"]


def test_memory_disk_and_cpu_thresholds():
    assert checks(ram_gb=3.5)["ram"]["status"] == "fail"
    assert checks(ram_gb=6.0)["ram"]["status"] == "warn"
    assert checks(ram_gb=None)["ram"]["status"] == "warn"
    assert checks(disk_free_gb=2.0)["disk"]["status"] == "fail"
    assert checks(disk_free_gb=12.0)["disk"]["status"] == "warn"
    assert checks(cores=2)["cpu"]["status"] == "warn"


def test_optional_parts_warn_with_the_reason():
    c = checks(transcription={"available": False, "reason": "speech-to-text packages not installed"}, live_studio=False)
    assert c["transcription"]["status"] == "warn" and "not installed" in c["transcription"]["detail"]
    assert c["live"]["status"] == "warn"


def test_the_real_machine_report_is_consistent():
    r = hardware.report(refresh=True)
    f = r["facts"]
    assert f["cores"] >= 1 and f["ram_gb"] and f["ram_gb"] > 0 and f["disk_free_gb"] is not None
    assert r["overall"] in ("pass", "warn", "fail")
    for e in f["ffmpeg"]["encoders"]:
        assert e["listed"] or not e["works"], "an encoder can't work without being in the build"
    working = [e["name"] for e in f["ffmpeg"]["encoders"] if e["works"] and e["codec"] == "H.264"]
    chosen = mediatools.pick_encoder(True)[0]
    assert chosen == (working[0] if working else "libx264"), "exports use the first working hardware encoder"
    assert mediatools.pick_encoder(False)[0] == "libx264"
    r2 = hardware.report(refresh=True)
    listed = sum(e["listed"] for e in r2["facts"]["ffmpeg"]["encoders"])
    info = mediatools.encoder_works.cache_info()
    assert info.hits == 0 and info.misses == listed, "Check again probes every encoder afresh instead of reusing old results"
    modes = {m["key"]: m for m in r["modes"]}
    assert modes["local"]["available"] is True and modes["cloud"]["available"] is False


@pytest.fixture(scope="module")
def c():
    with TestClient(app) as client:
        yield client


def test_who_may_see_it(c, monkeypatch):
    url = "/api/v1/system/capabilities"
    assert c.get(url).status_code == 401
    tok = register(c, json={"email": "hw@x.com", "password": PW}).json()["access_token"]
    h = {"Authorization": f"Bearer {tok}"}
    r = c.get(url, headers=h)
    assert r.status_code == 200 and {"facts", "checks", "modes", "overall"} <= set(r.json()), "local mode: the owner of the PC"
    monkeypatch.setattr(settings, "env", "prod")
    assert c.get(url, headers=h).status_code == 403, "hosted: not for ordinary users"
    assert admin_cli.main(["grant", "hw@x.com"]) == 0
    assert c.get(url, headers=h).status_code == 200
