import sys
import os

_root = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(_root, "apps", "api"))
sys.path.insert(0, os.path.join(_root, "apps", "pipeline"))
