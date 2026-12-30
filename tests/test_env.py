"""All tests must use an isolated temporary workspace."""
import os
import tempfile
import sys
if "jeehub.store" in sys.modules:
    raise RuntimeError("Refusing to run tests after the live store was imported")
from pathlib import Path
TEMP=tempfile.TemporaryDirectory(prefix="jeehub-tests-")
os.environ["JEEHUB_HOME"]=str(Path(TEMP.name)/"Hub")

os.environ["JEEHUB_PRIVATE"]=str(Path(TEMP.name)/"Private")
