"""Local readiness checks. No source documents leave the Mac."""
import json
import os
import shutil
import subprocess
import sys
import urllib.request

from .store import HOME
from .ocr import tesseract_path

def run():
    checks=[]
    def add(name,state,detail):
        checks.append({"name":name,"state":state,"detail":detail})
    add("Python","ok" if sys.version_info>=(3,10) else "attention",sys.version.split()[0])
    exe=tesseract_path()
    add("OCR","ok" if exe else "attention", "Tesseract available" if exe else "Tesseract missing")
    from .typeset import rapid_python
    rapid=rapid_python()
    try:
        available=bool(rapid) and subprocess.run([rapid,"-c",
            "import importlib.util; assert importlib.util.find_spec('rapidocr_onnxruntime')"],
            capture_output=True,timeout=15).returncode==0
    except (OSError,subprocess.TimeoutExpired):available=False
    add("Second OCR reader","ok" if available else "attention",
        "RapidOCR installed" if available else "Run scripts/install_ocr.py")
    from .mathreader import python_path
    model_dir=HOME/"Models/Pix2Text/1.1"
    files=[model_dir/"mfd-1.5-onnx/pix2text-mfd-1.5.onnx",
           model_dir/"mfr-1.5-onnx/encoder_model.onnx",
           model_dir/"mfr-1.5-onnx/decoder_model.onnx"]
    ready=bool(python_path()) and all(f.is_file() and f.stat().st_size>0 for f in files)
    add("Local math reader","ok" if ready else "attention",
        "Pix2Text environment and model files present" if ready else "Pix2Text setup incomplete")
    try:
        from .typeset import validate_spec,figure_check
        figure_check(validate_spec({"body":r"Evaluate [[\frac{x^{2}}{\sqrt{y}}]] for positive y."}))
        add("PDF renderer","ok","Math and font round-trip passed")
    except Exception as exc:add("PDF renderer","attention",str(exc)[:120])
    try:
        with urllib.request.urlopen("http://127.0.0.1:11434/api/tags",timeout=4) as r:
            models={m["name"] for m in json.load(r)["models"]}
        model=os.environ.get("JEEHUB_VISION_MODEL","gemma4:12b-mlx")
        add("Local vision model","ok" if model in models else "attention",
            "Configured model installed" if model in models else "Configured model missing")
    except Exception:add("Local vision model","attention","Ollama is unavailable")
    try:
        free=shutil.disk_usage(HOME).free
        add("Storage","ok" if free>=2*1024**3 else "attention",f"{free/1024**3:.1f} GB free")
    except OSError:add("Storage","attention","Study directory unavailable")
    if sys.platform.startswith("linux"):
        units={"dashboard":"jeehub-dashboard.service",**{
            name:"jeehub-"+name+".timer" for name in
            ("collect","index","plan","review","transfer","notes","typeset","math-reader",
             "vision-drafts","figure-trace","answer-refs")}}
        for name,unit in units.items():
            try:
                p=subprocess.run(["systemctl","is-active",unit],capture_output=True,text=True,timeout=5)
                add(name,"ok" if p.returncode==0 else "attention",p.stdout.strip() or "Unavailable")
            except (OSError,subprocess.TimeoutExpired):
                add(name,"attention","Cannot inspect systemd")
    else:
        try:
            p=subprocess.run(["/bin/launchctl","list"],capture_output=True,text=True,timeout=5)
            for name in ("dashboard","planner","collector","index","review","transfer","notes","typeset","math-reader","vision-drafts","figure-trace"):
                label="com.aadigorasia.jeestudyhub."+name
                add(name,"ok" if label in p.stdout.split() else "attention",
                    "Launch job registered" if label in p.stdout.split() else "Launch job missing")
        except (OSError,subprocess.TimeoutExpired):add("Launch jobs","attention","Cannot inspect launchd")
    return {"scope":"Local readiness checks only","checks":checks}
