"""Find a saved PoB2 character on demand without accessing account settings."""
import ctypes
import hashlib
import json
import os
from pathlib import Path
import re
import stat
from xml.etree import ElementTree as ET

from .account import digest
from .calculator import MAX_XML, _prepare
from .character import MAX_JSON


_MAX_ENTRIES = 4096
_MAX_FILES = 512
_MAX_TOTAL = 64 * 1024 * 1024
_LIMIT = "Слишком много сохранений для поиска по нику. Подключи нужный XML вручную."
_NO_RESPONSE = ("В PoB 2 нет полного ответа по персонажу. Выбери героя и ещё раз нажми "
                "Items and Skills в разделе Import/Export Build.")
_NICK = re.compile(r"[\w-]{1,64}")


def _redirected_documents() -> Path | None:
    if os.name == "nt":
        # CSIDL_PERSONAL | CSIDL_FLAG_DONT_VERIFY, SHGFP_TYPE_CURRENT.
        # Ask for the current user's path without creating or opening the folder.
        buf = ctypes.create_unicode_buffer(260)
        if ctypes.windll.shell32.SHGetFolderPathW(None, 0x0005 | 0x4000, None, 0, buf) == 0:
            return Path(buf.value)
    return None


def _local(folder):
    if not folder or not folder.is_absolute() or ".." in folder.parts:
        return False
    # Exclude UNC and mapped network shares.
    return os.name != "nt" or (not folder.drive.startswith("\\") and
                               ctypes.windll.kernel32.GetDriveTypeW(folder.anchor) in (2, 3, 6))


def _roots():
    documents = [Path.home() / "Documents", _redirected_documents()]
    for folder in dict.fromkeys(documents):
        if _local(folder):
            yield folder / "Path of Building (PoE2)" / "Builds"


def _linked(info):
    flags = getattr(info, "st_file_attributes", 0)
    return stat.S_ISLNK(info.st_mode) or flags & (stat.FILE_ATTRIBUTE_REPARSE_POINT |
                                                stat.FILE_ATTRIBUTE_OFFLINE)


def _safe_directory(folder):
    # Check every component before descending, including the Builds root itself.
    for path in (*reversed(folder.parents), folder):
        info = path.lstat()
        if not stat.S_ISDIR(info.st_mode) or _linked(info):
            return False
    return True


def _read_stable(path, info):
    """Only read the file we checked. PoB may replace or rewrite it at any moment."""
    with path.open("rb") as stream:
        opened = os.fstat(stream.fileno())
        if (not os.path.samestat(info, opened) or opened.st_size != info.st_size
                or opened.st_nlink != 1 or _linked(opened)):
            return None
        raw = stream.read(info.st_size + 1)
        after = os.fstat(stream.fileno())
    if (len(raw) == info.st_size == after.st_size and after.st_mtime_ns == opened.st_mtime_ns
            and after.st_nlink == 1):
        return opened.st_mtime_ns, raw


def _saves(folder_override=None):
    """Bound the whole query, including subfolders. Never return a partial ranking."""
    entries = files = total = 0
    pending = [folder_override] if folder_override is not None else list(_roots())
    while pending:
        folder = pending.pop()
        try:
            if not _safe_directory(folder):
                continue
            with os.scandir(folder) as listing:
                for entry in listing:
                    entries += 1
                    if entries > _MAX_ENTRIES:
                        raise ValueError(_LIMIT)
                    path = Path(entry.path)
                    try:
                        info = path.lstat()
                    except OSError:
                        continue
                    if _linked(info):
                        continue
                    if stat.S_ISDIR(info.st_mode):
                        pending.append(path)
                        continue
                    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                            or path.suffix.lower() != ".xml" or path.name.lower() == "settings.xml"
                            or not 0 < info.st_size <= MAX_XML):
                        continue
                    files += 1
                    total += info.st_size
                    if files > _MAX_FILES or total > _MAX_TOTAL:
                        raise ValueError(_LIMIT)
                    try:
                        data = _read_stable(path, info)
                    except OSError:
                        continue
                    if data:
                        yield path, *data
        except OSError:
            continue


def _query(name, previous, allow_empty=False):
    if not isinstance(name, str) or not (_NICK.fullmatch(name) or (allow_empty and name == "")):
        raise ValueError("Введи ник персонажа без пути, расширения и тега аккаунта.")
    if not isinstance(previous, str) or not re.fullmatch(r"(?:[a-f0-9]{64})?", previous):
        raise ValueError("Некорректная подпись предыдущей сборки.")


def _unique_object(pairs):
    row = dict(pairs)
    if len(row) != len(pairs):
        raise ValueError("Duplicate key")
    return row


def last_import(exe: Path | None, name: str = "", previous: str = "") -> tuple[dict, dict | None]:
    """Read only PoB's fixed response file, never accept a browser-supplied path."""
    _query(name, previous, allow_empty=True)
    if not _local(exe):
        raise ValueError("Нужен установленный PoB 2. Можно также выбрать сохранённый XML.")
    path = exe.with_name("poe_api_response.json")
    try:
        if not _safe_directory(path.parent):
            raise ValueError(_NO_RESPONSE)
        info = path.lstat()
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or _linked(info)
                or not 0 < info.st_size <= MAX_JSON):
            raise ValueError(_NO_RESPONSE)
        data = _read_stable(path, info)
        if not data:
            raise ValueError(_NO_RESPONSE)
        modified, raw = data
        response = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique_object)
    except (OSError, ValueError, RecursionError):
        raise ValueError(_NO_RESPONSE) from None
    hero = response["character"] if isinstance(response, dict) and set(response) == {"character"} else None
    if (not isinstance(hero, dict) or hero.get("realm") != "poe2"
            or not isinstance(hero.get("name"), str) or not _NICK.fullmatch(hero["name"])
            or not isinstance(hero.get("passives"), dict)
            or not isinstance(hero.get("equipment"), list) or not isinstance(hero.get("skills"), list)
            or not isinstance(hero.get("class"), str) or type(hero.get("level")) is not int):
        raise ValueError(_NO_RESPONSE)
    if name and hero["name"] != name:
        raise ValueError("В PoB 2 импортирован другой герой. Проверь регистр ника и повтори импорт нужного персонажа.")
    # Skip account, inventory and metadata even when checking for changes.
    fields = ("class", "level", "passives", "equipment", "jewels", "skills", "deleted", "expired")
    character = {k: hero[k] for k in fields if k in hero}
    stamp = digest({"name": hero["name"], "character": character})
    meta = {"name": hero["name"], "digest": stamp, "sourceTime": modified // 1_000_000_000}
    return meta, None if previous == stamp else {"character": character}


def lookup(name: str, previous: str = "", *, folder=None) -> dict:
    """Select the most recently saved 1.0 character, preferring exact PoB hashes."""
    _query(name, previous)
    # ImportTab.lua hashes charData.name as-is. The digest is an identifier,
    # never authentication or proof of ownership.
    target = hashlib.sha1(name.encode("utf-8"), usedforsecurity=False).hexdigest()
    marker = target.encode("ascii")
    winner = None
    counts = {"hash": 0, "filename": 0}
    for path, modified, raw in _saves(folder):
        by_name = path.stem == name
        if not by_name and marker not in raw:
            continue
        try:
            source = raw.decode("utf-8-sig")
            if not source.lstrip().startswith("<"):
                continue
            # Validate the untrusted XML first, including its active tree and
            # size/depth limits. Only return the calculator's filtered export.
            clean = _prepare(source)
            if len(clean) > MAX_XML:
                continue
            imports = ET.fromstring(source).findall("Import")
        except (ValueError, ET.ParseError, LookupError):
            continue
        if len(imports) > 1:
            continue
        saved = imports[0].get("lastCharacterHash") if imports else None
        if saved == target:
            match = "hash"
        elif by_name and not saved:
            match = "filename"
        else:
            continue
        counts[match] += 1
        rank = (match == "hash", modified, str(path))
        if winner is None or rank > winner[0]:
            winner = (rank, path.name, match, clean)
    if winner is None:
        where = "выбранной папке" if folder is not None else "стандартной папке Builds"
        raise ValueError(f"В {where} нет подходящего сохранения PoB 2 с деревом 1.0. "
                         "Проверь регистр ника, сохрани импортированного персонажа через Ctrl+S "
                         "или выбери XML вручную.")
    _, filename, match, clean = winner
    digest = hashlib.sha256(clean).hexdigest()
    return {"build": "" if digest == previous else clean.decode("utf-8"),
            "digest": digest, "match": match, "matches": counts[match], "file": filename}
