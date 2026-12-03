# -*- coding: utf-8 -*-
"""
MediaHub - Tous vos medias. Un seul endroit.

Retrouve toutes les images et videos de tous vos disques, les affiche dans
une fenetre Windows sobre, les lit sur place, en copie une selection, et
supprime les vrais doublons.

Ne deplace jamais, ne renomme jamais, ne supprime rien sans confirmation.
Fonctionne entierement hors ligne.
"""

import hashlib
import json
import os
import re
import shutil
import string
import subprocess
import sys
import time
from collections import OrderedDict

from PySide6.QtCore import (QAbstractListModel, QModelIndex, QObject, QRunnable,
                            QSize, Qt, QThread, QThreadPool, QTimer, QUrl,
                            Signal, Slot)
from PySide6.QtGui import (QAction, QColor, QFont, QIcon, QImage, QImageReader,
                           QPainter, QPainterPath, QPen, QPixmap, QPalette,
                           QPolygonF)
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtMultimediaWidgets import QVideoWidget
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QCheckBox,
                               QComboBox, QDialog, QFileDialog, QFrame,
                               QHBoxLayout, QLabel, QLineEdit, QListView,
                               QListWidget, QMainWindow, QMenu, QMessageBox,
                               QProgressBar, QPushButton, QSizePolicy, QSlider,
                               QSpinBox, QSplitter, QStackedWidget, QStyle,
                               QStyledItemDelegate, QToolBar, QToolButton,
                               QTreeWidget, QTreeWidgetItem, QVBoxLayout,
                               QWidget)

APP = "MediaHub"
VERSION = "1.1"

IMAGE_EXT = {".jpg", ".jpeg", ".jpe", ".jfif", ".png", ".gif", ".bmp", ".webp",
             ".tif", ".tiff", ".ico", ".avif", ".heic", ".heif", ".svg",
             ".raw", ".cr2", ".nef", ".arw", ".dng"}
VIDEO_EXT = {".mp4", ".m4v", ".mkv", ".avi", ".mov", ".wmv", ".flv", ".webm",
             ".mpg", ".mpeg", ".3gp", ".ts", ".m2ts", ".mts", ".ogv", ".divx",
             ".vob", ".rmvb", ".asf"}

SKIP_DIRS = {"$recycle.bin", "system volume information", "windows", "winsxs",
             "node_modules", ".git", ".svn", "__pycache__", "programdata",
             "$windows.~bt", "$windows.~ws", "recovery", "perflogs", "msocache",
             "packages", "inetcache", "webcache", "temporary internet files",
             ".cache", "cache", "cache2", "code cache", "gpucache",
             "shadercache", "service worker", "temp", "tmp", "microsoft",
             "nvidia corporation", "intel", "amd"}
PROGRAM_DIRS = {"program files", "program files (x86)", "appdata",
                "application data", "local settings"}

JUNK_RE = re.compile(
    r"(?:^|[\\/])(assets?|sprites?|icons?|icones?|textures?|tilesets?|tiles|"
    r"resources?|ressources?|node_modules|steamapps|\.minecraft|mods?|skins?|"
    r"packs?|emoji|emotes?|fonts?|polices|cache\w*|thumbnails?|vignettes?|"
    r"gui|ui|hud|www|img|imgs|graphics?|graphismes?|materials?|shaders?|"
    r"themes?|templates?|sdk|samples?|examples?|docs?|help|manual|"
    r"characters?|faces?|battlers?|animations?|parallaxes?|titles?|"
    r"resourcepacks?|texturepacks?|atlas|spritesheets?|tilemaps?|"
    r"unity|unreal|godot|bin|obj|debug|release)(?:[\\/]|$)", re.IGNORECASE)

SOFTWARE_EXT = {
    ".exe", ".dll", ".sys", ".msi", ".bat", ".cmd", ".ps1", ".py", ".pyw",
    ".js", ".ts", ".jsx", ".tsx", ".cs", ".cpp", ".c", ".h", ".hpp", ".java",
    ".jar", ".apk", ".so", ".dylib", ".sln", ".csproj", ".vcxproj", ".unity",
    ".uasset", ".godot", ".tscn", ".wasm", ".pyd", ".whl"
}
LITERARY_STRONG_EXT = {
    ".epub", ".mobi", ".azw3", ".fb2", ".cbz", ".cbr", ".docx", ".odt",
    ".rtf", ".scriv"
}
LITERARY_TEXT_EXT = {".txt", ".md", ".pdf", ".tex"}
SOFT_DOC_RE = re.compile(
    r"^(?:readme|license|licence|changelog|changes|history|requirements|"
    r"notice|copying|authors|contributors|contributing|todo|install|"
    r"manifest|package|tsconfig|pyproject|setup|cmakelists)", re.IGNORECASE)
LITERARY_RE = re.compile(
    r"(?:^|[\\/])(romans?|livres?|bouquins?|chapitres?|tomes?|manuscrits?|"
    r"recits?|récits?|histoires?|nouvelles?|fictions?|sagas?|bibliotheques?|"
    r"bibliothèques?|litterature|littérature|ecriture|écriture|ebooks?|bd|"
    r"mangas?|comics|couvertures?|illustrations?|oeuvres?|œuvres?|poesies?|"
    r"poésies?|essais?|scenari[oi]s?|planches?)(?:[\\/]|$)", re.IGNORECASE)
PHOTO_NAME_RE = re.compile(
    r"^(?:IMG|DSC|DSCN|DSCF|PXL|MVIMG|PANO|DCIM|PHOTO|PIC|WP|20\d{2}|19\d{2})[_-]?\d",
    re.IGNORECASE)
SCREENSHOT_RE = re.compile(
    r"(?:screenshot|capture|screen[_ -]?shot|snip|imprim|ecran|écran)",
    re.IGNORECASE)

CAT_ORDER = ("photo", "video", "literary", "misc", "software")
CAT_INFO = {
    "photo":    ("Photos personnelles",       "#3b82f6"),
    "video":    ("Vidéos",                    "#8b5cf6"),
    "literary": ("Littéraire / Romans",       "#f59e0b"),
    "misc":     ("Divers / Captures & Web",   "#64748b"),
    "software": ("Logiciels & Jeux (Protégé)", "#ef4444"),
}

# Fichiers presents dans l'explorateur mais stockes en ligne (Google Drive,
# OneDrive...). Les ouvrir declenche un telechargement complet.
CLOUD_MASK = 0x00001000 | 0x00040000 | 0x00400000
CLOUD_NAMES = ("google drive", "googledrive", "drivefs", "onedrive",
               "dropbox", "icloud", "mega", "pcloud", "box")

MIN_SIZE = 15 * 1024
THUMB = 176
MOIS = ["", "janvier", "fevrier", "mars", "avril", "mai", "juin", "juillet",
        "aout", "septembre", "octobre", "novembre", "decembre"]


# --------------------------------------------------------------------------
# Ressources et stockage
# --------------------------------------------------------------------------

def resource(nom):
    bases = []
    if getattr(sys, "frozen", False):
        bases = [getattr(sys, "_MEIPASS", ""), os.path.dirname(sys.executable)]
    else:
        bases = [os.path.dirname(os.path.abspath(__file__))]
    bases.append(os.getcwd())
    for b in bases:
        if b:
            f = os.path.join(b, nom)
            if os.path.isfile(f):
                return f
    return ""


def data_dir():
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    d = os.path.join(base, APP)
    os.makedirs(os.path.join(d, "thumbs"), exist_ok=True)
    return d


DATA = data_dir()
CONFIG_FILE = os.path.join(DATA, "config.json")
INDEX_FILE = os.path.join(DATA, "index.json")
FAV_FILE = os.path.join(DATA, "favoris.json")
MOVE_LOG_FILE = os.path.join(DATA, "moves_history.json")
THUMB_DIR = os.path.join(DATA, "thumbs")


def jload(path, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def jsave(path, obj):
    try:
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False)
        os.replace(tmp, path)
    except Exception:
        pass


def long_path(p):
    """Windows refuse les chemins de plus de 260 caracteres sans ce prefixe."""
    if os.name == "nt" and len(p) > 240 and not p.startswith("\\\\?\\"):
        ap = os.path.abspath(p)
        return ("\\\\?\\UNC" + ap[1:]) if ap.startswith("\\\\") else ("\\\\?\\" + ap)
    return p


def human(n):
    for u in ("o", "Ko", "Mo", "Go"):
        if n < 1024:
            return ("%.0f %s" % (n, u)) if u == "o" else ("%.1f %s" % (n, u))
        n /= 1024.0
    return "%.1f To" % n


def volume_info(root):
    if os.name != "nt":
        return "", ""
    try:
        import ctypes
        name = ctypes.create_unicode_buffer(261)
        fs = ctypes.create_unicode_buffer(261)
        ctypes.windll.kernel32.GetVolumeInformationW(
            ctypes.c_wchar_p(root), name, 260, None, None, None, fs, 260)
        return name.value or "", fs.value or ""
    except Exception:
        return "", ""


def cloud_drive_label(root):
    label, fs = volume_info(root)
    for cand in (label, fs, root):
        low = (cand or "").lower()
        for n in CLOUD_NAMES:
            if n in low:
                return label or n.title()
    return ""


def all_drives():
    out = []
    if os.name == "nt":
        try:
            import ctypes
            bits = ctypes.windll.kernel32.GetLogicalDrives()
            for i, letter in enumerate(string.ascii_uppercase):
                if bits & (1 << i):
                    root = letter + ":\\"
                    t = ctypes.windll.kernel32.GetDriveTypeW(root)
                    if t in (2, 3, 4, 6) and os.path.isdir(root):
                        out.append(root)
        except Exception:
            pass
        if not out:
            out = [d + ":\\" for d in string.ascii_uppercase
                   if os.path.isdir(d + ":\\")]
    else:
        out.append(os.path.expanduser("~"))
        for b in ("/media", "/mnt", "/Volumes"):
            if os.path.isdir(b):
                out += [os.path.join(b, n) for n in os.listdir(b)
                        if os.path.isdir(os.path.join(b, n))]
    return out


def get_config():
    cfg = jload(CONFIG_FILE, {})
    if not cfg.get("folders"):
        cfg["folders"] = all_drives()
    cfg.setdefault("include_programs", False)
    cfg.setdefault("dest", "")
    cfg.setdefault("load_cloud", False)
    cfg.setdefault("excluded", [])
    cfg.setdefault("refuses", [])
    jsave(CONFIG_FILE, cfg)
    return cfg


def open_external(path):
    try:
        if os.name == "nt":
            os.startfile(path)
        elif sys.platform == "darwin":
            subprocess.Popen(["open", path])
        else:
            subprocess.Popen(["xdg-open", path])
    except Exception:
        pass


def reveal(path):
    try:
        if os.name == "nt":
            subprocess.Popen('explorer /select,"%s"' % os.path.normpath(path))
        elif sys.platform == "darwin":
            subprocess.Popen(["open", "-R", path])
        else:
            subprocess.Popen(["xdg-open", os.path.dirname(path)])
    except Exception:
        pass


def find_ffmpeg():
    p = shutil.which("ffmpeg")
    if p:
        return p
    local = resource("ffmpeg.exe")
    return local or ""


FFMPEG = ""


# --------------------------------------------------------------------------
# Date de prise de vue (EXIF), sans bibliotheque externe
# --------------------------------------------------------------------------

def _tiff_date(seg):
    if len(seg) < 8:
        return ""
    if seg[:2] == b"II":
        u16 = lambda o: int.from_bytes(seg[o:o + 2], "little")
        u32 = lambda o: int.from_bytes(seg[o:o + 4], "little")
    elif seg[:2] == b"MM":
        u16 = lambda o: int.from_bytes(seg[o:o + 2], "big")
        u32 = lambda o: int.from_bytes(seg[o:o + 4], "big")
    else:
        return ""
    if u16(2) != 42:
        return ""
    trouve = {}

    def lire_ifd(offset, profondeur=0):
        if profondeur > 2 or offset <= 0 or offset + 2 > len(seg):
            return
        n = u16(offset)
        if n > 512:
            return
        for i in range(n):
            e = offset + 2 + i * 12
            if e + 12 > len(seg):
                return
            tag, typ, cnt, val = u16(e), u16(e + 2), u32(e + 4), u32(e + 8)
            if tag == 0x8769:
                lire_ifd(val, profondeur + 1)
            elif tag in (0x9003, 0x9004, 0x0132) and typ == 2 and 18 <= cnt <= 24:
                pos = val if cnt > 4 else e + 8
                if pos + 19 <= len(seg):
                    trouve[tag] = seg[pos:pos + 19].decode("ascii", "ignore")

    lire_ifd(u32(4))
    for tag in (0x9003, 0x9004, 0x0132):
        if trouve.get(tag):
            return trouve[tag]
    return ""


def exif_timestamp(path, taille_lue=196608):
    """Date de prise de vue en secondes, 0 si absente."""
    try:
        with open(long_path(path), "rb") as f:
            tete = f.read(taille_lue)
    except Exception:
        return 0
    txt = ""
    if tete[:2] == b"\xff\xd8":
        i = 2
        while i + 4 <= len(tete) and tete[i] == 0xFF:
            marqueur = tete[i + 1]
            if marqueur in (0xD8, 0xD9, 0xDA):
                break
            taille = int.from_bytes(tete[i + 2:i + 4], "big")
            if taille < 2:
                break
            if marqueur == 0xE1 and tete[i + 4:i + 10] == b"Exif\x00\x00":
                txt = _tiff_date(tete[i + 10:i + 2 + taille])
                break
            i += 2 + taille
    elif tete[:2] in (b"II", b"MM"):
        txt = _tiff_date(tete)
    if not txt:
        return 0
    try:
        t = time.strptime(txt.strip().replace("/", ":"), "%Y:%m:%d %H:%M:%S")
        if not (1900 < t.tm_year < 2100):
            return 0
        return int(time.mktime(t))
    except Exception:
        return 0


class ExifWorker(QThread):
    """Complete les dates de prise de vue en tache de fond."""
    progress = Signal(int, int)
    done = Signal(dict)

    def __init__(self, items):
        super().__init__()
        self.items = items
        self.stop = False

    def run(self):
        res = {}
        total = max(1, len(self.items))
        for i, it in enumerate(self.items, 1):
            if self.stop:
                break
            res[it["p"]] = exif_timestamp(it["p"])
            if i % 50 == 0:
                self.progress.emit(i, total)
        self.progress.emit(total, total)
        self.done.emit(res)


def date_of(it):
    """Date de prise de vue si connue, sinon date du fichier."""
    return it.get("t") or it["m"]


def inspect_folder_files(folder, filenames=None):
    """Detecte la presence de fichiers logiciels ou litteraires dans un dossier."""
    has_sw = False
    has_lit = False
    if filenames is None:
        try:
            filenames = os.listdir(long_path(folder))
        except OSError:
            filenames = []
    for fn in filenames:
        low = fn.lower()
        stem, ext = os.path.splitext(low)
        if ext in SOFTWARE_EXT or low in (
                "package.json", "pyproject.toml", "cargo.toml", "go.mod",
                "cmakelists.txt", "makefile"):
            has_sw = True
        elif ext in LITERARY_STRONG_EXT:
            has_lit = True
        elif ext in LITERARY_TEXT_EXT and not SOFT_DOC_RE.match(stem):
            has_lit = True
        if has_sw and has_lit:
            break
    return has_sw, has_lit


def classify_items(items, folder_ctx=None):
    """Classe chaque media (photo, video, literary, software, misc) selon son contexte."""
    stats = {}
    dir_raw = {}
    for it in items:
        dn = it["dn"]
        d = it["d"]
        dir_raw.setdefault(dn, d)
        st = stats.setdefault(dn, [0, 0])
        if it["k"] == "image":
            st[0] += 1
            if it["s"] < 150 * 1024:
                st[1] += 1

    dir_type = {}
    for dn, d in dir_raw.items():
        if folder_ctx is not None and dn in folder_ctx:
            has_sw, has_lit = folder_ctx[dn]
        else:
            has_sw, has_lit = inspect_folder_files(d)

        low_d = dn
        is_prog_path = ("program files" in low_d or "appdata" in low_d
                        or bool(JUNK_RE.search(d)))
        is_lit_path = bool(LITERARY_RE.search(d))
        tot, small = stats[dn]
        is_asset_pack = (tot >= 35 and small / max(1, tot) >= 0.85)

        if is_prog_path or (has_sw and not (is_lit_path and has_lit)):
            dir_type[dn] = "software"
        elif has_lit or is_lit_path:
            dir_type[dn] = "literary"
        elif is_asset_pack:
            dir_type[dn] = "software"
        else:
            dir_type[dn] = ""

    # Propagation descendante : un sous-dossier d'un roman reste litteraire,
    # un sous-dossier d'un logiciel reste protege.
    lit_root = {}
    ordered_dirs = sorted(dir_raw.keys(), key=len)
    for dn in ordered_dirs:
        t = dir_type.get(dn, "")
        parent_lit = None
        parent_sw = False
        cur = dn
        while True:
            par = os.path.dirname(cur)
            if not par or par == cur:
                break
            pt = dir_type.get(par, "")
            if pt == "literary":
                parent_lit = lit_root.get(par, dir_raw.get(par, par))
            elif pt == "software":
                parent_sw = True
                break
            cur = par
        if t == "literary":
            lit_root[dn] = parent_lit or dir_raw[dn]
        elif t == "software":
            pass
        elif parent_sw:
            dir_type[dn] = "software"
        elif parent_lit:
            dir_type[dn] = "literary"
            lit_root[dn] = parent_lit

    for it in items:
        dn = it["dn"]
        dt = dir_type.get(dn, "")
        if dt == "software":
            it["cat"] = "software"
            it.pop("unit", None)
        elif dt == "literary":
            it["cat"] = "literary"
            it["unit"] = lit_root.get(dn, it["d"])
        elif it["k"] == "video":
            it["cat"] = "video"
            it.pop("unit", None)
        elif SCREENSHOT_RE.search(it["n"]) or SCREENSHOT_RE.search(it["d"]):
            it["cat"] = "misc"
            it.pop("unit", None)
        elif (it.get("t") or PHOTO_NAME_RE.match(it["n"])
              or it["s"] >= 180 * 1024):
            it["cat"] = "photo"
            it.pop("unit", None)
        else:
            it["cat"] = "misc"
            it.pop("unit", None)


# --------------------------------------------------------------------------
# Analyse des disques
# --------------------------------------------------------------------------

class Scanner(QThread):
    progress = Signal(str, int)
    done = Signal(list, dict)

    def __init__(self, folders, include_programs):
        super().__init__()
        self.folders = folders
        self.incl = include_programs
        self.stop = False
        self.report = {}

    def run(self):
        skip = set(SKIP_DIRS) | (set() if self.incl else PROGRAM_DIRS)
        cloud_roots = set()
        for f in self.folders:
            dr = os.path.splitdrive(f)[0]
            root = (dr + os.sep) if dr else f
            if cloud_drive_label(root):
                cloud_roots.add(os.path.normcase(root))
        items, seen = [], set()
        folder_ctx = {}
        last = 0.0
        for root_dir in self.folders:
            info = {"fichiers": 0, "dossiers": 0, "ignores": 0, "erreurs": []}
            self.report[root_dir] = info
            if self.stop:
                continue
            if not os.path.isdir(root_dir):
                info["erreurs"].append(
                    "Emplacement inaccessible (deconnecte, eteint ou protege)")
                continue

            def onerr(e, info=info):
                if len(info["erreurs"]) < 10:
                    info["erreurs"].append(
                        "%s : %s" % (getattr(e, "filename", "?"),
                                     getattr(e, "strerror", None) or e))

            for root, dirs, files in os.walk(root_dir, topdown=True,
                                             onerror=onerr):
                if self.stop:
                    break
                info["dossiers"] += 1
                avant = len(dirs)
                dirs[:] = [d for d in dirs if d.lower() not in skip]
                info["ignores"] += avant - len(dirs)
                dnn = os.path.normcase(root)
                folder_ctx[dnn] = inspect_folder_files(root, files)
                now = time.time()
                if now - last > 0.15:
                    last = now
                    self.progress.emit(root, len(items))
                for fn in files:
                    ext = os.path.splitext(fn)[1].lower()
                    if ext in IMAGE_EXT:
                        kind = "image"
                    elif ext in VIDEO_EXT:
                        kind = "video"
                    else:
                        continue
                    full = os.path.join(root, fn)
                    key = os.path.normcase(full)
                    if key in seen:
                        continue
                    try:
                        st = os.stat(full)
                    except OSError:
                        continue
                    if st.st_size < MIN_SIZE:
                        continue
                    seen.add(key)
                    attrs = getattr(st, "st_file_attributes", 0)
                    cloud = 1 if (attrs & CLOUD_MASK) else 0
                    if not cloud and any(dnn.startswith(c) for c in cloud_roots):
                        cloud = 1
                    items.append({"p": full, "n": fn, "k": kind, "e": ext,
                                  "s": st.st_size, "m": int(st.st_mtime),
                                  "d": root, "dn": dnn, "c": cloud})
                    info["fichiers"] += 1
        classify_items(items, folder_ctx)
        items.sort(key=lambda x: -x["m"])
        self.done.emit(items, self.report)


# --------------------------------------------------------------------------
# Copie (jamais de deplacement) et corbeille
# --------------------------------------------------------------------------

class Copier(QThread):
    progress = Signal(int, int, str)
    done = Signal(int, list, str)

    def __init__(self, paths, dest):
        super().__init__()
        self.paths, self.dest, self.stop = paths, dest, False

    def run(self):
        errors, ok = [], 0
        try:
            os.makedirs(self.dest, exist_ok=True)
        except Exception as e:
            self.done.emit(0, ["Dossier impossible a creer : %s" % e], self.dest)
            return
        total = len(self.paths)
        for i, p in enumerate(self.paths, 1):
            if self.stop:
                break
            try:
                nom = os.path.basename(p)
                cible = os.path.join(self.dest, nom)
                if os.path.exists(cible):
                    base, ext = os.path.splitext(nom)
                    n = 2
                    while os.path.exists(cible):
                        cible = os.path.join(self.dest, "%s (%d)%s" % (base, n, ext))
                        n += 1
                shutil.copy2(long_path(p), long_path(cible))
                ok += 1
            except Exception as e:
                errors.append("%s : %s" % (os.path.basename(p), e))
            self.progress.emit(i, total, os.path.basename(p))
        self.done.emit(ok, errors, self.dest)


def _unique_dest_path(dest_dir, name, is_dir=False):
    cible = os.path.join(dest_dir, name)
    if not os.path.exists(long_path(cible)):
        return cible
    base, ext = ("", "") if is_dir else os.path.splitext(name)
    if is_dir:
        base = name
    n = 2
    while os.path.exists(long_path(cible)):
        cible = os.path.join(dest_dir, "%s (%d)%s" % (base, n, ext))
        n += 1
    return cible


class SafeMover(QThread):
    """Deplacement verifie (copie + controle de taille avant suppression).
    Prend en charge les fichiers individuels et les dossiers entiers (unites litteraires)."""
    progress = Signal(int, int, str)
    done = Signal(list, list)

    def __init__(self, ops):
        """ops: liste de tuples ('file'|'dir', src_path, dest_dir)."""
        super().__init__()
        self.ops = ops
        self.stop = False

    def _move_one_file(self, src, cible):
        lp_src = long_path(src)
        lp_dst = long_path(cible)
        if os.path.normcase(os.path.abspath(src)) == os.path.normcase(os.path.abspath(cible)):
            return False
        os.makedirs(long_path(os.path.dirname(cible)), exist_ok=True)
        src_size = os.path.getsize(lp_src)
        shutil.copy2(lp_src, lp_dst)
        if not os.path.isfile(lp_dst) or os.path.getsize(lp_dst) != src_size:
            raise IOError("Verification de taille echouee apres copie")
        os.remove(lp_src)
        return True

    def run(self):
        moved, errors = [], []
        total = len(self.ops)
        for i, (kind, src, dest_dir) in enumerate(self.ops, 1):
            if self.stop:
                break
            label = os.path.basename(src.rstrip("\\/")) or src
            self.progress.emit(i, total, label)
            try:
                os.makedirs(long_path(dest_dir), exist_ok=True)
                if kind == "file":
                    if not os.path.isfile(long_path(src)):
                        continue
                    cible = _unique_dest_path(dest_dir, os.path.basename(src))
                    if self._move_one_file(src, cible):
                        moved.append((src, cible))
                elif kind == "dir":
                    if not os.path.isdir(long_path(src)):
                        continue
                    norm_src = os.path.normcase(os.path.abspath(src))
                    norm_dst = os.path.normcase(os.path.abspath(dest_dir))
                    if norm_dst == norm_src or norm_dst.startswith(norm_src + os.sep):
                        errors.append("%s : impossible de deplacer un dossier dans lui-meme" % label)
                        continue
                    target_root = _unique_dest_path(dest_dir, label, is_dir=True)
                    dir_failed = False
                    for r, _, files in os.walk(long_path(src)):
                        rel = os.path.relpath(r, long_path(src))
                        sub_dst = target_root if rel == "." else os.path.join(target_root, rel)
                        for fn in files:
                            sf = os.path.join(r, fn)
                            df = os.path.join(sub_dst, fn)
                            try:
                                if self._move_one_file(sf, df):
                                    # Normalise sans prefixe \\?\ si present
                                    orig_sf = os.path.join(src, rel, fn) if rel != "." else os.path.join(src, fn)
                                    moved.append((orig_sf, df))
                            except Exception as fe:
                                errors.append("%s : %s" % (fn, fe))
                                dir_failed = True
                    if not dir_failed:
                        try:
                            shutil.rmtree(long_path(src), ignore_errors=True)
                        except Exception:
                            pass
            except Exception as e:
                errors.append("%s : %s" % (label, e))
        self.done.emit(moved, errors)


def send_to_trash(paths):
    """Envoie a la corbeille Windows (recuperable)."""
    if not paths:
        return True, ""
    if os.name == "nt":
        try:
            import ctypes
            from ctypes import wintypes

            class SHFILEOPSTRUCTW(ctypes.Structure):
                _fields_ = [("hwnd", wintypes.HWND),
                            ("wFunc", wintypes.UINT),
                            ("pFrom", wintypes.LPCWSTR),
                            ("pTo", wintypes.LPCWSTR),
                            ("fFlags", ctypes.c_uint),
                            ("fAnyOperationsAborted", wintypes.BOOL),
                            ("hNameMappings", ctypes.c_uint),
                            ("lpszProgressTitle", wintypes.LPCWSTR)]

            buf = "\0".join(os.path.normpath(p) for p in paths) + "\0"
            op = SHFILEOPSTRUCTW(None, 3, buf, None,
                                 0x0004 | 0x0010 | 0x0040 | 0x0400,
                                 False, 0, None)
            r = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
            if r == 0 and not op.fAnyOperationsAborted:
                return True, ""
            return False, "Code Windows %s" % r
        except Exception as e:
            return False, str(e)
    qdir = os.path.join(DATA, "corbeille")
    os.makedirs(qdir, exist_ok=True)
    for p in paths:
        try:
            t = os.path.join(qdir, os.path.basename(p))
            n = 2
            while os.path.exists(t):
                b, e = os.path.splitext(os.path.basename(p))
                t = os.path.join(qdir, "%s (%d)%s" % (b, n, e))
                n += 1
            shutil.move(p, t)
        except Exception as e:
            return False, str(e)
    return True, qdir


# --------------------------------------------------------------------------
# Doublons : uniquement dans un meme dossier, contenu strictement identique
# --------------------------------------------------------------------------

COPY_MARKER = re.compile(
    r"(\(\s*\d+\s*\)\s*$|-\s*copie|_copie|\bcopie\b|\bcopy\b|\bduplicata\b"
    r"|~\d+$|\s-\s\d+$)", re.IGNORECASE)


def keep_score(it):
    base = os.path.splitext(it["n"])[0]
    return (1 if COPY_MARKER.search(base) else 0, len(it["n"]), it["m"])


def file_digest(path, size, chunk=1024 * 1024):
    h = hashlib.blake2b(digest_size=20)
    h.update(str(size).encode())
    with open(long_path(path), "rb") as f:
        while True:
            b = f.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


class DupScanner(QThread):
    progress = Signal(str, int, int)
    done = Signal(list)

    def __init__(self, items):
        super().__init__()
        self.items = items
        self.stop = False

    def run(self):
        buckets = {}
        for it in self.items:
            buckets.setdefault((it["dn"], it["s"]), []).append(it)
        cands = [g for g in buckets.values() if len(g) > 1]
        total = sum(it["s"] for g in cands for it in g) or 1
        vus = 0
        groups = []
        for g in cands:
            if self.stop:
                break
            par_hash = {}
            for it in g:
                if self.stop:
                    break
                try:
                    d = file_digest(it["p"], it["s"])
                    par_hash.setdefault(d, []).append(it)
                except Exception:
                    pass
                vus += it["s"]
                self.progress.emit(it["d"], vus, total)
            for meme in par_hash.values():
                if len(meme) > 1:
                    meme.sort(key=keep_score)
                    groups.append({"keep": meme[0], "dups": meme[1:]})
        groups.sort(key=lambda x: -sum(i["s"] for i in x["dups"]))
        self.done.emit(groups)


# --------------------------------------------------------------------------
# Vignettes
# --------------------------------------------------------------------------

class ThumbSignals(QObject):
    ready = Signal(str, QImage)

    def __init__(self, parent=None):
        super().__init__(parent)


class ThumbJob(QRunnable):
    MAX_IMAGE = 260 * 1024 * 1024

    def __init__(self, item, sig):
        super().__init__()
        self.it, self.sig = item, sig

    def cache_file(self):
        h = hashlib.md5(("%s|%s|%s" % (self.it["p"], self.it["m"], self.it["s"]))
                        .encode("utf-8", "ignore")).hexdigest()
        return os.path.join(THUMB_DIR, h + ".jpg")

    @Slot()
    def run(self):
        cf = self.cache_file()
        img = QImage()
        try:
            if os.path.isfile(cf) and os.path.getsize(cf) > 0:
                img.load(cf)
            elif self.it["k"] == "image" and self.it["s"] <= self.MAX_IMAGE:
                r = QImageReader(long_path(self.it["p"]))
                r.setAutoTransform(True)
                sz = r.size()
                if sz.isValid() and sz.width() > 0:
                    r.setScaledSize(sz.scaled(THUMB * 2, THUMB * 2,
                                              Qt.KeepAspectRatio))
                img = r.read()
                if not img.isNull():
                    img = img.scaled(THUMB, THUMB, Qt.KeepAspectRatio,
                                     Qt.SmoothTransformation)
                    img.save(cf, "JPG", 82)
            elif (self.it["k"] == "video" and FFMPEG
                  and os.path.isfile(self.it["p"])):
                si = None
                if os.name == "nt":
                    si = subprocess.STARTUPINFO()
                    si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
                subprocess.run([FFMPEG, "-y", "-ss", "3", "-i", self.it["p"],
                                "-frames:v", "1", "-vf", "scale=%d:-2" % THUMB,
                                "-q:v", "5", cf],
                               stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL,
                               timeout=25, startupinfo=si)
                if os.path.isfile(cf) and os.path.getsize(cf) > 0:
                    img.load(cf)
        except Exception:
            img = QImage()
        try:
            self.sig.ready.emit(self.it["p"], img)
        except RuntimeError:
            pass


def placeholder(kind, ext, cloud=False):
    pm = QPixmap(THUMB, THUMB)
    pm.fill(QColor("#242428"))
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    if kind == "video":
        p.setBrush(QColor("#9a9aa4"))
        p.setPen(Qt.NoPen)
        from PySide6.QtCore import QPointF
        p.drawPolygon(QPolygonF([QPointF(THUMB * .40, THUMB * .32),
                                 QPointF(THUMB * .40, THUMB * .60),
                                 QPointF(THUMB * .66, THUMB * .46)]))
    else:
        p.setPen(QPen(QColor("#9a9aa4"), 3))
        p.drawRect(int(THUMB * .30), int(THUMB * .30),
                   int(THUMB * .40), int(THUMB * .30))
        p.drawLine(int(THUMB * .30), int(THUMB * .52),
                   int(THUMB * .44), int(THUMB * .40))
        p.drawLine(int(THUMB * .44), int(THUMB * .40),
                   int(THUMB * .70), int(THUMB * .60))
    f = QFont(); f.setPointSize(10); f.setBold(True)
    p.setFont(f); p.setPen(QColor("#7a7a84"))
    p.drawText(0, int(THUMB * .70), THUMB, 26, Qt.AlignCenter,
               ext.upper().lstrip("."))
    if cloud:
        f2 = QFont(); f2.setPointSize(8)
        p.setFont(f2); p.setPen(QColor("#6e6e78"))
        p.drawText(0, int(THUMB * .82), THUMB, 20, Qt.AlignCenter, "EN LIGNE")
    p.end()
    return pm


class MediaModel(QAbstractListModel):
    def __init__(self):
        super().__init__()
        self.rows = []
        self.favs = set(jload(FAV_FILE, []))
        self.cache = OrderedDict()
        self.pending = set()
        self.failed = set()
        self.load_cloud = False
        self.show_folder = True
        self.forced = set()
        self.cloud_inflight = set()
        self.row_of = {}
        self.ph = {}
        self.sig = ThumbSignals(self)
        self.sig.ready.connect(self.on_thumb)
        self.pool = QThreadPool.globalInstance()
        self.pool.setMaxThreadCount(max(2, min(6, os.cpu_count() or 4)))

    def set_rows(self, rows):
        self.beginResetModel()
        self.rows = rows
        self.row_of = {it["p"]: i for i, it in enumerate(rows)}
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def item(self, row):
        return self.rows[row] if 0 <= row < len(self.rows) else None

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        it = self.rows[index.row()]
        if role == Qt.DisplayRole:
            n = it["n"]
            if len(n) > 30:
                n = n[:14] + "..." + n[-13:]
            return n
        if role == Qt.DecorationRole:
            pm = self.cache.get(it["p"])
            if pm is not None:
                self.cache.move_to_end(it["p"])
                return pm
            key = (it["k"], it["e"], bool(it.get("c")) and not self.load_cloud
                   and it["p"] not in self.forced)
            if key not in self.ph:
                self.ph[key] = placeholder(*key)
            return self.ph[key]
        if role == Qt.ToolTipRole:
            d = date_of(it)
            return "%s\n%s  -  %s  -  %s%s" % (
                it["p"], it["k"].capitalize(), human(it["s"]),
                time.strftime("%d/%m/%Y %H:%M", time.localtime(d)),
                "  (date de prise de vue)" if it.get("t") else "")
        return None

    def request_rows(self, first, last, budget=28):
        started = 0
        first = max(0, first)
        last = min(len(self.rows) - 1, last)
        for r in range(first, last + 1):
            if started >= budget:
                break
            it = self.rows[r]
            if (it["p"] in self.cache or it["p"] in self.pending
                    or it["p"] in self.failed):
                continue
            if it.get("c") and not self.load_cloud and it["p"] not in self.forced:
                continue
            if it.get("c"):
                if len(self.cloud_inflight) >= 2:
                    continue
                self.cloud_inflight.add(it["p"])
            self.pending.add(it["p"])
            self.pool.start(ThumbJob(it, self.sig))
            started += 1
        return started

    def force_preview(self, items):
        for it in items:
            self.forced.add(it["p"])
            self.failed.discard(it["p"])
            if it["p"] not in self.cache and it["p"] not in self.pending:
                self.pending.add(it["p"])
                if it.get("c"):
                    self.cloud_inflight.add(it["p"])
                self.pool.start(ThumbJob(it, self.sig))

    @Slot(str, QImage)
    def on_thumb(self, path, img):
        self.pending.discard(path)
        self.cloud_inflight.discard(path)
        if img.isNull():
            self.failed.add(path)
            return
        self.cache[path] = QPixmap.fromImage(img)
        while len(self.cache) > 1400:
            self.cache.popitem(last=False)
        r = self.row_of.get(path)
        if r is not None and 0 <= r < len(self.rows):
            idx = self.index(r, 0)
            self.dataChanged.emit(idx, idx, [Qt.DecorationRole])

    def toggle_fav(self, path):
        if path in self.favs:
            self.favs.discard(path)
        else:
            self.favs.add(path)
        jsave(FAV_FILE, sorted(self.favs))
        r = self.row_of.get(path)
        if r is not None:
            idx = self.index(r, 0)
            self.dataChanged.emit(idx, idx, [Qt.DisplayRole])
        return path in self.favs


class TileDelegate(QStyledItemDelegate):
    """Vignette, nom du fichier, puis dossier ou il se trouve."""

    def __init__(self, view, model):
        super().__init__(view)
        self.view = view
        self.model = model

    def sizeHint(self, option, index):
        g = self.view.gridSize()
        return QSize(g.width() - 8, g.height() - 8)

    def paint(self, painter, option, index):
        it = self.model.item(index.row())
        if it is None:
            return
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        r = option.rect.adjusted(4, 4, -4, -4)
        sel = bool(option.state & QStyle.State_Selected)
        hov = bool(option.state & QStyle.State_MouseOver)
        if sel:
            painter.setBrush(QColor("#252a32"))
            painter.setPen(QPen(QColor("#4c7aaf"), 1.2))
            painter.drawRoundedRect(r, 6, 6)
        elif hov:
            painter.setBrush(QColor("#212328"))
            painter.setPen(QPen(QColor("#32353c"), 1))
            painter.drawRoundedRect(r, 6, 6)

        ic = self.view.iconSize().height()
        box = r.adjusted(7, 7, -7, 0)
        box.setHeight(ic)
        pm = index.data(Qt.DecorationRole)
        if isinstance(pm, QPixmap) and not pm.isNull():
            sc = pm.scaled(box.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation)
            px = box.x() + (box.width() - sc.width()) // 2
            py = box.y() + (box.height() - sc.height()) // 2
            painter.save()
            clip = QPainterPath()
            clip.addRoundedRect(px, py, sc.width(), sc.height(), 4, 4)
            painter.setClipPath(clip)
            painter.drawPixmap(px, py, sc)
            painter.restore()

        f = painter.font()
        fm = painter.fontMetrics()
        ty = r.y() + ic + 12
        wid = r.width() - 14
        painter.setPen(QColor("#ffffff") if sel else QColor("#e2e4e8"))
        nom = index.data(Qt.DisplayRole) or it["n"]
        if it["p"] in self.model.favs:
            nom = "★ " + nom
        painter.drawText(r.x() + 7, ty, wid, fm.height(),
                         Qt.AlignHCenter | Qt.AlignVCenter,
                         fm.elidedText(nom, Qt.ElideMiddle, wid))
        if self.model.show_folder:
            f2 = QFont(f)
            f2.setPointSizeF(max(7.5, f.pointSizeF() - 1.2))
            painter.setFont(f2)
            fm2 = painter.fontMetrics()
            painter.setPen(QColor("#8b9099"))
            parts = [x for x in re.split(r"[\\/]", it["d"]) if x]
            court = " / ".join(parts[-2:]) if parts else it["d"]
            cat = it.get("cat")
            if cat == "software":
                court += " · Logiciel"
            elif cat == "literary":
                court += " · Littéraire"
            elif it["k"] == "video":
                court += " · Vidéo"
            painter.drawText(r.x() + 7, ty + fm.height() + 2, wid, fm2.height(),
                             Qt.AlignHCenter | Qt.AlignVCenter,
                             fm2.elidedText(court, Qt.ElideLeft, wid))
            if it.get("c"):
                painter.setPen(QColor("#6a707a"))
                painter.drawText(r.x() + 7, ty + fm.height() + fm2.height() + 2,
                                 wid, fm2.height(), Qt.AlignHCenter, "en ligne")
        painter.restore()


# --------------------------------------------------------------------------
# Visionneuse et diaporama
# --------------------------------------------------------------------------

class ImageLoader(QThread):
    loaded = Signal(str, QImage)

    def __init__(self, path):
        super().__init__()
        self.path = path

    def run(self):
        img = QImage()
        try:
            r = QImageReader(long_path(self.path))
            r.setAutoTransform(True)
            img = r.read()
        except Exception:
            img = QImage()
        try:
            self.loaded.emit(self.path, img)
        except RuntimeError:
            pass


def ms(v):
    v = max(0, v // 1000)
    return ("%d:%02d" % (v // 60, v % 60) if v < 3600 else
            "%d:%02d:%02d" % (v // 3600, (v % 3600) // 60, v % 60))


class Viewer(QMainWindow):
    def __init__(self, parent, model, row, diaporama=False, delai=4):
        super().__init__(parent)
        self.model, self.row = model, row
        self.loader = None
        self.setWindowTitle(APP + " - Visionneuse")
        self.resize(1180, 780)

        centre = QWidget()
        lay = QVBoxLayout(centre)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        self.pic = QLabel(alignment=Qt.AlignCenter)
        self.pic.setStyleSheet("background:#000;")
        self.pic.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.video = QVideoWidget()
        self.video.setStyleSheet("background:#000;")
        self.player = QMediaPlayer(self)
        self.audio = QAudioOutput(self)
        self.player.setAudioOutput(self.audio)
        self.player.setVideoOutput(self.video)
        self.audio.setVolume(0.8)
        self.player.errorOccurred.connect(self.on_media_error)
        self.player.positionChanged.connect(self.on_pos)
        self.player.durationChanged.connect(self.on_dur)
        self.player.playbackStateChanged.connect(self.on_state)
        self.player.mediaStatusChanged.connect(self.on_status)
        lay.addWidget(self.pic, 1)
        lay.addWidget(self.video, 1)

        self.ctrl = QWidget()
        c = QHBoxLayout(self.ctrl)
        c.setContentsMargins(10, 6, 10, 8)
        self.bplay = QPushButton("Pause")
        self.bplay.setFixedWidth(90)
        self.bplay.clicked.connect(self.toggle_play)
        self.seek = QSlider(Qt.Horizontal)
        self.seek.sliderMoved.connect(self.player.setPosition)
        self.tlab = QLabel("0:00 / 0:00")
        self.tlab.setFixedWidth(120)
        self.vol = QSlider(Qt.Horizontal)
        self.vol.setFixedWidth(110)
        self.vol.setRange(0, 100)
        self.vol.setValue(80)
        self.vol.valueChanged.connect(lambda v: self.audio.setVolume(v / 100.0))
        for w in (self.bplay, self.seek, self.tlab, QLabel("Volume"), self.vol):
            c.addWidget(w)
        lay.addWidget(self.ctrl)

        self.info = QLabel()
        self.info.setStyleSheet("color:#8b8b93;padding:7px 12px;")
        lay.addWidget(self.info)
        self.setCentralWidget(centre)

        tb = QToolBar()
        tb.setMovable(False)
        self.addToolBar(tb)
        self.a_prev = QAction("Precedent", self); self.a_prev.setShortcut(Qt.Key_Left)
        self.a_next = QAction("Suivant", self); self.a_next.setShortcut(Qt.Key_Right)
        self.a_fav = QAction("Favori", self); self.a_fav.setShortcut("F")
        self.a_diapo = QAction("Diaporama", self); self.a_diapo.setShortcut("P")
        self.a_open = QAction("Ouvrir dans Windows", self)
        self.a_fold = QAction("Voir le dossier", self)
        self.a_full = QAction("Plein ecran (F11)", self)
        self.a_full.setShortcut(Qt.Key_F11)
        self.a_prev.triggered.connect(lambda: self.step(-1))
        self.a_next.triggered.connect(lambda: self.step(1))
        self.a_fav.triggered.connect(self.fav)
        self.a_diapo.triggered.connect(self.toggle_diapo)
        self.a_open.triggered.connect(lambda: open_external(self.it()["p"]))
        self.a_fold.triggered.connect(lambda: reveal(self.it()["p"]))
        self.a_full.triggered.connect(self.full)
        for a in (self.a_prev, self.a_next, self.a_diapo, self.a_fav,
                  self.a_open, self.a_fold, self.a_full):
            tb.addAction(a)
        tb.addWidget(QLabel("  Delai : "))
        self.spin = QSpinBox()
        self.spin.setRange(1, 60)
        self.spin.setValue(delai)
        self.spin.setSuffix(" s")
        self.spin.valueChanged.connect(
            lambda v: self.timer.setInterval(v * 1000))
        tb.addWidget(self.spin)
        esc = QAction(self)
        esc.setShortcut(Qt.Key_Escape)
        esc.triggered.connect(self.close)
        self.addAction(esc)

        self.timer = QTimer(self)
        self.timer.setInterval(delai * 1000)
        self.timer.timeout.connect(self.diapo_suivant)

        self.cur_pix = None
        self.show_item()
        if diaporama:
            self.toggle_diapo()
            self.showFullScreen()

    # ---- navigation ----
    def it(self):
        return self.model.item(self.row)

    def show_item(self):
        it = self.it()
        if not it:
            return
        self.player.stop()
        self.setWindowTitle("%s - %s" % (APP, it["n"]))
        self.a_fav.setText("Favori ✓" if it["p"] in self.model.favs
                           else "Favori")
        d = date_of(it)
        self.info.setText("%s     %s     %s%s     (%d / %d)" % (
            it["p"], human(it["s"]),
            time.strftime("%d/%m/%Y %H:%M", time.localtime(d)),
            "  prise de vue" if it.get("t") else "",
            self.row + 1, self.model.rowCount()))
        if it["k"] == "image":
            self.video.hide(); self.ctrl.hide(); self.pic.show()
            self.cur_pix = None
            self.pic.setPixmap(QPixmap())
            self.pic.setStyleSheet("background:#000;color:#9a9aa4;font-size:15px;")
            self.pic.setText("Chargement..." if not it.get("c")
                             else "Telechargement depuis votre espace en ligne...")
            self.loader = ImageLoader(it["p"])
            self.loader.loaded.connect(self.on_image)
            self.loader.start()
        else:
            self.pic.hide(); self.video.show(); self.ctrl.show()
            self.player.setSource(QUrl.fromLocalFile(it["p"]))
            self.player.play()

    @Slot(str, QImage)
    def on_image(self, path, img):
        it = self.it()
        if not it or path != it["p"]:
            return
        if img.isNull():
            self.cur_pix = None
            self.pic.setText("Impossible d'afficher ce format (%s).\n"
                             "Utilisez « Ouvrir dans Windows »." % it["e"])
            return
        self.cur_pix = QPixmap.fromImage(img)
        self.pic.setStyleSheet("background:#000;")
        self.rescale()

    def rescale(self):
        if self.cur_pix and not self.cur_pix.isNull():
            self.pic.setPixmap(self.cur_pix.scaled(
                self.pic.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.rescale()

    def step(self, d):
        n = self.row + d
        if 0 <= n < self.model.rowCount():
            self.row = n
            self.show_item()
            return True
        return False

    def fav(self):
        it = self.it()
        on = self.model.toggle_fav(it["p"])
        self.a_fav.setText("Favori ✓" if on else "Favori")

    def full(self):
        self.showNormal() if self.isFullScreen() else self.showFullScreen()

    # ---- diaporama ----
    def toggle_diapo(self):
        if self.timer.isActive():
            self.timer.stop()
            self.a_diapo.setText("Diaporama")
        else:
            self.timer.start()
            self.a_diapo.setText("Arreter le diaporama")

    def diapo_suivant(self):
        it = self.it()
        if it and it["k"] == "video" and \
                self.player.playbackState() == QMediaPlayer.PlayingState:
            return                      # on laisse la video finir
        if not self.step(1):
            self.row = 0                # on reboucle au debut
            self.show_item()

    def on_status(self, st):
        if st == QMediaPlayer.EndOfMedia and self.timer.isActive():
            self.diapo_suivant()

    # ---- lecteur video ----
    def toggle_play(self):
        if self.player.playbackState() == QMediaPlayer.PlayingState:
            self.player.pause()
        else:
            self.player.play()

    def on_state(self, st):
        self.bplay.setText("Pause" if st == QMediaPlayer.PlayingState
                           else "Lecture")

    def on_dur(self, d):
        self.seek.setRange(0, d)

    def on_pos(self, p):
        if not self.seek.isSliderDown():
            self.seek.setValue(p)
        self.tlab.setText("%s / %s" % (ms(p), ms(self.player.duration())))

    def on_media_error(self, *a):
        it = self.it()
        if it and it["k"] == "video":
            self.video.hide(); self.ctrl.hide(); self.pic.show()
            self.cur_pix = None
            self.pic.setStyleSheet("background:#000;color:#9a9aa4;font-size:15px;")
            self.pic.setText(
                "Windows n'a pas le codec pour lire ce fichier %s.\n\n"
                "Cliquez sur « Ouvrir dans Windows » pour le lire avec VLC." % it["e"])

    def closeEvent(self, e):
        self.timer.stop()
        self.player.stop()
        super().closeEvent(e)


# --------------------------------------------------------------------------
# Boites de dialogue
# --------------------------------------------------------------------------

class AboutDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("À propos de MediaHub")
        self.setMinimumWidth(380)
        v = QVBoxLayout(self)
        v.setContentsMargins(28, 24, 28, 22)
        v.setSpacing(14)
        logo = resource("logo.png")
        if logo:
            lab = QLabel(alignment=Qt.AlignCenter)
            lab.setPixmap(QPixmap(logo).scaled(112, 112, Qt.KeepAspectRatio,
                                               Qt.SmoothTransformation))
            v.addWidget(lab)
        t = QLabel("<div style='text-align:center;line-height:1.45;'>"
                   "<span style='font-size:16px;font-weight:600;color:#eef1f6;'>"
                   "MediaHub %s</span><br>"
                   "<span style='color:#8e96a8;'>Tous vos médias. Un seul endroit.</span>"
                   "<br><br>"
                   "<span style='color:#aeb6c8;'>Fonctionne entièrement hors ligne.<br>"
                   "Ne déplace, ne renomme et ne supprime jamais un fichier "
                   "sans votre accord.</span></div>" % VERSION)
        t.setWordWrap(True)
        v.addWidget(t)
        b = QPushButton("Fermer")
        b.setObjectName("accent")
        b.clicked.connect(self.accept)
        h = QHBoxLayout(); h.addStretch(1); h.addWidget(b); h.addStretch(1)
        v.addLayout(h)


class FoldersDialog(QDialog):
    def __init__(self, parent, cfg):
        super().__init__(parent)
        self.cfg = cfg
        self.setWindowTitle("Disques et dossiers a analyser")
        self.resize(660, 460)
        v = QVBoxLayout(self)
        v.addWidget(QLabel("MediaHub lit ces emplacements. "
                           "Il n'y ecrit jamais rien."))
        self.list = QListWidget()
        self.list.addItems(cfg["folders"])
        v.addWidget(self.list, 1)
        h = QHBoxLayout()
        for txt, fn in (("Ajouter un dossier...", self.add),
                        ("Retirer", self.rem),
                        ("Tous les disques", self.reset)):
            b = QPushButton(txt); b.clicked.connect(fn); h.addWidget(b)
        h.addStretch(1)
        v.addLayout(h)
        self.chk = QCheckBox("Inclure Program Files et AppData "
                             "(beaucoup d'images de logiciels)")
        self.chk.setChecked(cfg.get("include_programs", False))
        v.addWidget(self.chk)
        h2 = QHBoxLayout(); h2.addStretch(1)
        ok = QPushButton("Enregistrer"); ok.clicked.connect(self.accept)
        ca = QPushButton("Annuler"); ca.clicked.connect(self.reject)
        h2.addWidget(ok); h2.addWidget(ca)
        v.addLayout(h2)

    def add(self):
        d = QFileDialog.getExistingDirectory(self, "Dossier a analyser")
        if d:
            self.list.addItem(os.path.normpath(d))

    def rem(self):
        for i in self.list.selectedItems():
            self.list.takeItem(self.list.row(i))

    def reset(self):
        self.list.clear()
        self.list.addItems(all_drives())

    def result_cfg(self):
        self.cfg["folders"] = [self.list.item(i).text()
                               for i in range(self.list.count())]
        self.cfg["include_programs"] = self.chk.isChecked()
        return self.cfg


class DupDialog(QDialog):
    """Revue des doublons. Rien n'est efface sans clic explicite."""

    def __init__(self, parent, groups, model):
        super().__init__(parent)
        self.groups, self.model = groups, model
        self.setWindowTitle("Doublons trouves dans un meme dossier")
        self.resize(1080, 720)
        v = QVBoxLayout(self)
        gain = sum(i["s"] for g in groups for i in g["dups"])
        head = QLabel(
            "<b>%d groupe(s) de fichiers identiques</b>, %d fichier(s) en trop, "
            "<b>%s</b> recuperables.<br>Seuls les fichiers <b>strictement "
            "identiques et places dans le meme dossier</b> sont proposes. "
            "Les fichiers semblables ranges dans des dossiers differents ne "
            "sont jamais touches.<br>Les elements coches partiront dans la "
            "<b>corbeille Windows</b>. La ligne en blanc gras est conservee."
            % (len(groups), sum(len(g["dups"]) for g in groups), human(gain)))
        head.setWordWrap(True)
        v.addWidget(head)
        self.tree = QTreeWidget()
        self.tree.setColumnCount(4)
        self.tree.setHeaderLabels(["Fichier", "Taille", "Date", "Dossier"])
        self.tree.setIconSize(QSize(64, 64))
        self.tree.setColumnWidth(0, 420)
        self.tree.setColumnWidth(1, 90)
        self.tree.setColumnWidth(2, 130)
        self.tree.itemDoubleClicked.connect(
            lambda i, c: open_external(i.data(0, Qt.UserRole)["p"])
            if i.data(0, Qt.UserRole) else None)
        v.addWidget(self.tree, 1)
        self.lab = QLabel()

        for g in groups:
            top = QTreeWidgetItem(self.tree)
            top.setFirstColumnSpanned(True)
            top.setText(0, "%s   -   %d copies identiques (%s chacune)"
                        % (g["keep"]["d"], len(g["dups"]) + 1,
                           human(g["keep"]["s"])))
            top.setFlags(top.flags() & ~Qt.ItemIsUserCheckable)
            f = top.font(0); f.setBold(True); top.setFont(0, f)
            top.setForeground(0, QColor("#8b8b93"))
            k = QTreeWidgetItem(top)
            self.fill(k, g["keep"])
            k.setText(0, "CONSERVE     " + g["keep"]["n"])
            k.setFlags(k.flags() & ~Qt.ItemIsUserCheckable)
            kf = k.font(0); kf.setBold(True); k.setFont(0, kf)
            for c in range(4):
                k.setForeground(c, QColor("#ffffff"))
            for d in g["dups"]:
                c = QTreeWidgetItem(top)
                self.fill(c, d)
                c.setFlags(c.flags() | Qt.ItemIsUserCheckable)
                c.setCheckState(0, Qt.Checked)
            top.setExpanded(True)

        h = QHBoxLayout()
        b1 = QPushButton("Tout cocher"); b1.clicked.connect(lambda: self.check_all(True))
        b2 = QPushButton("Tout decocher"); b2.clicked.connect(lambda: self.check_all(False))
        h.addWidget(b1); h.addWidget(b2); h.addStretch(1); h.addWidget(self.lab)
        self.b_go = QPushButton("Envoyer a la corbeille")
        self.b_go.setObjectName("accent")
        self.b_go.clicked.connect(self.accept)
        b3 = QPushButton("Annuler"); b3.clicked.connect(self.reject)
        h.addWidget(self.b_go); h.addWidget(b3)
        v.addLayout(h)
        self.tree.itemChanged.connect(self.upd)
        self.upd()

    def fill(self, node, it):
        node.setText(0, it["n"])
        node.setText(1, human(it["s"]))
        node.setText(2, time.strftime("%d/%m/%Y %H:%M",
                                      time.localtime(date_of(it))))
        node.setText(3, it["d"])
        node.setData(0, Qt.UserRole, it)
        node.setToolTip(0, it["p"])
        pm = self.model.cache.get(it["p"])
        if pm is None:
            h = hashlib.md5(("%s|%s|%s" % (it["p"], it["m"], it["s"]))
                            .encode("utf-8", "ignore")).hexdigest()
            cf = os.path.join(THUMB_DIR, h + ".jpg")
            if os.path.isfile(cf):
                pm = QPixmap(cf)
        if pm is not None and not pm.isNull():
            node.setIcon(0, QIcon(pm))

    def check_all(self, on):
        for i in range(self.tree.topLevelItemCount()):
            top = self.tree.topLevelItem(i)
            for j in range(top.childCount()):
                c = top.child(j)
                if c.flags() & Qt.ItemIsUserCheckable:
                    c.setCheckState(0, Qt.Checked if on else Qt.Unchecked)

    def checked(self):
        out = []
        for i in range(self.tree.topLevelItemCount()):
            top = self.tree.topLevelItem(i)
            for j in range(top.childCount()):
                c = top.child(j)
                if (c.flags() & Qt.ItemIsUserCheckable) and \
                        c.checkState(0) == Qt.Checked:
                    out.append(c.data(0, Qt.UserRole))
        return out

    def upd(self, *a):
        sel = self.checked()
        self.lab.setText("  %d fichier(s) coche(s) - %s liberes   "
                         % (len(sel), human(sum(i["s"] for i in sel))))
        self.b_go.setEnabled(bool(sel))


class OrganizationDialog(QDialog):
    """Propose le rangement par categories avant visualisation ou deplacement."""

    def __init__(self, parent, items, default_dest=""):
        super().__init__(parent)
        self.items = items
        self.setWindowTitle("Proposition de rangement automatique")
        self.resize(860, 620)

        v = QVBoxLayout(self)
        v.setContentsMargins(18, 16, 18, 16)
        v.setSpacing(12)

        title = QLabel("Comment MediaHub propose de ranger vos éléments")
        title.setStyleSheet("font-size:16px;font-weight:700;color:#eef1f6;")
        v.addWidget(title)

        info = QLabel(
            "Les <b>logiciels et jeux</b> (icônes, ressources, code) sont "
            "automatiquement <b>préservés sur place</b> pour ne rien casser. "
            "Les projets <b>littéraires / romans</b> (textes + images associées) "
            "restent groupés par dossier complet.")
        info.setWordWrap(True)
        info.setStyleSheet("color:#9aa2b4;")
        v.addWidget(info)

        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(
            ["Catégorie / Dossiers détectés", "Éléments", "Taille", "Action proposée"])
        self.tree.setColumnWidth(0, 350)
        self.tree.setColumnWidth(1, 90)
        self.tree.setColumnWidth(2, 95)
        v.addWidget(self.tree, 1)

        by_cat = {c: [] for c in CAT_ORDER}
        for it in items:
            c = it.get("cat", "misc")
            by_cat.setdefault(c, []).append(it)

        self.cat_nodes = {}
        for cat in CAT_ORDER:
            lst = by_cat.get(cat, [])
            if not lst:
                continue
            label, color = CAT_INFO[cat]
            tot = sum(i["s"] for i in lst)
            node = QTreeWidgetItem([
                label,
                f"{len(lst):,}".replace(",", " "),
                human(tot),
                "Préservé sur place (verrouillé)" if cat == "software"
                else ("Unité complète par dossier" if cat == "literary"
                      else "Classer par catégorie / année"),
            ])
            node.setData(0, Qt.UserRole, cat)
            node.setForeground(0, QColor("#e6e8eb" if cat != "software" else "#9aa0a6"))
            f_n = node.font(0); f_n.setBold(True); node.setFont(0, f_n)
            if cat == "software":
                node.setCheckState(0, Qt.Unchecked)
                node.setFlags(node.flags() & ~Qt.ItemIsUserCheckable)
            else:
                node.setCheckState(0, Qt.Checked)

            # Apercu des sous-groupes (dossiers litteraires / logiciels / principaux)
            by_unit = {}
            for it in lst:
                u = it.get("unit") or it["d"]
                by_unit.setdefault(u, []).append(it)
            top_units = sorted(by_unit.items(), key=lambda kv: -len(kv[1]))[:12]
            for u, ulst in top_units:
                uname = os.path.basename(u.rstrip("\\/")) or u
                sub_action = (
                    "Protégé (ne pas déplacer)" if cat == "software"
                    else ("Dossier littéraire complet" if cat == "literary"
                          else uname))
                sub = QTreeWidgetItem([
                    u,
                    str(len(ulst)),
                    human(sum(x["s"] for x in ulst)),
                    sub_action,
                ])
                sub.setForeground(0, QColor("#8e96a8"))
                node.addChild(sub)
            if len(by_unit) > 12:
                more = QTreeWidgetItem([
                    f"... et {len(by_unit) - 12} autre(s) dossier(s)", "", "", ""])
                more.setForeground(0, QColor("#6e7688"))
                node.addChild(more)

            self.tree.addTopLevelItem(node)
            self.cat_nodes[cat] = node
            if cat in ("literary", "software"):
                node.setExpanded(True)

        # Mode d'application
        box = QFrame()
        box.setObjectName("sideCard")
        bl = QVBoxLayout(box)
        bl.setContentsMargins(12, 10, 12, 10)
        bl.setSpacing(8)

        mlab = QLabel("Mode d'application :")
        mlab.setStyleSheet("font-weight:600;color:#eef1f6;")
        bl.addWidget(mlab)

        self.mode = QComboBox()
        self.mode.addItems([
            "Visualiser par catégories dans MediaHub (ne touche pas aux fichiers)",
            "Copier les catégories cochées vers un dossier rangé (originaux intacts)",
            "Déplacer en sécurité vers un dossier rangé (logiciels préservés)",
        ])
        self.mode.currentIndexChanged.connect(self._upd_mode)
        bl.addWidget(self.mode)

        dh = QHBoxLayout()
        dh.addWidget(QLabel("Dossier cible :"))
        self.dest = QLineEdit(default_dest)
        self.dest.setPlaceholderText("Ex : D:\\MediaHub Rangé")
        dh.addWidget(self.dest, 1)
        self.b_browse = QPushButton("Parcourir...")
        self.b_browse.clicked.connect(self._pick_dest)
        dh.addWidget(self.b_browse)
        bl.addLayout(dh)
        v.addWidget(box)

        btns = QHBoxLayout()
        btns.addStretch(1)
        b_no = QPushButton("Refuser (garder tel quel)")
        b_no.clicked.connect(self.reject)
        self.b_ok = QPushButton("Accepter la proposition")
        self.b_ok.setObjectName("accent")
        self.b_ok.clicked.connect(self._accept)
        btns.addWidget(b_no)
        btns.addWidget(self.b_ok)
        v.addLayout(btns)
        self._upd_mode()

    def _upd_mode(self):
        need_dest = self.mode.currentIndex() > 0
        self.dest.setEnabled(need_dest)
        self.b_browse.setEnabled(need_dest)

    def _pick_dest(self):
        d = QFileDialog.getExistingDirectory(self, "Dossier de rangement")
        if d:
            self.dest.setText(os.path.normpath(d))

    def _accept(self):
        if self.mode.currentIndex() > 0 and not self.dest.text().strip():
            self._pick_dest()
            if not self.dest.text().strip():
                return
        self.accept()

    def selected_categories(self):
        return {
            cat for cat, node in self.cat_nodes.items()
            if cat != "software" and node.checkState(0) == Qt.Checked
        }

    def chosen_mode(self):
        return self.mode.currentIndex()

    def target_dir(self):
        return self.dest.text().strip().strip('"')


class FiltersDialog(QDialog):
    """Boite de dialogue sobre pour les filtres d'affichage secondaires."""

    def __init__(self, parent):
        super().__init__(parent)
        self.p = parent
        self.setWindowTitle("Filtres d'affichage")
        self.setMinimumWidth(420)
        v = QVBoxLayout(self)
        v.setContentsMargins(18, 16, 18, 16)
        v.setSpacing(10)

        v.addWidget(QLabel("Taille minimale des images :"))
        self.mini = QComboBox()
        for i in range(parent.mini.count()):
            self.mini.addItem(parent.mini.itemText(i), parent.mini.itemData(i))
        self.mini.setCurrentIndex(parent.mini.currentIndex())
        v.addWidget(self.mini)

        self.chk_junk = QCheckBox("Masquer les images de logiciels et de jeux")
        self.chk_junk.setChecked(parent.chk_junk.isChecked())
        v.addWidget(self.chk_junk)

        self.chk_uniq = QCheckBox("Masquer les copies (même nom, même taille)")
        self.chk_uniq.setChecked(parent.chk_uniq.isChecked())
        v.addWidget(self.chk_uniq)

        self.chk_dir = QCheckBox("Afficher le dossier sous le nom")
        self.chk_dir.setChecked(parent.chk_dir.isChecked())
        v.addWidget(self.chk_dir)

        self.chk_cloud = QCheckBox("Aperçus des fichiers en ligne (Drive, OneDrive...)")
        self.chk_cloud.setChecked(parent.chk_cloud.isChecked())
        v.addWidget(self.chk_cloud)

        h_pre = QHBoxLayout()
        b_ph = QPushButton("Photos personnelles uniquement")
        b_ph.clicked.connect(self._preset_photos)
        b_excl = QPushButton("Dossiers masqués...")
        b_excl.clicked.connect(parent.edit_excluded)
        h_pre.addWidget(b_ph)
        h_pre.addWidget(b_excl)
        v.addLayout(h_pre)

        h_btn = QHBoxLayout()
        b_rst = QPushButton("Réinitialiser")
        b_rst.clicked.connect(self._reset)
        h_btn.addWidget(b_rst)
        h_btn.addStretch(1)
        b_ok = QPushButton("Appliquer")
        b_ok.setObjectName("accent")
        b_ok.clicked.connect(self.accept)
        b_ca = QPushButton("Annuler")
        b_ca.clicked.connect(self.reject)
        h_btn.addWidget(b_ca)
        h_btn.addWidget(b_ok)
        v.addLayout(h_btn)

    def _preset_photos(self):
        for i in range(self.mini.count()):
            if self.mini.itemData(i) == 500 * 1024:
                self.mini.setCurrentIndex(i)
                break
        self.chk_junk.setChecked(True)
        self.chk_uniq.setChecked(True)
        self.p.b_all.setChecked(False); self.p.b_vid.setChecked(False)
        self.p.b_img.setChecked(True); self.p.b_fav.setChecked(False)

    def _reset(self):
        self.mini.setCurrentIndex(0)
        self.chk_junk.setChecked(False)
        self.chk_uniq.setChecked(False)
        self.chk_dir.setChecked(True)
        self.p.reset_filters()
        self.reject()


# --------------------------------------------------------------------------
# Fenetre principale
# --------------------------------------------------------------------------

STYLE = """
QMainWindow, QDialog { background:#18191b; }
QWidget { color:#e6e8eb; font-family:"Segoe UI"; font-size:13px; }
QToolBar { background:#1f2023; border:0; border-bottom:1px solid #2d3036;
           padding:8px 12px; spacing:6px; }
QLineEdit, QComboBox, QListWidget, QTreeWidget, QSpinBox {
    background:#24262a; border:1px solid #34373e; border-radius:6px;
    padding:5px 9px; selection-background-color:#323b48; }
QLineEdit:focus, QComboBox:focus { border-color:#4c7aaf; }
QComboBox::drop-down { border:0; width:20px; }
QPushButton, QToolButton {
    background:#26282d; border:1px solid #35383f; border-radius:6px;
    padding:5px 12px; color:#e2e4e8; font-weight:500; }
QToolButton::menu-indicator { image:none; width:0; }
QPushButton:hover, QToolButton:hover { background:#2e3137; border-color:#444852; }
QPushButton:pressed, QToolButton:pressed { background:#202226; }
QPushButton:checked { background:#2d3b4d; border-color:#4c7aaf; color:#ffffff; }
QPushButton:disabled { color:#6c717a; border-color:#2a2d33; background:#1f2023; }
QPushButton#accent {
    background:#366699; border:1px solid #366699; color:#ffffff; font-weight:600; }
QPushButton#accent:hover { background:#4277b0; border-color:#4277b0; }
QPushButton#accent:pressed { background:#2c5580; border-color:#2c5580; }
QPushButton#accent:disabled {
    background:#282a2e; border-color:#282a2e; color:#6c717a; }
QPushButton#subtle {
    background:transparent; border:1px solid transparent;
    color:#9aa0a6; padding:4px 8px; border-radius:5px; font-weight:500; }
QPushButton#subtle:hover { background:#282a2e; color:#e6e8eb; }
QFrame#seg {
    background:#222428; border:1px solid #32353c; border-radius:6px; }
QFrame#seg QPushButton {
    background:transparent; border:0; border-radius:4px;
    padding:4px 10px; color:#9aa0a6; font-weight:500; }
QFrame#seg QPushButton:hover { color:#e6e8eb; background:#2b2e33; }
QFrame#seg QPushButton:checked {
    background:#366699; color:#ffffff; font-weight:600; }
QFrame#sideCard {
    background:#1f2023; border:1px solid #2d3036; border-radius:8px; }
QWidget#sidePane { background:#1b1c1f; }
QWidget#bottomBar { background:#1f2023; border-top:1px solid #2d3036; }
QLabel#sectionTitle {
    color:#8b9099; font-size:11px; font-weight:600; letter-spacing:0.5px; }
QListView { background:#18191b; border:0; outline:0; padding:8px; }
QTreeWidget { background:transparent; border:0; padding:2px; }
QTreeView::item { padding:4px 4px; border-radius:4px; }
QTreeView::item:hover { background:#25272b; }
QTreeView::item:selected { background:#2c3542; color:#ffffff; }
QHeaderView::section {
    background:#1b1c1f; color:#8b9099; border:0;
    border-bottom:1px solid #2d3036; padding:5px 6px; font-size:12px; }
QProgressBar {
    background:#222428; border:0; border-top:1px solid #2d3036;
    height:5px; text-align:center; color:transparent; }
QProgressBar::chunk { background:#4c7aaf; }
QStatusBar { background:#1b1c1f; border-top:1px solid #2d3036; padding:2px 10px; }
QStatusBar, QLabel#status { color:#8b9099; font-size:12px; }
QCheckBox { padding:3px 2px; spacing:7px; color:#d4d7dc; }
QCheckBox::indicator {
    width:15px; height:15px; border-radius:3px;
    border:1px solid #454952; background:#24262a; }
QCheckBox::indicator:checked {
    background:#366699; border-color:#366699; }
QSplitter::handle { background:#2d3036; width:1px; }
QSlider::groove:horizontal { height:4px; background:#32353c; border-radius:2px; }
QSlider::sub-page:horizontal { background:#4c7aaf; border-radius:2px; }
QSlider::handle:horizontal {
    background:#d4d7dc; width:12px; height:12px; margin:-4px 0; border-radius:6px; }
QMenu {
    background:#24262a; border:1px solid #35383f; border-radius:6px; padding:4px; }
QMenu::item { padding:6px 18px; border-radius:4px; }
QMenu::item:selected { background:#323b48; color:#ffffff; }
QMenu::separator { height:1px; background:#32353c; margin:4px 6px; }
QScrollBar:vertical { background:transparent; width:10px; margin:2px; }
QScrollBar::handle:vertical { background:#35383f; border-radius:5px; min-height:32px; }
QScrollBar::handle:vertical:hover { background:#464a54; }
QScrollBar::add-line, QScrollBar::sub-line { height:0; }
QToolTip {
    background:#24262a; color:#e6e8eb; border:1px solid #35383f;
    border-radius:5px; padding:5px 8px; }
"""


class Main(QMainWindow):
    def __init__(self):
        super().__init__()
        self.cfg = get_config()
        self.items = []
        self.scanner = self.copier = self.mover = self.dupscan = self.exif = None
        self.folder_filter = ""
        self.date_filter = None
        self.cat_filter = ""
        self._sorted = {}
        self.drive_tags = {}
        self.folder_stats = {}
        self.junk_dirs = set()
        self.folder_counts = {}
        self.excluded = [os.path.normcase(x) for x in self.cfg.get("excluded", [])]
        self.setWindowTitle("%s %s" % (APP, VERSION))
        self.resize(1320, 840)
        self.model = MediaModel()
        self.model.load_cloud = bool(self.cfg.get("load_cloud", False))

        # ---------------- barre d'outils simple et sobre ----------------
        tb = QToolBar()
        tb.setMovable(False)
        self.addToolBar(tb)

        self.search = QLineEdit()
        self.search.setPlaceholderText("Rechercher...")
        self.search.setClearButtonEnabled(True)
        self.search.setMinimumWidth(190)
        self.search.setMaximumWidth(260)
        self.search.textChanged.connect(self.delayed_filter)
        tb.addWidget(self.search)

        seg = QFrame()
        seg.setObjectName("seg")
        segl = QHBoxLayout(seg)
        segl.setContentsMargins(2, 2, 2, 2)
        segl.setSpacing(2)
        self.b_all = QPushButton("Tout")
        self.b_img = QPushButton("Images")
        self.b_vid = QPushButton("Vidéos")
        self.b_fav = QPushButton("Favoris")
        for b in (self.b_all, self.b_img, self.b_vid, self.b_fav):
            b.setCheckable(True)
            b.clicked.connect(self.on_filter_click)
            segl.addWidget(b)
        self.b_all.setChecked(True)
        tb.addWidget(seg)

        self.sort = QComboBox()
        self.sort.setToolTip("Ordre d'affichage")
        self.sort.addItems(["Plus récents", "Plus anciens", "Nom (A-Z)",
                            "Plus gros", "Plus petits", "Dossier",
                            "Date de prise de vue"])
        self.sort.currentIndexChanged.connect(self.on_sort)
        tb.addWidget(self.sort)

        spacer = QWidget()
        spacer.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        tb.addWidget(spacer)

        b_org = QPushButton("Organiser...")
        b_org.setToolTip("Proposer un classement automatique par catégories")
        b_org.clicked.connect(self.propose_organization)
        tb.addWidget(b_org)

        tools_menu = QMenu(self)
        act_flt = tools_menu.addAction("Filtres d'affichage...")
        act_flt.triggered.connect(self.open_filters)
        act_folders = tools_menu.addAction("Dossiers à analyser...")
        act_folders.triggered.connect(self.edit_folders)
        tools_menu.addSeparator()
        act_diapo = tools_menu.addAction("Diaporama (F5)")
        act_diapo.triggered.connect(self.start_diapo)
        self.b_dup = tools_menu.addAction("Chercher les doublons")
        self.b_dup.triggered.connect(self.start_dups)
        self.b_exif = tools_menu.addAction("Lire les dates de prise de vue")
        self.b_exif.triggered.connect(self.start_exif)
        act_undo = tools_menu.addAction("Annuler le dernier déplacement")
        act_undo.triggered.connect(self.undo_last_move)
        tools_menu.addSeparator()
        act_about = tools_menu.addAction("À propos de MediaHub")
        act_about.triggered.connect(lambda: AboutDialog(self).exec())

        b_tools = QToolButton()
        b_tools.setText("Menu ▾")
        b_tools.setPopupMode(QToolButton.InstantPopup)
        b_tools.setMenu(tools_menu)
        tb.addWidget(b_tools)

        self.b_scan = QPushButton("Analyser")
        self.b_scan.setObjectName("accent")
        self.b_scan.setToolTip("Analyser mes disques et dossiers")
        self.b_scan.clicked.connect(self.start_scan)
        tb.addWidget(self.b_scan)

        # ---------------- galerie + etat d'accueil ----------------
        self.view = QListView()
        self.view.setModel(self.model)
        self.view.setViewMode(QListView.IconMode)
        self.view.setResizeMode(QListView.Adjust)
        self.view.setMovement(QListView.Static)
        self.view.setUniformItemSizes(True)
        self.view.setWordWrap(True)
        self.view.setSpacing(8)
        self.view.setIconSize(QSize(THUMB, THUMB))
        self.view.setGridSize(QSize(THUMB + 28, THUMB + 62))
        self.view.setTextElideMode(Qt.ElideNone)
        self.view.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.view.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.view.setContextMenuPolicy(Qt.CustomContextMenu)
        self.view.customContextMenuRequested.connect(self.menu)
        self.view.doubleClicked.connect(self.open_viewer)
        self.view.setItemDelegate(TileDelegate(self.view, self.model))
        self.view.setMouseTracking(True)
        self.view.selectionModel().selectionChanged.connect(self.upd_sel)

        welcome = QWidget()
        wlay = QVBoxLayout(welcome)
        wlay.setAlignment(Qt.AlignCenter)
        wlay.setSpacing(12)
        wlay.setContentsMargins(40, 40, 40, 40)
        logo = resource("logo.png")
        if logo:
            wlogo = QLabel(alignment=Qt.AlignCenter)
            wlogo.setPixmap(QPixmap(logo).scaled(80, 80, Qt.KeepAspectRatio,
                                                 Qt.SmoothTransformation))
            wlay.addWidget(wlogo, 0, Qt.AlignHCenter)
        wtitle = QLabel("MediaHub", alignment=Qt.AlignCenter)
        wtitle.setStyleSheet("font-size:18px;font-weight:600;color:#e6e8eb;")
        wlay.addWidget(wtitle, 0, Qt.AlignHCenter)
        wsub = QLabel(
            "<div style='line-height:145%;'>"
            "Retrouvez vos médias sans rien déplacer ni supprimer sans votre accord.<br>"
            "Cliquez sur « Analyser » pour commencer."
            "</div>",
            alignment=Qt.AlignCenter)
        wsub.setWordWrap(True)
        wsub.setFixedWidth(480)
        wsub.setStyleSheet("color:#9aa0a6;font-size:13px;")
        wlay.addWidget(wsub, 0, Qt.AlignHCenter)
        wbtns = QHBoxLayout()
        wbtns.setSpacing(8)
        wbtns.addStretch(1)
        wb_scan = QPushButton("Analyser mes disques")
        wb_scan.setObjectName("accent")
        wb_scan.clicked.connect(self.start_scan)
        wb_fold = QPushButton("Dossiers...")
        wb_fold.clicked.connect(self.edit_folders)
        wbtns.addWidget(wb_scan)
        wbtns.addWidget(wb_fold)
        wbtns.addStretch(1)
        wlay.addLayout(wbtns)

        self.stack = QStackedWidget()
        self.stack.addWidget(self.view)
        self.stack.addWidget(welcome)

        # ---------------- barre du bas ----------------
        bas = QWidget()
        bas.setObjectName("bottomBar")
        b = QHBoxLayout(bas)
        b.setContentsMargins(12, 8, 12, 8)
        b.setSpacing(8)
        self.sel_lab = QLabel("0 sélectionné")
        self.sel_lab.setStyleSheet("color:#9aa0a6;")
        self.sel_lab.setMinimumWidth(115)
        b.addWidget(self.sel_lab)
        bsa = QPushButton("Tout"); bsa.setObjectName("subtle")
        bsa.clicked.connect(self.view.selectAll)
        bsn = QPushButton("Aucun"); bsn.setObjectName("subtle")
        bsn.clicked.connect(self.view.clearSelection)
        b.addWidget(bsa); b.addWidget(bsn)
        clab = QLabel("Destination :")
        clab.setStyleSheet("color:#9aa0a6;margin-left:6px;")
        b.addWidget(clab)
        self.dest = QLineEdit(self.cfg.get("dest", ""))
        self.dest.setPlaceholderText("D:\\Mes médias")
        b.addWidget(self.dest, 1)
        bb = QPushButton("Parcourir..."); bb.clicked.connect(self.pick_dest)
        b.addWidget(bb)
        self.b_move = QPushButton("Déplacer")
        self.b_move.setToolTip(
            "Déplace la sélection en sécurité (logiciels protégés, "
            "dossiers littéraires groupés).")
        self.b_move.clicked.connect(self.do_move)
        b.addWidget(self.b_move)
        self.b_copy = QPushButton("Copier")
        self.b_copy.setObjectName("accent")
        self.b_copy.clicked.connect(self.do_copy)
        b.addWidget(self.b_copy)

        wrap = QWidget()
        wl = QVBoxLayout(wrap)
        wl.setContentsMargins(0, 0, 0, 0)
        wl.setSpacing(0)
        wl.addWidget(bas)
        self.progress = QProgressBar()
        self.progress.setVisible(False)
        wl.addWidget(self.progress)

        cw = QWidget()
        cl = QVBoxLayout(cw)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(0)
        cl.addWidget(self.stack, 1)
        cl.addWidget(wrap)

        # ---------------- panneau lateral epure (navigation uniquement) ----------------
        side = QWidget()
        side.setObjectName("sidePane")
        sl = QVBoxLayout(side)
        sl.setContentsMargins(10, 10, 10, 10)
        sl.setSpacing(8)

        sh = QHBoxLayout()
        sh.setContentsMargins(2, 0, 0, 0)
        slab = QLabel("NAVIGATION")
        slab.setObjectName("sectionTitle")
        sh.addWidget(slab)
        sh.addStretch(1)
        self.b_alldisk = QPushButton("Tout afficher")
        self.b_alldisk.setObjectName("subtle")
        self.b_alldisk.clicked.connect(self.clear_place_filter)
        sh.addWidget(self.b_alldisk)
        sl.addLayout(sh)

        self.vue = QComboBox()
        self.vue.addItems(["Disques et dossiers", "Année et mois", "Catégories"])
        self.vue.currentIndexChanged.connect(self.build_tree)
        sl.addWidget(self.vue)

        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Emplacement", "Fichiers"])
        self.tree.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.tree.setColumnWidth(0, 175)
        self.tree.setColumnWidth(1, 70)
        self.tree.itemClicked.connect(self.on_tree_click)
        self.tree.itemExpanded.connect(self.on_tree_expand)
        sl.addWidget(self.tree, 1)

        b_filters = QPushButton("Filtres d'affichage...")
        b_filters.clicked.connect(self.open_filters)
        sl.addWidget(b_filters)

        # Widgets d'etat internes (pilotes via FiltersDialog)
        self.mini = QComboBox()
        for lab, val in [("Toutes tailles", 0), ("50 Ko", 50),
                         ("200 Ko", 200), ("500 Ko (photos)", 500), ("2 Mo", 2048)]:
            self.mini.addItem(lab, val * 1024)
        self.mini.setCurrentIndex(int(self.cfg.get("mini_idx", 0)))
        self.chk_junk = QCheckBox()
        self.chk_junk.setChecked(bool(self.cfg.get("hide_junk", False)))
        self.chk_uniq = QCheckBox()
        self.chk_uniq.setChecked(bool(self.cfg.get("hide_copies", False)))
        self.chk_dir = QCheckBox()
        self.chk_dir.setChecked(True)
        self.chk_cloud = QCheckBox()
        self.chk_cloud.setChecked(bool(self.cfg.get("load_cloud", False)))
        self.b_excl = QPushButton()

        split = QSplitter(Qt.Horizontal)
        split.addWidget(side)
        split.addWidget(cw)
        split.setStretchFactor(0, 0)
        split.setStretchFactor(1, 1)
        split.setSizes([280, 1040])
        self.setCentralWidget(split)

        self.status = QLabel("Prêt.")
        self.status.setObjectName("status")
        self.statusBar().addWidget(self.status, 1)
        zlab = QLabel("Taille ")
        zlab.setStyleSheet("color:#8b9099;font-size:12px;")
        self.statusBar().addPermanentWidget(zlab)
        self.zoom = QSlider(Qt.Horizontal)
        self.zoom.setFixedWidth(96)
        self.zoom.setRange(90, 260)
        self.zoom.setValue(THUMB)
        self.zoom.valueChanged.connect(self.set_zoom)
        self.statusBar().addPermanentWidget(self.zoom)

        self.timer = QTimer(self); self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.apply_filter)
        self.pump = QTimer(self); self.pump.setInterval(90)
        self.pump.timeout.connect(self.pump_thumbs)
        self.pump.start()
        act = QAction(self); act.setShortcut(Qt.Key_F5)
        act.triggered.connect(self.start_diapo)
        self.addAction(act)

        data = jload(INDEX_FILE, None)
        if data and data.get("items"):
            self.items = data["items"]
            self.migrate()
            self.build_tree()
            self.apply_filter()
            self.set_status("Index chargé : %s fichiers."
                            % f"{len(self.items):,}".replace(",", " "))
        else:
            self.stack.setCurrentIndex(1)
            self.set_status("Prêt.")

    def open_filters(self):
        d = FiltersDialog(self)
        if d.exec():
            self.mini.setCurrentIndex(d.mini.currentIndex())
            self.chk_junk.setChecked(d.chk_junk.isChecked())
            self.chk_uniq.setChecked(d.chk_uniq.isChecked())
            if self.chk_dir.isChecked() != d.chk_dir.isChecked():
                self.chk_dir.setChecked(d.chk_dir.isChecked())
                self.toggle_folder_label(d.chk_dir.isChecked())
            if self.chk_cloud.isChecked() != d.chk_cloud.isChecked():
                self.chk_cloud.setChecked(d.chk_cloud.isChecked())
                self.toggle_cloud(d.chk_cloud.isChecked())
            self.save_and_filter()

    # ------------------------------------------------ filtres et tri
    def migrate(self):
        need_cls = False
        for it in self.items:
            it.setdefault("dn", os.path.normcase(it["d"]))
            it.setdefault("c", 0)
            if "cat" not in it:
                need_cls = True
        if need_cls and self.items:
            classify_items(self.items)

    def on_sort(self):
        self._sorted = {}
        if self.sort.currentIndex() == 6 and not any(i.get("t")
                                                     for i in self.items):
            self.propose_exif()
        self.apply_filter()

    def sorted_items(self):
        k = self.sort.currentIndex()
        if k in self._sorted:
            return self._sorted[k]
        base = self.items
        if k == 0:
            r = sorted(base, key=lambda x: -x["m"])
        elif k == 1:
            r = sorted(base, key=lambda x: x["m"])
        elif k == 2:
            r = sorted(base, key=lambda x: x["n"].lower())
        elif k == 3:
            r = sorted(base, key=lambda x: -x["s"])
        elif k == 4:
            r = sorted(base, key=lambda x: x["s"])
        elif k == 5:
            r = sorted(base, key=lambda x: (x["dn"], x["n"].lower()))
        else:
            r = sorted(base, key=lambda x: -date_of(x))
        self._sorted = {k: r}
        return r

    def delayed_filter(self):
        self.timer.start(220)

    def on_filter_click(self):
        s = self.sender()
        for b in (self.b_all, self.b_img, self.b_vid):
            b.setChecked(b is s)
        if s is self.b_fav:
            if not any(b.isChecked() for b in (self.b_all, self.b_img, self.b_vid)):
                self.b_all.setChecked(True)
        else:
            self.b_fav.setChecked(False)
        self.apply_filter()

    def apply_filter(self):
        term = self.search.text().strip().lower()
        res = self.sorted_items()
        if self.folder_filter:
            f = self.folder_filter
            res = [i for i in res if i["dn"].startswith(f)]
        if self.date_filter:
            an, mo = self.date_filter
            def bon(i):
                t = time.localtime(date_of(i))
                return t.tm_year == an and (mo is None or t.tm_mon == mo)
            res = [i for i in res if bon(i)]
        if self.cat_filter:
            res = [i for i in res if i.get("cat") == self.cat_filter]
        avant = len(res)
        mini = self.mini.currentData() or 0
        if mini:
            res = [i for i in res if i["s"] >= mini or i["k"] == "video"]
        if self.chk_junk.isChecked():
            res = [i for i in res if i["dn"] not in self.junk_dirs]
        if self.excluded:
            res = [i for i in res
                   if not any(i["dn"].startswith(x) for x in self.excluded)]
        caches = avant - len(res)
        if self.b_img.isChecked():
            res = [i for i in res if i["k"] == "image"]
        elif self.b_vid.isChecked():
            res = [i for i in res if i["k"] == "video"]
        if self.b_fav.isChecked():
            favs = self.model.favs
            res = [i for i in res if i["p"] in favs]
        if term:
            mots = [w for w in re.split(r"\s+", term) if w]
            res = [i for i in res
                   if all(w in i["n"].lower() or w in i["dn"] for w in mots)]
        if self.chk_uniq.isChecked():
            n0 = len(res)
            vus, uniq = set(), []
            for i in res:
                cle = (i["n"].lower(), i["s"])
                if cle not in vus:
                    vus.add(cle)
                    uniq.append(i)
            res = uniq
            caches += n0 - len(res)
        self.model.set_rows(res)
        self.stack.setCurrentIndex(0 if self.items else 1)
        self.upd_sel()
        img = sum(1 for i in res if i["k"] == "image")
        sup = ""
        if caches > 0:
            sup += "   -  %s masque(s) par les filtres" % \
                   f"{caches:,}".replace(",", " ")
        if self.folder_filter:
            sup += "   [ %s ]" % self.folder_filter
        if self.date_filter:
            an, mo = self.date_filter
            sup += "   [ %s%d ]" % (MOIS[mo] + " " if mo else "", an)
        self.set_status("%s fichier(s) affiche(s)  -  %s images, %s videos  -  "
                        "%s au total%s"
                        % (f"{len(res):,}".replace(",", " "),
                           f"{img:,}".replace(",", " "),
                           f"{len(res) - img:,}".replace(",", " "),
                           f"{len(self.items):,}".replace(",", " "), sup))

    def set_status(self, t):
        self.status.setText(t)

    def set_zoom(self, v):
        self.view.setIconSize(QSize(v, v))
        self.view.setGridSize(QSize(v + 26, v + (60 if self.model.show_folder
                                                 else 44)))

    def toggle_folder_label(self, on):
        self.model.show_folder = bool(on)
        self.set_zoom(self.zoom.value())
        self.apply_filter()

    def save_and_filter(self, *a):
        self.cfg["mini_idx"] = self.mini.currentIndex()
        self.cfg["hide_junk"] = self.chk_junk.isChecked()
        self.cfg["hide_copies"] = self.chk_uniq.isChecked()
        jsave(CONFIG_FILE, self.cfg)
        self.apply_filter()

    def preset_photos(self):
        self.b_all.setChecked(False); self.b_vid.setChecked(False)
        self.b_img.setChecked(True); self.b_fav.setChecked(False)
        for i in range(self.mini.count()):
            if self.mini.itemData(i) == 500 * 1024:
                self.mini.setCurrentIndex(i)
                break
        self.chk_junk.setChecked(True)
        self.chk_uniq.setChecked(True)
        self.save_and_filter()
        QMessageBox.information(
            self, APP,
            "Filtre applique :\n  - images uniquement, de plus de 500 Ko\n"
            "  - dossiers de logiciels et de jeux ecartes\n"
            "  - une seule copie de chaque image\n\n"
            "Un appareil photo produit des fichiers de 1 a 10 Mo ; les images "
            "d'habillage de logiciels font quelques dizaines de Ko.")

    def reset_filters(self):
        self.search.clear()
        self.b_all.setChecked(True)
        for b in (self.b_img, self.b_vid, self.b_fav):
            b.setChecked(False)
        self.mini.setCurrentIndex(0)
        self.chk_junk.setChecked(False)
        self.chk_uniq.setChecked(False)
        self.clear_place_filter()
        self.save_and_filter()

    def toggle_cloud(self, on):
        self.model.load_cloud = bool(on)
        self.model.ph.clear()
        self.cfg["load_cloud"] = bool(on)
        jsave(CONFIG_FILE, self.cfg)
        if on:
            QMessageBox.information(
                self, APP,
                "Les apercus des fichiers en ligne seront telecharges au fur "
                "et a mesure de l'affichage. C'est lent et cela consomme de "
                "la bande passante.")
        self.apply_filter()

    # ------------------------------------------------ panneau lateral
    def compute_folder_stats(self):
        st = {}
        for it in self.items:
            if it["k"] != "image":
                continue
            c = st.get(it["dn"])
            if c is None:
                c = st[it["dn"]] = [0, 0]
            c[0] += 1
            if it["s"] < 150 * 1024:
                c[1] += 1
        self.folder_stats = st
        self.junk_dirs = set()
        for d, (n, petits) in st.items():
            if JUNK_RE.search(d) or (n >= 40 and petits >= 0.85 * n):
                self.junk_dirs.add(d)

    def drive_of(self, dn):
        dr = os.path.splitdrive(dn)[0]
        return (dr + os.sep) if dr else os.sep

    def build_tree(self, *a):
        self.compute_folder_stats()
        self.tree.clear()
        if self.vue.currentIndex() == 1:
            self.tree.setHeaderLabels(["Période", "Fichiers"])
            self.build_tree_dates()
            return
        if self.vue.currentIndex() == 2:
            self.tree.setHeaderLabels(["Catégorie", "Fichiers"])
            self.build_tree_categories()
            return
        self.tree.setHeaderLabels(["Emplacement", "Fichiers"])
        self.folder_counts = {}
        for it in self.items:
            self.folder_counts[it["dn"]] = self.folder_counts.get(it["dn"], 0) + 1
        par_disque = {}
        for dn, c in self.folder_counts.items():
            par_disque.setdefault(self.drive_of(dn), []).append((dn, c))
        for drive in sorted(par_disque):
            tot = sum(c for _, c in par_disque[drive])
            top = QTreeWidgetItem(self.tree)
            if drive not in self.drive_tags:
                self.drive_tags[drive] = cloud_drive_label(drive)
            tag = self.drive_tags[drive]
            nom = drive.upper() if len(drive) < 4 else drive
            top.setText(0, "%s  -  %s (en ligne)" % (nom, tag) if tag else nom)
            top.setText(1, f"{tot:,}".replace(",", " "))
            top.setData(0, Qt.UserRole, ("dossier", os.path.normcase(drive)))
            f = top.font(0); f.setBold(True); top.setFont(0, f)
            QTreeWidgetItem(top).setText(0, "...")
        self.tree.resizeColumnToContents(1)

    def build_tree_dates(self):
        par_an = {}
        for it in self.items:
            t = time.localtime(date_of(it))
            par_an.setdefault(t.tm_year, {}).setdefault(t.tm_mon, 0)
            par_an[t.tm_year][t.tm_mon] += 1
        for an in sorted(par_an, reverse=True):
            tot = sum(par_an[an].values())
            top = QTreeWidgetItem(self.tree)
            top.setText(0, str(an))
            top.setText(1, f"{tot:,}".replace(",", " "))
            top.setData(0, Qt.UserRole, ("date", (an, None)))
            f = top.font(0); f.setBold(True); top.setFont(0, f)
            for mo in sorted(par_an[an], reverse=True):
                n = QTreeWidgetItem(top)
                n.setText(0, MOIS[mo])
                n.setText(1, f"{par_an[an][mo]:,}".replace(",", " "))
                n.setData(0, Qt.UserRole, ("date", (an, mo)))
        self.tree.resizeColumnToContents(1)

    def build_tree_categories(self):
        by_cat = {}
        for it in self.items:
            by_cat.setdefault(it.get("cat", "misc"), []).append(it)
        for cat in CAT_ORDER:
            lst = by_cat.get(cat, [])
            if not lst:
                continue
            label, _ = CAT_INFO[cat]
            top = QTreeWidgetItem(self.tree)
            top.setText(0, label)
            top.setText(1, f"{len(lst):,}".replace(",", " "))
            top.setForeground(0, QColor("#e6e8eb" if cat != "software" else "#9aa0a6"))
            top.setData(0, Qt.UserRole, ("cat", cat))
            f = top.font(0); f.setBold(True); top.setFont(0, f)
            if cat in ("literary", "software"):
                units = {}
                for it in lst:
                    u = it.get("unit") or it["d"]
                    units[u] = units.get(u, 0) + 1
                for u, cnt in sorted(units.items(), key=lambda kv: -kv[1])[:100]:
                    sub = QTreeWidgetItem(top)
                    sub.setText(0, os.path.basename(u.rstrip("\\/")) or u)
                    sub.setText(1, f"{cnt:,}".replace(",", " "))
                    sub.setToolTip(0, u)
                    sub.setData(0, Qt.UserRole, ("dossier", os.path.normcase(u)))
                if cat == "literary":
                    top.setExpanded(True)
        self.tree.resizeColumnToContents(1)

    def on_tree_expand(self, top):
        if top.parent() is not None or top.childCount() != 1:
            return
        if top.child(0).text(0) != "...":
            return
        top.takeChildren()
        genre, drive = top.data(0, Qt.UserRole)
        subs = [(dn, c) for dn, c in self.folder_counts.items()
                if dn.startswith(drive)]
        subs.sort(key=lambda x: -x[1])
        for dn, c in subs[:600]:
            node = QTreeWidgetItem(top)
            court = dn[len(drive):] or "(racine)"
            node.setText(0, court if len(court) < 58 else "..." + court[-55:])
            node.setText(1, f"{c:,}".replace(",", " "))
            node.setToolTip(0, dn)
            node.setData(0, Qt.UserRole, ("dossier", dn))
        if len(subs) > 600:
            more = QTreeWidgetItem(top)
            more.setText(0, "... et %d autres dossiers (utilisez la recherche)"
                         % (len(subs) - 600))
            more.setDisabled(True)

    def on_tree_click(self, item, col):
        d = item.data(0, Qt.UserRole)
        if not d:
            return
        genre, val = d
        if genre == "dossier":
            self.folder_filter, self.date_filter, self.cat_filter = val, None, ""
        elif genre == "cat":
            self.cat_filter, self.folder_filter, self.date_filter = val, "", None
        else:
            self.date_filter, self.folder_filter, self.cat_filter = val, "", ""
        self.b_alldisk.setText("Filtre actif - tout afficher")
        self.apply_filter()

    def clear_place_filter(self):
        self.folder_filter = ""
        self.date_filter = None
        self.cat_filter = ""
        self.tree.clearSelection()
        self.b_alldisk.setText("Tout afficher")
        self.apply_filter()

    def upd_excl_btn(self):
        n = len(self.excluded)
        self.b_excl.setText("Dossiers masqués (%d)..." % n if n
                            else "Masquer un dossier...")

    def hide_folder(self, dn):
        n = sum(1 for i in self.items if i["dn"].startswith(dn))
        if QMessageBox.question(
                self, APP,
                "Masquer ce dossier et tout ce qu'il contient ?\n\n%s\n\n"
                "%d fichier(s) disparaitront de la galerie.\n"
                "Rien n'est supprime : le bouton « Dossiers masques » permet "
                "de les faire revenir." % (dn, n),
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.Yes) != QMessageBox.Yes:
            return
        if dn not in self.excluded:
            self.excluded.append(dn)
            self.cfg["excluded"] = self.excluded
            jsave(CONFIG_FILE, self.cfg)
        self.upd_excl_btn()
        self.apply_filter()

    def edit_excluded(self):
        d = QDialog(self)
        d.setWindowTitle("Dossiers masques a la main")
        d.resize(680, 420)
        v = QVBoxLayout(d)
        v.addWidget(QLabel("Ces dossiers n'apparaissent plus dans la galerie.\n"
                           "Leurs fichiers ne sont ni deplaces ni supprimes."))
        lst = QListWidget()
        lst.addItems(self.excluded)
        v.addWidget(lst, 1)
        h = QHBoxLayout()
        b_add = QPushButton("Ajouter un dossier...")
        b_rm = QPushButton("Faire reapparaitre")
        b_all = QPushButton("Tout faire reapparaitre")
        b_ok = QPushButton("Fermer")
        for w in (b_add, b_rm, b_all):
            h.addWidget(w)
        h.addStretch(1); h.addWidget(b_ok)
        v.addLayout(h)

        def add():
            p = QFileDialog.getExistingDirectory(self, "Dossier a masquer")
            if p:
                lst.addItem(os.path.normcase(os.path.normpath(p)))
        b_add.clicked.connect(add)
        b_rm.clicked.connect(lambda: [lst.takeItem(lst.row(i))
                                      for i in lst.selectedItems()])
        b_all.clicked.connect(lst.clear)
        b_ok.clicked.connect(d.accept)
        d.exec()
        self.excluded = [lst.item(i).text() for i in range(lst.count())]
        self.cfg["excluded"] = self.excluded
        jsave(CONFIG_FILE, self.cfg)
        self.upd_excl_btn()
        self.apply_filter()

    # ------------------------------------------------ vignettes
    def pump_thumbs(self):
        try:
            m = self.model
            if not m.rows or len(m.pending) > 50:
                return
            vp = self.view.viewport().rect()
            g = self.view.gridSize()
            gw, gh = max(1, g.width()), max(1, g.height())
            cols = max(1, vp.width() // gw)
            y = self.view.verticalScrollBar().value()
            first = max(0, (y // gh - 1) * cols)
            m.request_rows(first, first + cols * (vp.height() // gh + 3))
        except Exception:
            pass

    # ------------------------------------------------ analyse
    def first_run(self):
        r = QMessageBox.question(
            self, APP,
            "Bienvenue dans MediaHub.\n\nJe vais parcourir vos disques pour "
            "retrouver toutes vos images et videos.\nRien ne sera deplace, "
            "renomme ni supprime : l'application se contente de lire.\n\n"
            "Emplacements a analyser :\n  " + "\n  ".join(
                ("%s   (%s : en ligne)" % (d, cloud_drive_label(d)))
                if cloud_drive_label(d) else d for d in self.cfg["folders"]) +
            "\n\nLancer l'analyse maintenant ?",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes)
        if r == QMessageBox.Yes:
            self.start_scan()

    def start_scan(self):
        if self.scanner and self.scanner.isRunning():
            self.scanner.stop = True
            self.b_scan.setText("Arret...")
            return
        self.cfg = get_config()
        have = [os.path.normcase(f) for f in self.cfg["folders"]]
        refus = [os.path.normcase(x) for x in self.cfg.get("refuses", [])]
        manquants = [d for d in all_drives()
                     if not any(os.path.normcase(d).startswith(h) for h in have)
                     and os.path.normcase(d) not in refus]
        if manquants:
            self.cfg["folders"] = list(self.cfg["folders"]) + manquants
            jsave(CONFIG_FILE, self.cfg)
            self.set_status("Nouveaux emplacements ajoutes : %s"
                            % ", ".join(manquants))
        self.b_scan.setText("Arreter l'analyse")
        self.progress.setVisible(True)
        self.progress.setRange(0, 0)
        self.scanner = Scanner(self.cfg["folders"],
                               self.cfg.get("include_programs", False))
        self.scanner.progress.connect(
            lambda d, n: self.set_status("Analyse : %s fichiers trouves   -   %s"
                                         % (f"{n:,}".replace(",", " "), d[:110])))
        self.scanner.done.connect(self.scan_done)
        self.scanner.start()

    def scan_done(self, items, report=None):
        anciennes = {i["p"]: i.get("t") for i in self.items if i.get("t")}
        self.items = items
        for it in self.items:
            t = anciennes.get(it["p"])
            if t:
                it["t"] = t
        self._sorted = {}
        self.migrate()
        jsave(INDEX_FILE, {"t": int(time.time()), "items": items})
        self.progress.setVisible(False)
        self.b_scan.setText("Analyser mes disques")
        self.build_tree()
        self.clear_place_filter()
        self.show_report(items, report or {})
        if items:
            self.propose_organization()

    def show_report(self, items, report):
        lignes = ["Analyse terminee : %s image(s) et video(s) trouvees.\n"
                  % f"{len(items):,}".replace(",", " ")]
        souci = False
        for racine in self.cfg["folders"]:
            info = report.get(racine, {})
            n = info.get("fichiers", 0)
            tag = cloud_drive_label(racine)
            lignes.append("%s%s" % (racine, "   (%s : en ligne)" % tag if tag else ""))
            lignes.append("     %s fichier(s) dans %s dossier(s) explores"
                          % (f"{n:,}".replace(",", " "),
                             f"{info.get('dossiers', 0):,}".replace(",", " ")))
            errs = info.get("erreurs") or []
            if errs:
                souci = True
                lignes.append("     ACCES REFUSE OU ERREUR :")
                for e in errs[:6]:
                    lignes.append("        %s" % e)
            elif n == 0:
                souci = True
                lignes.append("     AUCUNE image ni video trouvee ici.")
                if info.get("dossiers", 0) <= 1:
                    lignes.append("        (le contenu n'a pas pu etre parcouru)")
            lignes.append("")
        if souci:
            lignes += ["Un emplacement ne remonte rien ?",
                       "  - disque externe en veille : rebranchez-le et relancez ;",
                       "  - acces refuse : lancez MediaHub en tant qu'administrateur ;",
                       "  - lecteur reseau : ouvrez-le une fois dans l'Explorateur ;",
                       "  - espace en ligne : les fichiers sont listes, sans apercu."]
        txt = "\n".join(lignes)
        d = QDialog(self)
        d.setWindowTitle("Rapport d'analyse")
        d.resize(760, 560)
        v = QVBoxLayout(d)
        zone = QListWidget()
        zone.addItems(txt.split("\n"))
        v.addWidget(zone, 1)
        h = QHBoxLayout()
        b_cp = QPushButton("Copier le rapport")
        b_cp.clicked.connect(lambda: QApplication.clipboard().setText(txt))
        b_fold = QPushButton("Gerer les emplacements...")
        b_fold.clicked.connect(lambda: (d.accept(), self.edit_folders()))
        b_ok = QPushButton("Fermer"); b_ok.clicked.connect(d.accept)
        h.addWidget(b_cp); h.addWidget(b_fold); h.addStretch(1); h.addWidget(b_ok)
        v.addLayout(h)
        d.exec()
        self.propose_exif()

    def edit_folders(self):
        avant = set(os.path.normcase(f) for f in self.cfg["folders"])
        d = FoldersDialog(self, dict(self.cfg))
        if d.exec():
            self.cfg = d.result_cfg()
            apres = set(os.path.normcase(f) for f in self.cfg["folders"])
            refus = set(os.path.normcase(x) for x in self.cfg.get("refuses", []))
            self.cfg["refuses"] = sorted((refus | (avant - apres)) - apres)
            jsave(CONFIG_FILE, self.cfg)
            if QMessageBox.question(self, APP, "Relancer l'analyse maintenant ?",
                                    QMessageBox.Yes | QMessageBox.No) == QMessageBox.Yes:
                self.start_scan()

    # ------------------------------------------------ dates de prise de vue
    def a_lire(self):
        return [i for i in self.items
                if i["k"] == "image" and not i.get("c") and "t" not in i
                and i["e"] in (".jpg", ".jpeg", ".jpe", ".jfif", ".tif", ".tiff")]

    def propose_exif(self):
        reste = self.a_lire()
        if not reste:
            return
        r = QMessageBox.question(
            self, APP,
            "Lire la date de prise de vue de %s photo(s) ?\n\n"
            "C'est la date inscrite par l'appareil photo ou le telephone au "
            "moment du declenchement. Elle est bien plus fiable que la date du "
            "fichier, souvent remplacee par la date de copie.\n\n"
            "La lecture se fait en tache de fond, vous pouvez continuer a "
            "utiliser l'application." % f"{len(reste):,}".replace(",", " "),
            QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes)
        if r == QMessageBox.Yes:
            self.start_exif()

    def start_exif(self):
        if self.exif and self.exif.isRunning():
            self.exif.stop = True
            self.b_exif.setText("Arret...")
            return
        reste = self.a_lire()
        if not reste:
            QMessageBox.information(
                self, APP, "Toutes les dates de prise de vue sont deja lues.")
            return
        self.b_exif.setText("Arreter la lecture")
        self.progress.setVisible(True)
        self.progress.setRange(0, 1000)
        self.exif = ExifWorker(reste)
        self.exif.progress.connect(
            lambda i, n: (self.progress.setValue(int(1000 * i / max(1, n))),
                          self.set_status("Lecture des dates de prise de "
                                          "vue : %s / %s"
                                          % (f"{i:,}".replace(",", " "),
                                             f"{n:,}".replace(",", " ")))))
        self.exif.done.connect(self.exif_done)
        self.exif.start()

    def exif_done(self, res):
        trouves = 0
        for it in self.items:
            if it["p"] in res:
                it["t"] = res[it["p"]]
                if it["t"]:
                    trouves += 1
        self.progress.setVisible(False)
        self.b_exif.setText("Lire les dates de prise de vue")
        self._sorted = {}
        jsave(INDEX_FILE, {"t": int(time.time()), "items": self.items})
        self.build_tree()
        self.apply_filter()
        QMessageBox.information(
            self, APP,
            "Dates de prise de vue lues.\n\n%s photo(s) avaient une date "
            "d'appareil ; les autres gardent la date du fichier.\n\n"
            "Le tri « Date de prise de vue » et la vue « annee et mois » "
            "utilisent maintenant ces dates."
            % f"{trouves:,}".replace(",", " "))

    # ------------------------------------------------ actions
    def sel_items(self):
        return [self.model.item(i.row())
                for i in self.view.selectionModel().selectedIndexes()]

    def upd_sel(self, *a):
        n = 0
        for rg in self.view.selectionModel().selection():
            n += rg.bottom() - rg.top() + 1
        self.sel_lab.setText("%d fichier%s selectionne%s"
                             % (n, "s" if n > 1 else "", "s" if n > 1 else ""))

    def open_viewer(self, index):
        Viewer(self, self.model, index.row()).show()

    def start_diapo(self):
        if not self.model.rowCount():
            QMessageBox.information(self, APP, "Rien a afficher.")
            return
        sel = self.view.selectionModel().selectedIndexes()
        depart = min(i.row() for i in sel) if sel else 0
        v = Viewer(self, self.model, depart, diaporama=True,
                   delai=int(self.cfg.get("delai", 4)))
        v.show()

    def menu(self, pos):
        idx = self.view.indexAt(pos)
        if not idx.isValid():
            return
        it = self.model.item(idx.row())
        m = QMenu(self)
        a1 = m.addAction("Ouvrir dans MediaHub")
        a2 = m.addAction("Ouvrir dans Windows")
        a3 = m.addAction("Afficher dans l'Explorateur")
        a10 = m.addAction("Demarrer le diaporama ici")
        m.addSeparator()
        a4 = m.addAction("Retirer des favoris" if it["p"] in self.model.favs
                         else "Ajouter aux favoris")
        a5 = m.addAction("Copier la sélection vers...")
        a_mv = m.addAction("Déplacer la sélection vers...")
        m.addSeparator()
        a8 = m.addAction("Telecharger l'apercu de la selection") if it.get("c") else None
        a9 = m.addAction("Masquer ce dossier et ses sous-dossiers")
        a7 = m.addAction("Ou sont les copies identiques de ce fichier ?")
        a6 = m.addAction("Copier le chemin du fichier")
        act = m.exec(self.view.mapToGlobal(pos))
        if act is None:
            return
        if act == a1:
            self.open_viewer(idx)
        elif act == a2:
            open_external(it["p"])
        elif act == a3:
            reveal(it["p"])
        elif act == a10:
            Viewer(self, self.model, idx.row(), diaporama=True,
                   delai=int(self.cfg.get("delai", 4))).show()
        elif act == a4:
            self.model.toggle_fav(it["p"])
        elif act == a5:
            if self.pick_dest():
                self.do_copy()
        elif act == a_mv:
            if self.pick_dest():
                self.do_move()
        elif act == a6:
            QApplication.clipboard().setText(it["p"])
        elif act == a7:
            self.show_copies(it)
        elif act == a9:
            self.hide_folder(it["dn"])
        elif a8 is not None and act == a8:
            sel = self.sel_items() or [it]
            self.model.force_preview([x for x in sel if x.get("c")])

    def show_copies(self, it):
        cands = [x for x in self.items if x["s"] == it["s"] and x["p"] != it["p"]]
        if not cands:
            QMessageBox.information(self, APP,
                                    "Ce fichier n'existe qu'une seule fois :\n%s"
                                    % it["p"])
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            ref = file_digest(it["p"], it["s"])
            meme = []
            for c in cands[:400]:
                try:
                    if file_digest(c["p"], c["s"]) == ref:
                        meme.append(c)
                except Exception:
                    pass
        finally:
            QApplication.restoreOverrideCursor()
        if not meme:
            QMessageBox.information(
                self, APP, "Aucune copie identique.\n\nD'autres fichiers ont la "
                "meme taille mais un contenu different.")
            return
        dossier = [c for c in meme if c["dn"] == it["dn"]]
        ailleurs = [c for c in meme if c["dn"] != it["dn"]]
        txt = "%s\n\nCe fichier existe en %d exemplaire(s) identique(s).\n" % (
            it["p"], len(meme) + 1)
        if dossier:
            txt += "\nDans LE MEME dossier (%d), supprimables via « Chercher " \
                   "les doublons » :\n   %s" % (
                       len(dossier), "\n   ".join(c["n"] for c in dossier[:15]))
        if ailleurs:
            txt += "\n\nDans D'AUTRES dossiers (%d), jamais touches :\n   %s" % (
                len(ailleurs), "\n   ".join(c["p"] for c in ailleurs[:15]))
        QMessageBox.information(self, APP, txt)

    def pick_dest(self):
        d = QFileDialog.getExistingDirectory(
            self, "Choisir le dossier de destination",
            self.dest.text() or os.path.expanduser("~"))
        if d:
            self.dest.setText(os.path.normpath(d))
            self.cfg["dest"] = self.dest.text()
            jsave(CONFIG_FILE, self.cfg)
            return True
        return False

    def do_copy(self):
        items = self.sel_items()
        dest = self.dest.text().strip().strip('"')
        if not items:
            QMessageBox.information(
                self, APP, "Selectionnez d'abord des fichiers (Ctrl+clic pour "
                "en choisir plusieurs, Ctrl+A pour tout prendre).")
            return
        if not dest:
            if not self.pick_dest():
                return
            dest = self.dest.text().strip()
        total = sum(i["s"] for i in items)
        if QMessageBox.question(
                self, APP,
                "Copier %d fichier(s) (%s) vers :\n%s\n\nLes originaux ne "
                "seront pas touches." % (len(items), human(total), dest),
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.Yes) != QMessageBox.Yes:
            return
        self.cfg["dest"] = dest
        jsave(CONFIG_FILE, self.cfg)
        self.b_copy.setEnabled(False)
        self.progress.setVisible(True)
        self.progress.setRange(0, len(items))
        self.copier = Copier([i["p"] for i in items], dest)
        self.copier.progress.connect(self.copy_prog)
        self.copier.done.connect(self.copy_done)
        self.copier.start()

    def copy_prog(self, i, total, nom):
        self.progress.setValue(i)
        self.set_status("Copie %d / %d : %s" % (i, total, nom))

    def copy_done(self, ok, errors, dest):
        self.progress.setVisible(False)
        self.b_copy.setEnabled(True)
        msg = "%d fichier(s) copie(s) dans :\n%s\n\nVos originaux sont intacts." \
              % (ok, dest)
        if errors:
            msg += "\n\n%d erreur(s) :\n- %s" % (len(errors),
                                                 "\n- ".join(errors[:8]))
        QMessageBox.information(self, APP, msg)

    # ------------------------------------------------ rangement et deplacement sur
    def propose_organization(self):
        if not self.items:
            QMessageBox.information(
                self, APP, "Aucun média indexé pour le moment.\n"
                "Lancez d'abord « Analyser mes disques ».")
            return
        dlg = OrganizationDialog(self, self.items, self.dest.text().strip())
        if not dlg.exec():
            self.set_status("Proposition de rangement refusée — affichage tel quel.")
            return

        mode = dlg.chosen_mode()
        cats = dlg.selected_categories()
        if mode == 0:
            self.vue.setCurrentIndex(2)
            self.clear_place_filter()
            self.set_status("Rangement par catégories appliqué (aucun fichier déplacé).")
            return

        dest = dlg.target_dir()
        if not dest or not cats:
            return
        self.dest.setText(dest)
        self.cfg["dest"] = dest
        jsave(CONFIG_FILE, self.cfg)

        cat_folders = {
            "photo": "Photos personnelles",
            "video": "Vidéos",
            "literary": "Littéraire - Romans",
            "misc": "Divers - Captures et Web",
        }

        if mode == 1:
            # Copie organisee (multi-dossiers)
            copied, errors = 0, []
            lit_units_done = set()
            self.progress.setVisible(True)
            targets = [i for i in self.items if i.get("cat") in cats]
            self.progress.setRange(0, max(1, len(targets)))
            for idx, it in enumerate(targets, 1):
                cat = it.get("cat", "misc")
                self.progress.setValue(idx)
                QApplication.processEvents()
                if cat == "literary":
                    unit = it.get("unit") or it["d"]
                    u_key = os.path.normcase(unit)
                    if u_key in lit_units_done:
                        continue
                    lit_units_done.add(u_key)
                    dst_parent = os.path.join(dest, cat_folders["literary"])
                    uname = os.path.basename(unit.rstrip("\\/")) or "Projet"
                    dst_dir = _unique_dest_path(dst_parent, uname, is_dir=True)
                    try:
                        shutil.copytree(long_path(unit), long_path(dst_dir))
                        copied += 1
                    except Exception as e:
                        errors.append("%s : %s" % (uname, e))
                else:
                    yr = time.strftime("%Y", time.localtime(date_of(it)))
                    sub = os.path.join(dest, cat_folders.get(cat, "Divers"), yr)
                    try:
                        os.makedirs(long_path(sub), exist_ok=True)
                        cible = _unique_dest_path(sub, it["n"])
                        shutil.copy2(long_path(it["p"]), long_path(cible))
                        copied += 1
                    except Exception as e:
                        errors.append("%s : %s" % (it["n"], e))
            self.progress.setVisible(False)
            msg = "Rangement par copie terminé (%d élément(s) / dossier(s)) dans :\n%s" % (copied, dest)
            if errors:
                msg += "\n\n%d erreur(s) :\n- %s" % (len(errors), "\n- ".join(errors[:8]))
            QMessageBox.information(self, APP, msg)
            return

        # Mode 2 : Deplacement securise (logiciels toujours exclus, romans en unites entieres)
        ops = []
        lit_units_seen = set()
        for it in self.items:
            cat = it.get("cat", "misc")
            if cat not in cats or cat == "software":
                continue
            if cat == "literary":
                unit = it.get("unit") or it["d"]
                u_key = os.path.normcase(unit)
                if u_key not in lit_units_seen:
                    lit_units_seen.add(u_key)
                    ops.append(("dir", unit, os.path.join(dest, cat_folders["literary"])))
            else:
                yr = time.strftime("%Y", time.localtime(date_of(it)))
                ops.append(("file", it["p"],
                            os.path.join(dest, cat_folders.get(cat, "Divers"), yr)))
        if not ops:
            QMessageBox.information(self, APP, "Aucun élément déplaçable sélectionné.")
            return
        self._run_safe_move(ops)

    def do_move(self):
        items = self.sel_items()
        dest = self.dest.text().strip().strip('"')
        if not items:
            QMessageBox.information(
                self, APP, "Sélectionnez d'abord des fichiers à déplacer.")
            return
        if not dest:
            if not self.pick_dest():
                return
            dest = self.dest.text().strip()

        sw_items = [i for i in items if i.get("cat") == "software"]
        if sw_items:
            QMessageBox.warning(
                self, APP,
                "%d élément(s) appartiennent à un logiciel ou jeu et sont "
                "protégés pour ne rien casser.\n\n"
                "Ils ne peuvent pas être déplacés (utilisez « Copier la "
                "sélection » si vous voulez une copie)." % len(sw_items))
            items = [i for i in items if i.get("cat") != "software"]
            if not items:
                return

        lit_items = [i for i in items if i.get("cat") == "literary"]
        move_lit_units = False
        if lit_items:
            units = sorted({i.get("unit") or i["d"] for i in lit_items})
            r = QMessageBox.question(
                self, APP,
                "%d élément(s) relèvent d'un projet littéraire / roman (%d "
                "dossier(s)).\n\n"
                "Pour ne rien dissocier ni casser (textes + images), voulez-vous "
                "déplacer le(s) dossier(s) complet(s) du roman ?\n\n"
                "Cliquez sur Non pour annuler le déplacement."
                % (len(lit_items), len(units)),
                QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes)
            if r != QMessageBox.Yes:
                return
            move_lit_units = True

        ops = []
        seen_units = set()
        for it in items:
            if it.get("cat") == "literary" and move_lit_units:
                u = it.get("unit") or it["d"]
                uk = os.path.normcase(u)
                if uk not in seen_units:
                    seen_units.add(uk)
                    ops.append(("dir", u, dest))
            else:
                ops.append(("file", it["p"], dest))

        if QMessageBox.question(
                self, APP,
                "Déplacer en sécurité %d opération(s) vers :\n%s\n\n"
                "Chaque fichier est copié et vérifié avant suppression de "
                "l'original (annulable via Outils)." % (len(ops), dest),
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.Yes) != QMessageBox.Yes:
            return
        self.cfg["dest"] = dest
        jsave(CONFIG_FILE, self.cfg)
        self._run_safe_move(ops)

    def _run_safe_move(self, ops):
        if self.mover and self.mover.isRunning():
            return
        self.b_move.setEnabled(False)
        self.b_copy.setEnabled(False)
        self.progress.setVisible(True)
        self.progress.setRange(0, len(ops))
        self.mover = SafeMover(ops)
        self.mover.progress.connect(self.move_prog)
        self.mover.done.connect(self.move_done)
        self.mover.start()

    def move_prog(self, i, total, nom):
        self.progress.setValue(i)
        self.set_status("Déplacement sécurisé %d / %d : %s" % (i, total, nom))

    def move_done(self, moved, errors):
        self.progress.setVisible(False)
        self.b_move.setEnabled(True)
        self.b_copy.setEnabled(True)
        if moved:
            mapping = {os.path.normcase(os.path.abspath(s)): d for s, d in moved}
            new_favs = set()
            for f in self.model.favs:
                nf = mapping.get(os.path.normcase(os.path.abspath(f)), f)
                new_favs.add(nf)
            self.model.favs = new_favs
            jsave(FAV_FILE, sorted(new_favs))

            for it in self.items:
                np = mapping.get(os.path.normcase(os.path.abspath(it["p"])))
                if np:
                    it["p"] = np
                    it["d"] = os.path.dirname(np)
                    it["dn"] = os.path.normcase(it["d"])
                    it["n"] = os.path.basename(np)
            classify_items(self.items)
            self._sorted = {}
            jsave(INDEX_FILE, {"t": int(time.time()), "items": self.items})
            hist = jload(MOVE_LOG_FILE, [])
            hist.append({"t": int(time.time()), "pairs": moved})
            jsave(MOVE_LOG_FILE, hist[-10:])
            self.build_tree()
            self.apply_filter()

        msg = "%d fichier(s) déplacé(s) en sécurité." % len(moved)
        if errors:
            msg += "\n\n%d erreur(s) (originaux conservés) :\n- %s" % (
                len(errors), "\n- ".join(errors[:8]))
        QMessageBox.information(self, APP, msg)

    def undo_last_move(self):
        hist = jload(MOVE_LOG_FILE, [])
        if not hist:
            QMessageBox.information(self, APP, "Aucun déplacement récent à annuler.")
            return
        last = hist[-1]
        pairs = last.get("pairs") or []
        if not pairs:
            return
        if QMessageBox.question(
                self, APP,
                "Replacer les %d fichier(s) du dernier déplacement à leur "
                "emplacement d'origine ?" % len(pairs),
                QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes) != QMessageBox.Yes:
            return
        ops = [("file", dst, os.path.dirname(src)) for src, dst in pairs if os.path.isfile(long_path(dst))]
        hist.pop()
        jsave(MOVE_LOG_FILE, hist)
        if ops:
            self._run_safe_move(ops)

    # ------------------------------------------------ doublons
    def start_dups(self):
        if self.dupscan and self.dupscan.isRunning():
            self.dupscan.stop = True
            self.b_dup.setText("Arret...")
            return
        if not self.items:
            QMessageBox.information(self, APP,
                                    "Lancez d'abord une analyse des disques.")
            return
        online = [i for i in self.items if i.get("c")]
        cible = self.items
        if online:
            poids = human(sum(i["s"] for i in online))
            r = QMessageBox.question(
                self, APP,
                "%d fichier(s) se trouvent dans un espace en ligne et non sur "
                "ce PC.\nLes comparer obligerait a les telecharger (%s).\n\n"
                "Les EXCLURE de la recherche ?\n  Oui = ne comparer que le "
                "local\n  Non = tout telecharger" % (len(online), poids),
                QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes)
            if r == QMessageBox.Yes:
                cible = [i for i in self.items if not i.get("c")]
                if not cible:
                    QMessageBox.information(self, APP,
                                            "Aucun fichier local a comparer.")
                    return
        self.b_dup.setText("Arreter la recherche")
        self.progress.setVisible(True)
        self.progress.setRange(0, 1000)
        self.dupscan = DupScanner(cible)
        self.dupscan.progress.connect(self.dup_prog)
        self.dupscan.done.connect(self.dups_found)
        self.dupscan.start()

    def dup_prog(self, dossier, vus, total):
        self.progress.setValue(int(1000 * vus / max(1, total)))
        self.set_status("Comparaison : %s / %s   -   %s"
                        % (human(vus), human(total), dossier[:100]))

    def dups_found(self, groups):
        self.progress.setVisible(False)
        self.b_dup.setText("Chercher les doublons")
        if not groups:
            QMessageBox.information(
                self, APP, "Aucun doublon.\n\nAucun fichier strictement "
                "identique n'a ete trouve deux fois dans un meme dossier.")
            return
        d = DupDialog(self, groups, self.model)
        if not d.exec():
            return
        choisis = d.checked()
        if not choisis:
            return
        gain = human(sum(i["s"] for i in choisis))
        if QMessageBox.warning(
                self, APP,
                "Envoyer %d fichier(s) a la corbeille Windows ? (%s)\n\n"
                "Une copie de chaque fichier reste toujours en place.\n"
                "Vous pourrez tout restaurer depuis la corbeille."
                % (len(choisis), gain),
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No) != QMessageBox.Yes:
            return
        ok, msg = send_to_trash([i["p"] for i in choisis])
        if ok:
            partis = {i["p"] for i in choisis}
            self.items = [i for i in self.items if i["p"] not in partis]
            self._sorted = {}
            jsave(INDEX_FILE, {"t": int(time.time()), "items": self.items})
            self.build_tree()
            self.apply_filter()
            QMessageBox.information(
                self, APP, "%d fichier(s) envoye(s) a la corbeille. %s liberes."
                % (len(choisis), gain))
        else:
            QMessageBox.critical(
                self, APP, "Suppression annulee, aucun fichier n'a ete "
                "touche.\n\nDetail : %s" % msg)

    # ------------------------------------------------ divers
    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Return, Qt.Key_Enter):
            idx = self.view.currentIndex()
            if idx.isValid():
                self.open_viewer(idx)
        elif e.key() == Qt.Key_Space:
            idx = self.view.currentIndex()
            if idx.isValid():
                self.model.toggle_fav(self.model.item(idx.row())["p"])
        else:
            super().keyPressEvent(e)

    def closeEvent(self, e):
        for th in (self.scanner, self.copier, self.mover, self.dupscan, self.exif):
            if th and th.isRunning():
                th.stop = True
                th.wait(3000)
        super().closeEvent(e)


class SplashWidget(QFrame):
    """Ecran de demarrage sobre : logo centre et animation de chargement."""

    def __init__(self):
        super().__init__(None, Qt.SplashScreen | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setFixedSize(280, 210)
        self.setStyleSheet(
            "SplashWidget { background:#18191b; border:1px solid #2d3036; border-radius:10px; }"
            "QLabel { color:#e6e8eb; border:0; background:transparent; }"
            "QProgressBar { background:#26282d; border:0; border-radius:2px; height:3px; }"
            "QProgressBar::chunk { background:#4c7aaf; border-radius:2px; }")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 24, 24, 20)
        lay.setSpacing(10)
        lay.addStretch(1)
        logo = resource("logo.png")
        if logo:
            lab = QLabel(alignment=Qt.AlignCenter)
            lab.setPixmap(QPixmap(logo).scaled(84, 84, Qt.KeepAspectRatio,
                                               Qt.SmoothTransformation))
            lay.addWidget(lab, 0, Qt.AlignHCenter)
        title = QLabel(APP, alignment=Qt.AlignCenter)
        title.setStyleSheet("font-size:15px;font-weight:600;color:#e6e8eb;")
        lay.addWidget(title, 0, Qt.AlignHCenter)
        bar = QProgressBar()
        bar.setRange(0, 0)
        bar.setTextVisible(False)
        bar.setFixedSize(160, 4)
        lay.addWidget(bar, 0, Qt.AlignHCenter)
        sub = QLabel("Chargement...", alignment=Qt.AlignCenter)
        sub.setStyleSheet("font-size:11px;color:#8b9099;")
        lay.addWidget(sub, 0, Qt.AlignHCenter)
        lay.addStretch(1)


def main():
    global FFMPEG
    FFMPEG = find_ffmpeg()
    app = QApplication(sys.argv)
    app.setApplicationName(APP)
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)
    pal = app.palette()
    pal.setColor(QPalette.Window, QColor("#18191b"))
    pal.setColor(QPalette.Base, QColor("#24262a"))
    pal.setColor(QPalette.Text, QColor("#e6e8eb"))
    pal.setColor(QPalette.WindowText, QColor("#e6e8eb"))
    pal.setColor(QPalette.Button, QColor("#26282d"))
    pal.setColor(QPalette.ButtonText, QColor("#e6e8eb"))
    pal.setColor(QPalette.Highlight, QColor("#366699"))
    pal.setColor(QPalette.HighlightedText, QColor("#ffffff"))
    app.setPalette(pal)

    ico = resource("MediaHub.ico")
    if ico:
        app.setWindowIcon(QIcon(ico))
    if os.name == "nt":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
                "MediaHub.Photos.Videos.1")
        except Exception:
            pass

    splash = SplashWidget()
    screen = app.primaryScreen()
    if screen:
        geo = screen.availableGeometry()
        splash.move(geo.center() - splash.rect().center())
    splash.show()
    app.processEvents()

    t0 = time.monotonic()
    w = Main()
    # Laisse l'animation de chargement visible le temps que tout soit pret
    while time.monotonic() - t0 < 0.55:
        app.processEvents()
        time.sleep(0.02)

    w.show()
    splash.close()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
