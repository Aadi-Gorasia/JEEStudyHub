"""Install the optional local OCR environment using uv."""
import os
import shutil
import subprocess
from pathlib import Path

home=Path(os.environ.get("JEEHUB_HOME",str(Path.home()/"Study/JEE Prep/StudyHub"))).expanduser()
uv=shutil.which("uv") or str(Path.home()/".local/bin/uv")
env=home/"bin/ocr-env"
env.parent.mkdir(parents=True,exist_ok=True)
if not (env/"bin/python").is_file():
    subprocess.run([uv,"venv","--python","3.12",str(env)],check=True)
subprocess.run([uv,"pip","install","--python",str(env/"bin/python"),
                "rapidocr_onnxruntime==1.4.4"],check=True)
print("Local OCR installed:",env)
