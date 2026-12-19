"""Install and prewarm the optional local math reader. Downloads models once."""
import os
import shutil
import subprocess
from pathlib import Path

home=Path(os.environ.get("JEEHUB_HOME",str(Path.home()/"Study/JEE Prep/StudyHub")))
env=home/"bin/pix2text-env"
uv=shutil.which("uv") or str(Path.home()/".local/bin/uv")
if not Path(uv).is_file():
    raise SystemExit("Install uv first, then run this script again.")
env.parent.mkdir(parents=True,exist_ok=True)
if not (env/"bin/python").exists():
    subprocess.run([uv,"venv","--python","3.12",str(env)],check=True)
subprocess.run([uv,"pip","install","--python",str(env/"bin/python"),
                "pix2text==1.1.7","rapidocr==3.9.1"],check=True)
settings={**os.environ,"PIX2TEXT_HOME":str(home/"Models/Pix2Text"),
          "OMP_NUM_THREADS":"2","OPENBLAS_NUM_THREADS":"2"}
settings.pop("HF_HUB_OFFLINE",None)
settings.pop("TRANSFORMERS_OFFLINE",None)
subprocess.run([str(env/"bin/python"),"-c",
    'from pix2text.text_formula_ocr import TextFormulaOCR; '
    'TextFormulaOCR.from_config({"languages":["en"]},device="cpu",enable_spell_checker=False)'],
    env=settings,check=True)
print("Local math reader ready. Install its scheduled job with scripts/install.py --only math-reader.")
