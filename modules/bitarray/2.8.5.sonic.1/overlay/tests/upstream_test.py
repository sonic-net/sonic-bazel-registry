"""Run the unchanged upstream suite against source or installed packages."""
import importlib
from pathlib import Path
import platform
import sys
import sysconfig


def run_upstream(expected_root=None):
    assert sys.implementation.name == "cpython" and sys.version_info[:2] == (3, 13)
    assert platform.machine() == "x86_64" and sys.platform == "linux"
    assert not sysconfig.get_config_var("Py_GIL_DISABLED")
    import bitarray
    from bitarray import test_bitarray, test_util
    assert bitarray.__version__ == "2.8.5"
    for name in ("_bitarray", "_util"):
        module = importlib.import_module("bitarray." + name)
        assert Path(module.__file__).name == name + ".cpython-313-x86_64-linux-gnu.so"
        if expected_root is not None:
            assert Path(module.__file__).resolve().is_relative_to(expected_root.resolve())
    if expected_root is not None:
        for module in (bitarray, test_bitarray, test_util):
            assert Path(module.__file__).resolve().is_relative_to(expected_root.resolve())
    endian = bitarray.get_default_endian()
    try:
        result = test_bitarray.run(verbosity=2)
        assert result.testsRun > 0
        return result.wasSuccessful()
    finally:
        bitarray._set_default_endian(endian)


if __name__ == "__main__":
    raise SystemExit(0 if run_upstream() else 1)
