"""Python を入れていない人向けの ZIP を作る（署名のある公式 Python を同梱する）。
使い方: .venv\\Scripts\\python make_portable.py python-3.13.x-embed-amd64.zip ライセンス文のフォルダ
  1つ目は python.org の Windows embeddable package（.venv と同じ版）
  2つ目は LGPL-3.0 / GPL-3.0 の全文があるフォルダ（Blender の license\\spdx など）
署名のない .exe は Windows の Smart App Control に止められるので、この形にしている。"""
import glob, os, shutil, sys, zipfile
HERE = os.path.dirname(os.path.abspath(__file__))
embed, licenses = sys.argv[1], sys.argv[2]
OUT = os.path.join(HERE, "dist", "meguri-neko-pet")
SITE = os.path.join(HERE, ".venv", "Lib", "site-packages")
shutil.rmtree(OUT, ignore_errors=True)
py = os.path.join(OUT, "python")
with zipfile.ZipFile(embed) as z:
    z.extractall(py)
pth = glob.glob(os.path.join(py, "python*._pth"))[0]
with open(pth, "a", encoding="ascii") as f:
    f.write("\nsite-packages\n..\n")

def copy(rel):
    for src in glob.glob(os.path.join(SITE, rel)):
        dst = os.path.join(py, "site-packages", os.path.relpath(src, SITE))
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        if os.path.isdir(src):
            shutil.copytree(src, dst, ignore=shutil.ignore_patterns("__pycache__", "*.pyi", "*.lib"), dirs_exist_ok=True)
        else:
            shutil.copy2(src, dst)

# このアプリが使う部品だけ（全部入れると数百MBになる）
copy("shiboken6")
for rel in ("*.py", "support", "QtCore.pyd", "QtGui.pyd", "QtWidgets.pyd", "pyside6.abi3.dll", "Qt6Core.dll", "Qt6Gui.dll",
            "Qt6Widgets.dll", "msvcp140*.dll", "vcruntime140*.dll", "concrt140.dll",
            "plugins/platforms/qwindows.dll", "plugins/styles/*.dll"):
    copy("PySide6/" + rel)

for name in ("sprites", "sounds"):
    shutil.copytree(os.path.join(HERE, name), os.path.join(OUT, name))
for name in ("pet.py", "README.md", "SPRITES.md"):
    shutil.copy2(os.path.join(HERE, name), OUT)
os.makedirs(os.path.join(OUT, "licenses"))
for name in ("LGPL-3.0-or-later.txt", "GPL-3.0-or-later.txt"):
    shutil.copy2(os.path.join(licenses, name), os.path.join(OUT, "licenses"))
with open(os.path.join(OUT, "licenses", "THIRD_PARTY.txt"), "w", encoding="utf-8-sig", newline="\r\n") as f:
    f.write("""同梱しているソフトウェア

- Python（Python Software Foundation License）: python/LICENSE.txt
  https://www.python.org/
- Qt for Python (PySide6 / Shiboken6) と Qt（GNU LGPL v3）: このフォルダの LGPL-3.0 と GPL-3.0
  https://www.qt.io/qt-for-python  ソースコード: https://code.qt.io/cgit/pyside/pyside-setup.git/
  python/site-packages の中の部品は、利用者が同じ形の別の版に差し替えられます。
""")
with open(os.path.join(OUT, "巡ねこを起動.bat"), "w", encoding="cp932", newline="\r\n") as f:
    f.write('@echo off\ncd /d "%~dp0"\nstart "" "python\\pythonw.exe" pet.py\n')
zip_path = shutil.make_archive(os.path.join(HERE, "dist", "meguri-neko-pet-win64"), "zip", os.path.join(HERE, "dist"), "meguri-neko-pet")
size = sum(os.path.getsize(os.path.join(r, n)) for r, _, ns in os.walk(OUT) for n in ns)
print(f"展開後 {size / 1e6:.0f} MB / ZIP {os.path.getsize(zip_path) / 1e6:.0f} MB  {zip_path}")
