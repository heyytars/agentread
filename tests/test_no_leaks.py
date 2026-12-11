import importlib.util
import os

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def test_repo_is_clean():
    spec = importlib.util.spec_from_file_location("leak_scan", os.path.join(ROOT, "scripts", "leak_scan.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.ROOT = ROOT
    assert mod.scan() == []
