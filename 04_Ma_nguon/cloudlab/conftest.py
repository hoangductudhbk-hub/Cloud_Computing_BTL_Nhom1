import os
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
for d in ("autoscaler", "discovery", "opennebula", "app"):
    sys.path.insert(0, os.path.join(ROOT, d))
