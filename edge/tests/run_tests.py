"""Minimal test runner, so the tests need no extra packages (pytest also works).

Usage (from the edge/ folder):
    python tests/run_tests.py                     # run every tests/test_*.py
    python tests/test_scenario.py                 # run one file
"""
import importlib.util
import sys
import traceback
from pathlib import Path


def run_module(module) -> tuple[int, int]:
    passed = failed = 0
    for name in sorted(dir(module)):
        fn = getattr(module, name)
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                passed += 1
                print(f"  PASS  {module.__name__.split('.')[-1]}.{name}")
            except Exception:
                failed += 1
                print(f"  FAIL  {module.__name__.split('.')[-1]}.{name}")
                traceback.print_exc()
    if module.__name__ == "__main__":
        print(f"{passed} passed, {failed} failed")
        sys.exit(1 if failed else 0)
    return passed, failed


def main() -> None:
    here = Path(__file__).resolve().parent
    sys.path.insert(0, str(here))
    total_p = total_f = 0
    for path in sorted(here.glob("test_*.py")):
        spec = importlib.util.spec_from_file_location(path.stem, path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        p, f = run_module(mod)
        total_p += p
        total_f += f
    print(f"\n{total_p} passed, {total_f} failed")
    sys.exit(1 if total_f else 0)


if __name__ == "__main__":
    main()
