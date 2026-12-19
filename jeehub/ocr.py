"""Find local OCR tools in both interactive and launchd environments."""
import os
import shutil

def tesseract_path():
    for path in (shutil.which("tesseract"),"/opt/homebrew/bin/tesseract","/usr/local/bin/tesseract"):
        if path and os.path.isfile(path) and os.access(path,os.X_OK):return path
    return None
