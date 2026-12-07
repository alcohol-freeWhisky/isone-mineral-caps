"""Rewrite the pptx without directory entries (they break some cloud editors)."""
import sys, zipfile, shutil, os
src = sys.argv[1]; tmp = src + ".tmp"
with zipfile.ZipFile(src) as zin, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
    for it in zin.infolist():
        if it.filename.endswith("/"):
            continue
        zout.writestr(it, zin.read(it.filename))
shutil.move(tmp, src)
