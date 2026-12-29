#!/usr/bin/env python3
"""PineVoice kit: identify, back up, inspect, tune and flash a Pine64 PineVoice over USB.

  pv status                      what is on the USB port, and in which mode
  pv dump                        READ-ONLY copy of the whole flash (needs flashing mode)
  pv inspect FILE [--ref FILE]   what a copy holds: wake word, settings, differences from a reference
  pv console [-s SECS]           record the speaker's log to a file and show a filtered view
  pv micgain                     show the microphone gain registers
  pv micgain DB                  set digital microphone gain (0-48 dB) until the next restart
  pv flash-media FILE            WRITES the wake-word partition only (a media image, or a full copy to take it from)
"""
import argparse, configparser, datetime, hashlib, json, os, re, shutil, subprocess, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
BACKUPS = Path(os.environ.get("PV_BACKUPS", Path.home() / "pinevoice-backup"))
CFG = HERE / "pine64_eflash_loader_cfg.ini"
FLASH_SIZE = 0x1000000
# From boards/bl606p_pinevoice_e907/configs/partition.toml in Pine64's SDK
PARTS = {"boot2": (0x0, 0xE000), "table": (0xE000, 0x2000), "firmware": (0x10000, 0x76C000),
         "mfg": (0x77C000, 0x76C000), "media": (0xEE8000, 0xB8000),
         "settings": (0xFA0000, 0x2000), "factory": (0xFA2000, 0x1000), "user": (0xFA3000, 0x5D000)}
FACTORY_SHA = "cd4d6b394fcaa8893b52595898ad8ea8d7d17e09e34c6f82e7bc0445bc91ae2b"
# sha256 of the model -> (name, minimum working memory measured with pepa-pinevoice's arena probe)
MODELS = {"3bc32c76de0841b49871297dbe7f8f23e362e763bd79bfcccd3ce28457054333": ("Oye Pepa! v2", 42896),
          "21a7976add39ee24ec96c63d96b7aaa18e24d1d9824b963e451da8feb4b78b77": ("Hey Jarvis (stock)", 19392)}
# Settings that must hold before the flash tool runs. The tool's own defaults differ.
REQUIRED = {("EFUSE_CFG", "burn_en"): "false", ("EFUSE_CFG", "factory_mode"): "false",
            ("FLASH_CFG", "decompress_write"): "false", ("LOAD_CFG", "erase"): "1"}


def die(msg):
    sys.exit("STOP: " + msg)


def sha(b):
    return hashlib.sha256(b).hexdigest()


# ---------- USB ----------
def find_port():
    """Return (device, mode); mode is 'console', 'flashing' or 'unknown'."""
    from serial.tools import list_ports
    hits = []
    for p in list_ports.comports():
        if p.vid == 0xFFFF and p.pid == 0xFFFF:
            text = " ".join(str(x) for x in (p.product, p.manufacturer, p.description) if x)
            mode = "console" if "PineVoice" in text else "flashing" if "Cherry" in text else "unknown"
            hits.append((p.device, mode, text))
    if len(hits) > 1:
        die("more than one candidate on USB: " + ", ".join(f"{d} ({t})" for d, _, t in hits))
    return hits[0][:2] if hits else (None, None)


def cmd_status(_):
    dev, mode = find_port()
    if not dev:
        print("No PineVoice on USB. Check the power and use a data cable, not a power-only one.")
        return 1
    print(f"{dev}: " + {"console": "running normally, console available",
                        "flashing": "in flashing mode",
                        "unknown": "right USB ID, unfamiliar name"}[mode])
    return 0


def need_flashing():
    dev, mode = find_port()
    if mode == "flashing":
        return dev
    print("Put the PineVoice in flashing mode:\n"
          "  1. Unplug it.\n  2. Hold the center ring button.\n"
          "  3. Plug it back in, still holding, for about 3 seconds.\nWaiting up to 3 minutes...")
    end = time.time() + 180
    while time.time() < end:
        dev, mode = find_port()
        if mode == "flashing":
            time.sleep(0.5)
            return dev
        time.sleep(0.3)
    die("flashing mode never showed up. Nothing was read or written.")


# ---------- Bouffalo tool ----------
def tool_dir():
    import importlib.util
    spec = importlib.util.find_spec("bflb_iot_tool")
    if not spec:
        die("flash tool missing. Run ./setup.sh")
    return Path(spec.origin).parent


def check_cfg(path):
    c = configparser.ConfigParser(strict=False, interpolation=None)
    c.read(path)
    for (s, k), want in REQUIRED.items():
        got = c.get(s, k, fallback="(missing)").strip()
        if got != want:
            die(f"unsafe flash tool setting {s}/{k} = {got}, expected {want}. Nothing was run.")


def run_tool(args, log, timeout):
    """Run Bouffalo's tool with Pine64's settings. Returns its output; its exit code means nothing."""
    if any(a.startswith("--efuse") or a.startswith("--erase") for a in args):
        die("this kit never writes chip fuses or erases the whole chip.")
    dst = tool_dir() / "chips/bl606p/eflash_loader/eflash_loader_cfg.ini"
    shutil.copyfile(CFG, dst)
    check_cfg(dst)
    work = log.parent / (log.stem + ".work")
    work.mkdir(parents=True)
    cmd = [sys.executable, "-m", "bflb_iot_tool", "--chipname=bl606p", "--interface=uart", "--baudrate=2000000"] + args
    with open(log, "w") as f:
        f.write(" ".join(cmd) + "\n")
        f.flush()
        try:
            subprocess.run(cmd, cwd=work, stdout=f, stderr=subprocess.STDOUT, timeout=timeout)
        except subprocess.TimeoutExpired:
            die(f"the flash tool ran out of time. Log: {log}")
    check_cfg(dst)
    return log.read_text(errors="replace"), work


def stamp():
    return datetime.datetime.now().strftime("%Y%m%d-%H%M%S")


def cmd_dump(_):
    BACKUPS.mkdir(parents=True, exist_ok=True)
    os.chmod(BACKUPS, 0o700)
    dev = need_flashing()
    name = f"pinevoice-full-{stamp()}"
    log = BACKUPS / f"{name}.log"
    print("Reading the whole flash. Nothing is written to the speaker...")
    raw = tool_dir() / "flash.bin"  # version 1.10.0 always saves here, whatever folder it runs in
    raw.unlink(missing_ok=True)
    _, work = run_tool([f"--port={dev}", "--read", "--start=0x0", "--end=0xFFFFFF"], log, 900)
    shutil.rmtree(work)
    size = raw.stat().st_size if raw.exists() else 0
    if size != FLASH_SIZE:
        raw.unlink(missing_ok=True)
        die(f"got {size:,} bytes, expected {FLASH_SIZE:,}. No copy kept. Log: {log}")
    out = BACKUPS / f"{name}.bin"
    shutil.move(raw, out)
    os.chmod(out, 0o600)
    digest = sha(out.read_bytes())
    (BACKUPS / f"{name}.bin.sha256").write_text(f"{digest}  {out.name}\n")
    print(f"Saved {out}\nIt can hold your Wi-Fi password: keep it off GitHub.\n")
    return inspect(out, None)


# ---------- Looking inside ----------
def read_media(media):
    """Return {path: bytes} from the littlefs wake-word partition."""
    from littlefs import LittleFS
    fs = LittleFS(block_size=4096, block_count=len(media) // 4096, mount=False)
    fs.context.buffer = bytearray(media)
    fs.mount()
    files = {}
    for root, _, names in fs.walk("/"):
        for n in names:
            p = root.rstrip("/") + "/" + n
            with fs.open(p, "rb") as f:
                files[p] = f.read()
    return files


def wake_word(files):
    """Describe the model the firmware will load. Returns (ok, lines)."""
    j = next((v for k, v in files.items() if k.endswith("/hey_jarvis.json")), None)
    t = next((v for k, v in files.items() if k.endswith("/hey_jarvis.tflite")), None)
    if j is None or t is None:
        return False, ["the two files the firmware loads (hey_jarvis.json and .tflite) are missing"]
    try:
        m = json.loads(j)
        mic = m["micro"]
        cutoff, arena = float(mic["probability_cutoff"]), int(mic["tensor_arena_size"])
        int(mic["feature_step_size"]), int(mic["sliding_window_size"])
    except (ValueError, KeyError, TypeError) as e:
        return False, [f"the model description is unreadable ({e!r}), so the wake word can't load"]
    name, need = MODELS.get(sha(t), ("unknown model", None))
    lines = [f"wake word: {m.get('wake_word')!r} · model file: {name}, {len(t):,} bytes",
             f"cutoff {cutoff} · working memory {arena:,} bytes"]
    if need is None:
        lines.append("working memory needed: not measured for this model")
        return True, lines
    ok = arena >= need
    lines.append(f"working memory needed: {need:,} bytes -> " + ("fits" if ok else "TOO SMALL, this wake word can't load"))
    return ok, lines


def inspect(path, ref):
    data = Path(path).read_bytes()
    if len(data) == PARTS["media"][1]:
        ok, lines = wake_word(read_media(data))
        print("Wake-word partition image\n  " + "\n  ".join(lines))
        return 0 if ok else 2
    if len(data) != FLASH_SIZE:
        die(f"{path} is {len(data):,} bytes: not a full copy or a wake-word image.")
    print(f"{Path(path).name}\n  sha256 {sha(data)}")
    print("  " + ("identical to the factory copy of 9 Nov 2026" if sha(data) == FACTORY_SHA
                  else "not identical to the factory copy of 9 Nov 2026 (saved settings alone can cause that)"))
    s, n = PARTS["media"]
    try:
        _, lines = wake_word(read_media(data[s:s + n]))
    except Exception as e:
        lines = [f"wake-word partition unreadable: {e!r}"]
    print("  " + "\n  ".join(lines))
    s, n = PARTS["firmware"]
    print("  firmware has the USB console: " + ("yes" if b"PineVoice Console" in data[s:s + n] else "no"))
    if ref:
        r = Path(ref).read_bytes()
        if len(r) != FLASH_SIZE:
            die("the reference is not a full copy.")
        print(f"\nCompared with {Path(ref).name}:")
        for k, (s, n) in PARTS.items():
            print(f"  {k:9} " + ("same" if data[s:s + n] == r[s:s + n] else "DIFFERENT"))
    return 0


# ---------- Console ----------
NOISE = re.compile(r"_aui_recv|channel_pwr_comp|Now chan|mmsp|^\[RX\]")


def open_console():
    import serial
    dev, mode = find_port()
    if mode != "console":
        die("the console isn't there. The speaker must be running normally (check with: pv status).")
    s = serial.Serial(dev, 2000000, timeout=0.2, write_timeout=2)
    s.dtr = s.rts = True  # the firmware ignores the port unless both are set
    return s


def cmd_console(a):
    BACKUPS.mkdir(parents=True, exist_ok=True)
    log = BACKUPS / f"console-{stamp()}.log"
    os.close(os.open(log, os.O_CREAT | os.O_WRONLY, 0o600))
    s = open_console()
    print(f"Recording {a.seconds} s to {log}. Ctrl-C stops early.")
    end, buf, hidden = time.time() + a.seconds, b"", 0
    with open(log, "wb") as f:
        try:
            while time.time() < end:
                chunk = s.read(4096)
                f.write(chunk)
                buf += chunk
                *lines, buf = buf.split(b"\n")
                for l in lines:
                    t = "".join(c for c in l.decode("utf-8", "replace") if c.isprintable()).strip()
                    if NOISE.search(t):
                        hidden += 1
                    elif t:
                        print(time.strftime("%H:%M:%S ") + t[:200])
        except KeyboardInterrupt:
            pass
    s.close()
    print(f"Done. {hidden} repeated noise lines hidden here, kept in the log.")
    return 0


GAIN_REG = {1: 0x20055408, 2: 0x20055410, 3: 0x20055418}


def talk(s, cmd, raw, seconds=1.2):
    """Send one console command and return what came back, noise included."""
    s.write(cmd.encode() + b"\r\n")
    out, end = b"", time.time() + seconds
    while time.time() < end:
        out += s.read(4096)
    raw += b"\n>>> " + cmd.encode() + b"\n" + out
    return out.decode("utf-8", "replace")


def read_gain(s, ch, raw):
    """Read one gain register in dB. The short memory read survives the log noise best; micgain is the fallback."""
    for cmd, pattern in [(f"p {GAIN_REG[ch]:#x} 1 4", rf"{GAIN_REG[ch]:x}:\s*(?:0x)?([0-9a-fA-F]{{8}})\b")] * 3 + \
                        [("micgain", rf"mic d ch{ch} reg:\S+ ---> 0x([0-9a-fA-F]{{8}})\b")] * 2:
        hit = re.search(pattern, talk(s, cmd, raw), re.I)
        if hit:
            v = int(hit[1], 16) >> 13 & 0x1FF
            return (v - 512 if v > 255 else v) / 2
    return None


def cmd_micgain(a):
    if a.db is not None and not 0 <= a.db <= 48:
        die("choose 0 to 48 dB.")
    raw = bytearray()
    s = open_console()
    print("Asking the speaker (up to 20 seconds)...")
    talk(s, "", raw, 1.5)  # the speaker drops input that arrives while the port is still opening
    got = {}
    for _ in range(3):
        if a.db is not None:
            for ch in (1, 2):
                talk(s, f"micgain digital {ch} {a.db}", raw, 0.4)
        got = {ch: read_gain(s, ch, raw) for ch in (1, 2)}
        if a.db is None or got[1] == a.db or got[1] is None:
            break
    s.close()
    if got[1] is None:
        BACKUPS.mkdir(parents=True, exist_ok=True)
        log = BACKUPS / f"micgain-{stamp()}.log"
        log.write_bytes(raw)
        os.chmod(log, 0o600)
        text = "".join(c if c.isprintable() or c == "\n" else "" for c in raw.decode("utf-8", "replace"))
        rows = [r.strip()[:160] for r in text.split("\n") if r.strip()]
        quiet = [r for r in rows if not NOISE.search(r)]
        print(f"The gain could NOT be read, so treat it as unknown. {len(raw):,} bytes came back, "
              f"{len(rows) - len(quiet)} noise lines hidden.\n" + "\n".join(quiet[:25]) + f"\nFull reply: {log}")
        return 1
    for ch, v in got.items():
        print(f"channel {ch}: " + ("could not be read" if v is None else f"{v:+.1f} dB digital"))
    if a.db is not None:
        if got[1] != a.db:
            die(f"asked for {a.db} dB, but the speaker reports {got[1]:+.1f} dB.")
        print("Set until the next restart. The wake word listens to channel 1.")
    return 0


# ---------- Writing ----------
def cmd_flash_media(a):
    data = Path(a.file).read_bytes()
    start, size = PARTS["media"]
    if len(data) == FLASH_SIZE:
        data = data[start:start + size]
    if len(data) != size:
        die(f"{a.file} is neither a wake-word image nor a full copy.")
    ok, lines = wake_word(read_media(data))
    print("About to write the wake-word partition only:\n  " + "\n  ".join(lines))
    if not ok:
        die("this wake word can't load on the PineVoice. Nothing was written.")
    good = [p for p in sorted(BACKUPS.glob("pinevoice-full-*.bin")) if p.stat().st_size == FLASH_SIZE]
    if not good:
        die(f"no full copy in {BACKUPS}. Run: pv dump")
    print(f"  newest full copy: {good[-1].name}")
    if input("Type FLASH to write it, anything else to cancel: ").strip() != "FLASH":
        print("Cancelled. Nothing was written.")
        return 1
    dev = need_flashing()
    log = BACKUPS / f"flash-media-{stamp()}.log"
    img = BACKUPS / f"{log.stem}.bin"
    img.write_bytes(data)
    out, work = run_tool([f"--port={dev}", "--single", f"--addr={start:#x}", f"--firmware={img}"], log, 600)
    shutil.rmtree(work)
    told = re.findall(r"sha256 caled by dev:\s+([0-9a-f]{64})", out)
    if re.search(rf"to 0x{start:08X}\b", out) and told and told[-1] == sha(data):
        print(f"Written, and the speaker's own checksum matches.\nLog: {log}\nUnplug it, wait 5 seconds and plug it back in.")
        return 0
    die(f"NOT confirmed: the speaker's checksum didn't match or never came. Read {log} before trying again.")


def cmd_selfcheck(_):
    check_cfg(CFG)
    import serial, littlefs  # noqa: F401
    r = subprocess.run([sys.executable, "-m", "bflb_iot_tool", "--chipname=bl606p", "--help"], capture_output=True, text=True)
    if "--chipname" not in r.stdout:
        die("the flash tool doesn't start:\n" + (r.stderr or r.stdout)[-1500:])
    print("Kit ready. Pine64's safe settings are in place. Next: ./pv status")
    return 0


def main():
    p = argparse.ArgumentParser(prog="pv", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest="cmd", required=True, metavar="command")
    s.add_parser("status").set_defaults(f=cmd_status)
    s.add_parser("dump").set_defaults(f=cmd_dump)
    q = s.add_parser("inspect"); q.add_argument("file"); q.add_argument("--ref"); q.set_defaults(f=lambda a: inspect(a.file, a.ref))
    q = s.add_parser("console"); q.add_argument("-s", "--seconds", type=int, default=60); q.set_defaults(f=cmd_console)
    q = s.add_parser("micgain"); q.add_argument("db", type=int, nargs="?"); q.set_defaults(f=cmd_micgain)
    q = s.add_parser("flash-media"); q.add_argument("file"); q.set_defaults(f=cmd_flash_media)
    s.add_parser("selfcheck").set_defaults(f=cmd_selfcheck)
    a = p.parse_args()
    sys.exit(a.f(a))


if __name__ == "__main__":
    main()
