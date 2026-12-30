"""HD texture patcher for re[in]comp (Windows, Global).

Converts HD texture packs and installs them in the player's cache on this PC.
The server is not changed.

Usage: put HD-Textures.cmd, HD-Textures.py and HD-Textures-checksums.json next to the
game's .exe, close the game and double-click HD-Textures.cmd. It asks for the folder with the packs
(UI.zip, Characters.zip and so on), which packs to add and whether to compress them.

How it works: the player converts each game file when it is first loaded and keeps
the result in a cache folder in .bunker-player/data. This script writes converted HD
files to that folder under the same names. No other game files are changed. When a
pack is removed, the player converts the original files again.

Cached files are named after the SHA-256 checksum of the original game file.
HD-Textures-checksums.json lists those checksums.

HD-Textures.cmd runs this file with the player's own Python, so Python does not have
to be installed.
"""
import collections
import contextlib
import ctypes
import hashlib
import json
import os
from pathlib import Path
import queue
import shutil
import signal
import subprocess
import sys
import threading
import time
import zipfile

HERE = Path(__file__).resolve().parent
PLAYER = HERE / ".bunker-player"
CACHE = None  # the player's cache folder, set at startup
RECORD = "hd-textures.txt"  # in the cache folder; installed files: name, type and MD5, pack ID
CHECKSUMS = HERE / "HD-Textures-checksums.json"
SMALL = 512 * 512  # pixels; textures up to this size are not compressed because the loss is most visible there
GROWTH = {"mixed": 1.9, "dxt": 1.1, "rgba": 3.7}  # approximate size of a converted pack relative to the pack
DXT_GROWTH = {"nier-hd-ui": 1.7, "nier-hd-story": 2}  # these have more textures that DXT leaves uncompressed
KINDS = {"mixed": "BC7", "dxt": "DXT", "rgba": "uncompressed"}
FOLDERS = "desktop-bundles-v2", "desktop-bundles-v3", "desktop-bundles-v4"  # HD files can be moved between these
SPARE = 3e9  # minimum free disk space in bytes
sys.path[:0] = [str(PLAYER / "game"), str(PLAYER / "pods" / "packages")]  # the player's converter and its libraries


# Conversion, run in worker processes

def unmask(raw, name):
    """Return the unmasked UnityFS bundle. The game masks the start of each file with a key made from its path."""
    if raw.startswith(b"UnityFS\0"):
        return raw
    chars = name.encode("ascii")
    key = bytearray(2 * len(chars))
    for i, c in enumerate(chars):
        key[2 * i], key[-1 - 2 * i] = c, c ^ 0xff
    h = 0xbb
    for b in key:
        h = ((h & 1) << 7 | h >> 1) ^ b
    size = 256 if raw[0] == 0x31 else len(raw)
    head = bytearray(b ^ key[i % len(key)] ^ h for i, b in enumerate(raw[:size]))
    head[0] = ord("U")
    out = bytes(head) + raw[size:]
    if not out.startswith(b"UnityFS\0"):
        raise ValueError("not a Unity bundle")
    return out


def blocks(data, w, h):
    """Pad RGBA data to whole 4x4 blocks by repeating the edge pixels."""
    wide, high = max(4, w + 3 & ~3), max(4, h + 3 & ~3)
    if (wide, high) == (w, h):
        return data, w, h
    rows = [data[y * w * 4:(y + 1) * w * 4] for y in range(h)]
    rows = [row + row[-4:] * (wide - w) for row in rows]
    return b"".join(rows + rows[-1:] * (high - h)), wide, high


def follow_main():
    """Exit this worker when the main process ends, even if it was killed."""
    main_process = os.getppid()
    if sys.platform == "win32":
        kernel = ctypes.WinDLL("kernel32")
        kernel.OpenProcess.restype = ctypes.c_void_p
        kernel.WaitForSingleObject.argtypes = ctypes.c_void_p, ctypes.c_uint32
        handle = kernel.OpenProcess(0x100000, False, main_process)  # SYNCHRONIZE
        if not handle:
            return
        kernel.WaitForSingleObject(handle, 0xFFFFFFFF)  # INFINITE
    else:
        while os.getppid() == main_process:
            time.sleep(0.2)
    os._exit(0)


def full_speed():
    """Opt this process out of power throttling. Windows slows it down when the window is not in focus."""
    if sys.platform == "win32":
        kernel = ctypes.WinDLL("kernel32")
        kernel.SetProcessInformation.argtypes = ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32
        state = (ctypes.c_uint32 * 3)(1, 1, 0)  # PROCESS_POWER_THROTTLING_STATE: version 1, EXECUTION_SPEED, off
        kernel.SetProcessInformation(-1, 4, state, ctypes.sizeof(state))  # this process, ProcessPowerThrottling


def worker():
    """Read jobs from stdin as JSON lines. Reply to each with the converted size or an error message.

    The result is left in a .part file, which the main process moves into the cache.
    """
    signal.signal(signal.SIGINT, signal.SIG_IGN)  # the main process handles Ctrl+C
    threading.Thread(target=follow_main, daemon=True).start()
    full_speed()
    answers, sys.stdout = sys.stdout, sys.stderr
    sys.dont_write_bytecode = True
    import desktop_bundles
    import etcpak
    plain, quality = desktop_bundles.convert_texture, etcpak.BC7CompressBlockParams()
    quality.init_linear_weights()  # equal channel weights, better for transparency and for normal and mask maps
    quality.m_perceptual = False
    quality.m_max_partitions = 1  # over three times as fast as the default of 64, with similar quality

    def convert(texture, *_):  # since 1.12.0 the player also passes its own compression setting
        """Convert to RGBA with the player's own code, then compress if selected."""
        if not plain(texture):
            return False
        width, height, faces = texture.m_Width, texture.m_Height, texture.m_ImageCount  # 6 faces for a cubemap
        if kind == "rgba" or kind == "mixed" and width * height * faces <= SMALL:
            return True
        if kind == "dxt" and (texture.m_MipCount < 2 or width % 4 or height % 4  # the same rules as the player
                              or texture.m_Name.startswith("Lightmap-") and texture.m_Name.endswith("_comp_light")):
            return True  # DXT gives dark lightmaps a green tint
        source, levels, at = bytes(texture.image_data), [], 0
        if kind == "mixed":
            texture.m_TextureFormat, compress = 25, lambda *level: etcpak.compress_bc7(*level, quality)  # BC7
        elif source[3::4].count(255) == len(source) // 4:
            texture.m_TextureFormat, compress = 10, etcpak.compress_bc1  # DXT1, no transparency
        else:
            texture.m_TextureFormat, compress = 12, etcpak.compress_bc3  # DXT5
        for _ in range(faces):
            for i in range(texture.m_MipCount):
                w, h = max(1, width >> i), max(1, height >> i)
                levels.append(compress(*blocks(source[at:at + w * h * 4], w, h)))
                at += w * h * 4
        texture.image_data = b"".join(levels)
        texture.m_CompleteImageSize = len(texture.image_data) // faces
        texture.save()
        return True

    desktop_bundles.convert_texture = convert
    packs, used = {}, 0
    for line in sys.stdin:
        pack, bundle, path, md5, name, kind = json.loads(line)
        size = 0
        part = CACHE / (name + ".part")
        try:
            if pack not in packs:
                packs[pack] = zipfile.ZipFile(pack)
            raw = packs[pack].read(f"bundles/{bundle}.assetbundle")
            size = len(raw)
            if hashlib.md5(raw).hexdigest() != md5:
                raise ValueError("corrupted in the pack")
            out = desktop_bundles.convert_bundle(unmask(raw, path), target=19)
            part.write_bytes(out)
            answer = len(out)
        except Exception as error:  # report it and continue with the next file
            part.unlink(missing_ok=True)
            answer = f"{path}: {error!r}"
        raw = out = None
        used = desktop_bundles.collect_bundle_cycles(used + 16 * size)  # frees memory once enough has been used
        print(json.dumps(answer), file=answers, flush=True)


def free_memory():
    if sys.platform != "win32":
        return os.sysconf("SC_AVPHYS_PAGES") * os.sysconf("SC_PAGE_SIZE")
    status = (ctypes.c_ulonglong * 8)(64)  # MEMORYSTATUSEX: [0] is the struct size, [2] is free physical memory
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
    return status[2]


def convert_all(jobs, sizes):
    """Yield (job, size or error message) as each job finishes, and None every half second while waiting."""
    todo = collections.deque(sorted(jobs, key=lambda job: -sizes[job[3]]))
    done, running, stopping, change = queue.Queue(), set(), False, threading.Condition()
    room, used = 0.6 * free_memory(), 0
    command = [sys.executable, __file__, "--worker", str(CACHE)]
    quiet = getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)  # keeps the PC responsive

    def need(job):
        return 16 * sizes[job[3]] + 2e8  # estimated memory use in bytes; a 104 MB file was measured at 1.7 GB

    def take():
        """Take the largest remaining file that fits in memory, or else the smallest one."""
        nonlocal used
        with change:
            while todo:
                for end, pop in ((0, todo.popleft), (-1, todo.pop)):
                    if not used or used + need(todo[end]) <= room:
                        used += need(todo[end])
                        return pop()
                change.wait()

    def feed():
        nonlocal used
        process = None
        while job := take():
            try:
                if not process:
                    with change:
                        if stopping:
                            return
                        process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                                   text=True, creationflags=quiet)
                        running.add(process)
                process.stdin.write(json.dumps(job) + "\n")
                process.stdin.flush()
                answer = json.loads(process.stdout.readline())
            except (OSError, ValueError):
                process, answer = None, f"{job[2]}: the converter process exited"
            if process and need(job) > 5e8:  # restart the worker to release the memory
                process.stdin.close()
                process.wait()
                process = None
            with change:
                used -= need(job)
                change.notify_all()
            done.put((job, answer))
        if process:
            process.stdin.close()

    try:
        for _ in range(min(len(jobs), max(1, (os.cpu_count() or 2) - 1))):
            threading.Thread(target=feed, daemon=True).start()
        for _ in jobs:
            while True:
                try:
                    yield done.get(timeout=0.5)  # without a timeout, Ctrl+C is not handled on Windows
                    break
                except queue.Empty:
                    yield None
    finally:
        with change:
            stopping = True
            todo.clear()
            change.notify_all()
        for process in running:
            process.kill()
            process.wait()


# Packs and installed files

def find_cache():
    """Return the cache folder the player uses."""
    import desktop_bundles
    folders = getattr(desktop_bundles, "CACHE_DIRECTORIES", None)
    if not folders:  # before 1.12.0
        return PLAYER / "data" / desktop_bundles.CACHE_DIRECTORY
    # Since 1.12.0 there are two, selected by Display > Texture compression in Pod Programs.
    try:
        host = json.loads((PLAYER / "data" / "launcher.json").read_text("utf-8")).get("serverHost") or ""
    except (OSError, ValueError, AttributeError):
        host = ""
    # With a server on another computer, the player uses that server's display settings instead.
    remote = host.strip().lower() not in ("", "localhost", "127.0.0.1")
    settings = PLAYER / "data" / ("remote" if remote else "") / "pods" / "display.conf"
    text = settings.read_text("utf-8", "replace") if settings.is_file() else ""
    return PLAYER / "data" / folders["texture_compression=off" not in text.replace(" ", "").splitlines()]


def read_record(folder=None):
    """Return the installed files as {name: [type and MD5, pack ID]}."""
    record = (folder or CACHE) / RECORD
    if not record.is_file():
        return {}
    rows = (line.split() for line in record.read_text().splitlines())
    return {row[0]: row[1:] for row in rows if len(row) == 3}


def install(source, name, row, record):
    """Move a converted file into the cache and record it."""
    from desktop_bundles import retry_shared_file
    # In this order, a stop at any point leaves the file missing, and it is converted again.
    retry_shared_file((CACHE / name).unlink, True)
    record.write(f"{name} {' '.join(row)}\n")
    retry_shared_file(os.replace, source, CACHE / name)


def move_installed():
    """Move the HD textures here if the player used another cache folder when they were added."""
    for old in sorted(CACHE.parent.glob("desktop-bundles-v*")):
        if old == CACHE:
            continue
        files = {name: row for name, row in read_record(old).items() if (old / name).is_file()}
        if files and not {CACHE.name, old.name} <= set(FOLDERS):
            print("This version of the player is newer than the patcher, so the installed HD textures were not moved to\n"
                  "its new cache folder. Check for a new version of the patcher.")
            return
        if files:
            print(f"The player now uses a different cache folder. Moving {len(files)} HD files to it...")
            try:
                with (CACHE / RECORD).open("a", buffering=1) as record:
                    for name, row in files.items():
                        install(old / name, name, row, record)
            except OSError as error:
                sys.exit(f"Not all files could be moved. Close the game and run this again. ({error})")
        (old / RECORD).unlink(missing_ok=True)


def find_packs(where):
    """Read the texture packs in a folder and its direct subfolders."""
    files = [where] if where.is_file() else sorted([*where.glob("*.zip"), *where.glob("*/*.zip")])
    from desktop_bundles import converted_cache_key
    known, packs = json.loads(CHECKSUMS.read_text()), []
    for file in files:
        try:
            with zipfile.ZipFile(file) as z:
                if "pack.json" not in z.namelist():
                    continue
                index = json.loads(z.read("pack.json"))
            if index["list_md5"] != known["list_md5"]:
                print(f"  Skipped {file.name}: it was made for a different version of the game files.")
                continue
            jobs, unknown = {}, 0
            for bundle, row in index["bundles"].items():
                original = known["originals"].get(row["path"])
                if original:
                    name = converted_cache_key(original + "-00000000") + ".winbundle"
                    jobs[name] = (str(file), bundle, row["path"], row["md5"], name)
                else:
                    unknown += 1
            packs.append({"id": index["id"], "name": index["name"], "jobs": jobs, "unknown": unknown,
                          "sizes": {row["md5"]: row["size"] for row in index["bundles"].values()}})
        except (zipfile.BadZipFile, KeyError, ValueError, OSError) as error:
            print(f"  Skipped {file.name}: it cannot be read. The download may be incomplete. ({error})")
    return packs


def label(job, kind):
    """Return the type and MD5 to record for a file."""
    # Files with lightmaps were first converted without the exception for them. The 2 marks the corrected ones.
    fixed = "2" if kind == "dxt" and job[2].startswith("3d)background)unique)") else ""
    return f"{kind}{fixed}-{job[3]}"


def missing(pack, kind):
    """Return the pack's files that are not installed in this format."""
    record, present = read_record(), set(os.listdir(CACHE))
    return [(*job, kind) for name, job in pack["jobs"].items()
            if name not in present or record.get(name) != [label(job, kind), pack["id"]]]


def state(pack):
    """Return the pack's status for the list."""
    todo = {kind: len(missing(pack, kind)) for kind in KINDS}
    kind = min(todo, key=todo.get)
    if not todo[kind]:
        return f"added ({KINDS[kind]})"
    return "not added" if todo[kind] == len(pack["jobs"]) else f"partly added ({KINDS[kind]})"


def space(packs, kind):
    total = 0
    for pack in packs:
        growth = DXT_GROWTH.get(pack["id"], GROWTH[kind]) if kind == "dxt" else GROWTH[kind]
        total += growth * sum(pack["sizes"][job[3]] for job in missing(pack, kind))
    return total


def gigabytes(size):
    return f"{max(1, round(size / 1e9))} GB" if size else "nothing"


def duration(seconds):
    minutes = round(seconds / 60)
    if seconds < 60:
        return f"{seconds:.0f} s"
    return f"{minutes // 60} h {minutes % 60} min" if minutes >= 60 else f"{minutes} min"


def free():
    return shutil.disk_usage(CACHE).free


@contextlib.contextmanager
def no_selection():
    """Turn off mouse selection in the console window. Selecting text there pauses the script."""
    if sys.platform != "win32":
        yield
        return
    kernel, mode = ctypes.WinDLL("kernel32"), ctypes.c_uint32()
    kernel.GetStdHandle.restype = ctypes.c_void_p
    kernel.GetConsoleMode.argtypes = ctypes.c_void_p, ctypes.c_void_p
    kernel.SetConsoleMode.argtypes = ctypes.c_void_p, ctypes.c_uint32
    console = kernel.GetStdHandle(-10)  # STD_INPUT_HANDLE
    found = kernel.GetConsoleMode(console, ctypes.byref(mode))
    if found:
        kernel.SetConsoleMode(console, mode.value & ~0x40 | 0x80)  # QUICK_EDIT_MODE off, EXTENDED_FLAGS on
    try:
        yield
    finally:
        if found:
            kernel.SetConsoleMode(console, mode.value)


def add(pack, kind):
    """Convert and install a pack. Return False if it stopped early."""
    jobs = missing(pack, kind)
    if not jobs:
        print(f"{pack['name']} is already added ({KINDS[kind]}).")
        return True
    for part in CACHE.glob("*.winbundle*.part"):  # left over from an interrupted run
        part.unlink(missing_ok=True)
    sizes = pack["sizes"]
    total, read = sum(sizes[job[3]] for job in jobs), 0
    start, shown = time.time(), 0
    count = written = in_a_row = turn = 0
    errors, stopped = [], ""
    print("Large files can take several minutes each. The percentage is by size, not number of files.")
    with (CACHE / RECORD).open("a", buffering=1) as record:
        results = convert_all(jobs, sizes)
        for result in results:
            if result:
                job, answer = result
                count, read = count + 1, read + sizes[job[3]]
                if isinstance(answer, int):
                    try:
                        install(CACHE / (job[4] + ".part"), job[4], [label(job, kind), pack["id"]], record)
                    except OSError as error:
                        answer = f"{job[2]}: {error}"
                if isinstance(answer, int):
                    written, in_a_row = written + answer, 0
                else:
                    errors.append(answer)
                    in_a_row += 1
            if time.time() - shown > 1 or count == len(jobs):
                shown, turn = time.time(), turn + 1
                left = f"about {(shown - start) * (total - read) / read / 60:.0f} min left" if read else "working"
                print(f"\r{'|/-'[turn % 3]} {pack['name']}: {100 * read / total:.0f}%, {count} of {len(jobs)} files, "
                      f"{written / 1e9:.1f} GB, {left}     ", end="", flush=True)
                if free() < SPARE and count < len(jobs):
                    stopped = "The disk is almost full."
            if in_a_row == 20:
                stopped = "20 files in a row failed."
            if stopped:
                results.close()
                break
    print()
    for error in errors[:10]:
        print("  Skipped", error)
    if len(errors) > 10:
        print(f"  and {len(errors) - 10} more")
    if pack["unknown"]:
        print(f"  {pack['unknown']} files in this pack are not supported and were skipped. "
              "The game uses the original textures for them.")
    if stopped:
        print(f"Stopped after {duration(time.time() - start)}. {stopped} "
              "Finished files are kept. Add the pack again to continue.")
        return False
    if errors:
        print(f"{pack['name']}: {count - len(errors)} of {len(jobs)} files added ({KINDS[kind]}) "
              f"in {duration(time.time() - start)}. Add the pack again to retry the others.")
    else:
        print(f"{pack['name']} added ({KINDS[kind]}) in {duration(time.time() - start)}.")
    return True


def remove(ids=None):
    """Remove the packs with these IDs, or all packs."""
    record, kept, count, failed = read_record(), {}, 0, 0
    for name, row in record.items():
        if ids is None or row[1] in ids:
            try:
                (CACHE / name).unlink(missing_ok=True)
                count += 1
                continue
            except OSError:  # in use by the game
                failed += 1
        kept[name] = row
    part = (CACHE / RECORD).with_suffix(".part")
    part.write_text("".join(f"{name} {' '.join(row)}\n" for name, row in kept.items()))
    os.replace(part, CACHE / RECORD)
    print(f"Removed {count} files. The game will use its original textures again.")
    if failed:
        print(f"{failed} files could not be removed because they are in use. Close the game and try again.")


# Prompts

def ask_packs():
    given = sys.argv[1] if len(sys.argv) > 1 else ""  # a folder dropped on this file
    while True:
        if not given:
            print("\nEnter the folder with your texture packs, or drag it into this window and press Enter.")
            if read_record():
                print("To remove all HD textures, type remove.")
            given = input("> ")
        where, given = given.strip().strip("\"'"), ""
        if where.lower() == "remove":
            remove()
            continue
        if not where:
            return []
        if not Path(where).exists():
            print("Folder not found.")
            continue
        print("Looking for packs...")
        packs = find_packs(Path(where))
        if packs:
            return packs
        print("No usable texture packs found in that folder.")


def choose(answer, packs):
    """Return the packs selected by an answer such as "1 3" or "all", or None if it is not valid."""
    words = answer.replace(",", " ").split()
    if words == ["all"]:
        return packs
    if len(words) == 1 and words[0].isdigit() and len(packs) < 10:
        words = list(words[0])  # 135 is 1 3 5
    if words and all(word.isdigit() and 1 <= int(word) <= len(packs) for word in words):
        return [packs[i] for i in sorted({int(word) - 1 for word in words})]
    return None


def ask_kind(packs):
    print(f"""
Compress the textures?

  1  BC7, needs about {gigabytes(space(packs, "mixed"))} (recommended)
     The usual texture compression for PC games. Compressed textures use a quarter
     of the video memory and less disk space, and the quality loss is very hard to
     see. Icons and other small images (up to 512x512) stay uncompressed, because
     the loss is most visible on those.

  2  DXT, needs about {gigabytes(space(packs, "dxt"))}
     What the player uses for its own textures since version 1.12.0. The smallest
     option, and takes about half as long as the others, but the quality loss is
     easier to see. Like in the player, some menu images and illustrations stay
     uncompressed.

  3  Uncompressed, needs about {gigabytes(space(packs, "rgba"))}
     Same image quality as the pack. Uses four times the video memory of BC7, which
     may cause stuttering on graphics cards with little memory.

To change this later, add the packs again and choose another option.
Type 1, 2 or 3, or press Enter for 1.""")
    while True:
        answer = input("> ").strip()
        if answer in ("", "1", "2", "3"):
            return list(KINDS)[int(answer or 1) - 1]
        print("Type 1, 2 or 3.")


UNDO = """
To remove the HD textures, close the game and run HD-Textures.cmd again:
  - Some packs: enter the folder with your packs, then type remove and their numbers.
  - All packs: type remove when asked for the folder. The packs are not needed.
The game will then use its original textures again."""


def main():
    global CACHE
    print("HD texture patcher for re[in]comp (Windows, Global)\nClose the game before continuing.")
    if not (PLAYER / "game" / "WindowsPlayer.exe").is_file():
        sys.exit("No game data found in this folder. Start the game once, then run this again.")
    if not CHECKSUMS.is_file():
        sys.exit(f"{CHECKSUMS.name} is missing. Put it in the same folder as this script.")
    CACHE = find_cache()
    CACHE.mkdir(parents=True, exist_ok=True)
    move_installed()
    packs = ask_packs()
    while packs:
        print()
        for i, pack in enumerate(packs, 1):
            print(f"  {i}  {pack['name']:<16} {sum(pack['sizes'].values()) / 1e9:5.1f} GB  {state(pack)}")
        print(f"\n{free() / 1e9:.0f} GB free on this disk.")
        print("To add packs, type their numbers (for example 1 3) or all.")
        print("To remove packs, type remove and their numbers (for example remove 1 3). Press Enter to exit.")
        answer = input("> ").strip().lower()
        if not answer:
            break
        taking = answer.startswith("remove")
        chosen = choose(answer.removeprefix("remove"), packs)
        if chosen is None:
            print("Type numbers from the list, or all.")
        elif taking:
            remove({pack["id"] for pack in chosen})
        else:
            kind = ask_kind(chosen)
            need = space(chosen, kind)
            if need and need > free() - SPARE:
                print(f"Not enough disk space. This needs about {gigabytes(need)}, "
                      f"and {SPARE / 1e9:.0f} GB must stay free.")
                if input("Type yes to add as many files as fit, or press Enter to go back: ").strip().lower() != "yes":
                    continue
            with no_selection():
                for pack in chosen:
                    if not add(pack, kind):
                        break
            if not any(missing(pack, kind) for pack in chosen):
                print("\nComplete. The HD textures are installed.")
            print(UNDO)
            return
    print("Done.")


if __name__ == "__main__":
    try:
        if sys.argv[1:2] == ["--worker"]:
            CACHE = Path(sys.argv[2])
            worker()
        else:
            main()
    except (KeyboardInterrupt, EOFError):
        print("\nStopped. Finished files are kept. Run this again to continue.", flush=True)
        os._exit(1)  # exit without waiting for threads; the workers stop by themselves
