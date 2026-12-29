# pepa-pinevoice

Putting the **Oye Pepa!** wake word on a Pine64 **PineVoice** smart speaker, and keeping the record of how the unit behaves as a Pepa voice satellite.

Status (2026-12-29): the unit answers to **"Oye Pepa!"** and completes conversations through production Home Assistant. It runs our 2026-11-09 firmware build with the full 137,984-byte model, a 48,000-byte tensor arena and cutoff 0.9. Tested only at +40 dB microphone gain, which a restart resets to 0 dB (see docs/bench-log.md). Flashing works from a Mac with [tools/mac-kit](tools/mac-kit).

## What this repo is

A thin wrapper around `pine64/pinevoice_smartspeaker_sdk` (pinned, not forked): scripts to fetch the model, drop it into the SDK's filesystem image, build, flash and undo. Plus the findings and an append-only bench log. The SDK itself goes in `vendor/` and is gitignored.

## The finding that makes this small

The wake-word model is **not compiled into the firmware**. The C906 core opens `/mnt/hey_jarvis.json` and `/mnt/hey_jarvis.tflite` at startup, from a littlefs partition built out of `solutions/pinevoice_fw_e907/data/mnt/`. The Oye Pepa! model is already in the same format (ESPHome microWakeWord manifest + `.tflite`). Details and file references: [docs/how-it-works.md](docs/how-it-works.md).

## Steps

```sh
scripts/fetch-model.sh                # models/oye_pepa.{json,tflite} from ai-for-aging.org, checks the 4 required fields
scripts/prepare.sh                    # pinned SDK -> vendor/, stock model backed up, Oye Pepa! put in the hey_jarvis slot
scripts/build.sh                      # Docker (linux/amd64) -> generated/littlefs.bin + firmware zip
scripts/dump-flash.sh                 # READ-ONLY full 16 MiB dump = rollback image. Do this BEFORE flashing
PORT=/dev/ttyACM0 scripts/flash.sh    # x86-64 Linux host with the unit on USB; see the script header
scripts/restore-stock.sh              # back to Hey Jarvis (then build + flash again)
```

Options: `fetch-model.sh --cutoff 0.95` lowers the detection threshold in the flashed copy. `fetch-model.sh` also sets the tensor arena from `config/arena.tsv` (48000 for Oye Pepa!; the upstream manifest's 30000 is too small for this firmware), and `--arena N` overrides it. For a model not in that table, run `scripts/probe-arena.sh` after `prepare.sh` to measure it. `prepare.sh --rename` patches the C906 loader to use `oye_pepa.*` filenames instead of hijacking the Jarvis slot. `prepare.sh --label` patches `wyoming.c` so the satellite advertises "oye pepa". Start without either.

## From a Mac: tools/mac-kit

Identifies, backs up, inspects, tunes and flashes the wake word over USB, without Docker or a Linux host. Building firmware still needs the steps above.

```sh
cd tools/mac-kit && ./setup.sh        # finds Python 3.12 or 3.11, or fetches a private one with uv
./pv status                           # on USB? running normally or in flashing mode?
./pv dump                             # READ-ONLY full copy to ~/pinevoice-backup
./pv inspect COPY.bin --ref OTHER.bin # which wake word it holds, whether it can load, what differs
./pv micgain 40                       # digital microphone gain, until the next restart (firmware with the USB console)
./pv flash-media IMAGE_OR_COPY.bin    # writes the wake-word partition only, after you type FLASH
./test/run-tests.sh                   # simulated PineVoice, no hardware (Linux)
```

- It pins `bflb-iot-tool` 1.10.0 and replaces that tool's default settings with Pine64's own file (`pine64_eflash_loader_cfg.ini`, copied from the pinned SDK). The tool's defaults have chip fuse writing (`burn_en`) and compressed writes switched on; the kit stops if either is on.
- Python 3.13 and later cannot run the tool: it imports `telnetlib`, which 3.13 removed.
- It refuses to write without a full copy in `~/pinevoice-backup`, or when a known model needs more working memory than its manifest gives. It reports success only when the speaker's own checksum matches.

## Before flashing

- **Where to flash from.** The Bouffalo flash tool in the SDK is `bflb_iot_tool-ubuntu`, a Linux binary, and the YoC build also calls it. Build and flash on an x86-64 Linux host. Docker Desktop on a Mac cannot pass the USB serial port through. To change only the wake word from a Mac, use `tools/mac-kit`.
- **Bootloader mode.** Power off, hold the center ring button, power on, start the flash within seconds.
- **`full` matters.** `flash.sh` without `full` flashes firmware only, so the model would not change. `scripts/flash.sh` always passes it.
- **Take the rollback image first.** `scripts/dump-flash.sh` reads the whole 16 MiB flash (0x000000-0xFFFFFF) to `~/pinevoice-backup/pinevoice-full-<timestamp>.bin` plus a `.sha256`, and keeps it only if it is exactly 16,777,216 bytes. It writes nothing to the unit. Take two dumps (bootloader mode again in between) and compare the hashes. Done on 2026-11-09: both matched (see docs/bench-log.md). The image can contain Wi-Fi credentials: it lives outside the repo and `.gitignore` also excludes `backups/` and `*.bin`. `restore-stock.sh` only restores the stock model file in the build tree; it is not the same as rolling the unit back from the dump. Writing the dump back to the unit has not been tried (see docs/how-it-works.md, "Reading the flash").

## Unknowns

- Model size: `oye_pepa.tflite` is 137,984 bytes (stock Jarvis: 52,272). Media partition is 753,664 bytes and the built `littlefs.bin` fills exactly that size, with the model inside (see docs/how-it-works.md, "Checking the built image").
- `tensor_arena_size`: the upstream 30000 is too small (measured minimum 42,896 bytes), so the PineVoice cannot load the model with it; `fetch-model.sh` writes 48000. Not checked: whether the C906 heap has room for it plus the 138 KB model buffer. A load failure shows on the C906 console as `Failed to init model: -2` (see docs/how-it-works.md, "Tensor arena").
- Cutoff 0.99 is strict. The July deployment record already treats false-rejects as the real problem. Lower it here with `--cutoff`; no retrain needed.
- Licensing and provenance of the trained model are still open in the Notion deployment record.

## Layout

```
scripts/   fetch-model, prepare, probe-arena, build, dump-flash, flash, restore-stock
config/    arena.tsv: measured tensor arena per model (sha256)
tools/     arena-probe: loads a model the way the C906 firmware does and finds its minimum arena
           mac-kit: identify, back up, inspect, tune and flash the wake word from a Mac
patches/   optional patches against the SDK submodules (verified to apply to the pinned commits)
models/    downloaded model + stock backup (gitignored)
docs/      how-it-works.md, bench-log.md (append-only)
vendor/    pinned SDK checkout (gitignored)
```

Pinned SDK: `96197109949da77da3617817714c8dc05108f390` (submodules: c906 `455aeb7`, e907 `589cd99`, microwakeword-c `8d27a18`).
