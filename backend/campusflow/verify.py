"""Windows/local test entry point with narrowly scoped dependency warning filters."""
import sys
import unittest
from .compat import configure_rdflib_warnings
from .campus import ROOT

def main():
    configure_rdflib_warnings()
    tests=unittest.defaultTestLoader.discover(str(ROOT / "backend" / "tests"))
    result=unittest.TextTestRunner(verbosity=2,warnings=None).run(tests)
    return 0 if result.wasSuccessful() else 1

if __name__ == "__main__":
    sys.exit(main())
