import logging
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "discovery"))
from discovery import sync_once  # noqa: E402
from local_backend import LocalProcessBackend  # noqa: E402

wd = sys.argv[1]
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s discovery: %(message)s")
be = LocalProcessBackend(os.path.join(wd, "iaas.json"), boot_delay=4)
while True:
    sync_once(be, os.path.join(wd, "targets.json"))
    time.sleep(3)
