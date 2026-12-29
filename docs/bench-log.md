# Bench log

Append-only. Corrections go in a new entry, not in edits to an old one.

## 2026-11-09: arrival, HA integration, plan

**State found (read from prod HA, no changes made).**
- Wyoming config entry "PineVoice" at 192.168.15.103:10700, loaded; device in area guest_room.
- Entities: `assist_satellite.pinevoice`, `select.pinevoice_assistant` (PepaV6.1), `select.pinevoice_noise_suppression_level` (medium), `select.pinevoice_finished_speaking_detection` (default), `switch.pinevoice_mute` (off), `number.pinevoice_mic_volume` (5.5), `number.pinevoice_auto_gain` (0). No wake-word entity: detection is on the device.
- One "Unable to get info from 192.168.15.103:10700" error from the Wyoming coordinator at about 12:21 local, during first poking.
- Satellite state history 12:20-12:29 local: several idle/responding cycles, then one listening -> processing -> idle in about 12 s with no responding state.

**José's observation, 13:17.** Works, apparently through the hardware button only. Stock wake word is "Hey Jarvis"; the Pine64 docs mention no other.

**Decision.** No detailed acceptance testing. The unit goes in the guest room for his son's visit the following week as the real-use test. First goal: get Oye Pepa! onto it.

**Findings.** Model is loaded at runtime from littlefs, not compiled in (docs/how-it-works.md). Existing Oye Pepa! manifest (served from ai-for-aging.org) has all four fields the loader needs: cutoff 0.99, window 5, step 10, arena 30000.

**Next.** fetch-model, prepare, build, flash. Then: say "Oye Pepa", watch `assist_satellite.pinevoice` states in HA, and check the serial console on boot for the model-load lines.

**Prior context.** The July deployment record (Notion, "microWakeWord — Oye Pepa! Deployment Record (2026-07-28)") covers training, the Satellite1 and Voice PE deployments, and the pending bed test. PineVoice would be a fourth unit; its entry in that record is not written yet.

## 2026-11-09 (evening): flash tool proven, rollback image planned

**Host.** mm2010 (Debian 13, x86-64) at 192.168.10.4, flash tool from the pinned SDK checkout. The first cable was power-only and showed nothing on USB. With a known-good data cable the unit enumerates in bootloader mode as `ffff:ffff CherryUSB CDC` on `/dev/ttyACM0`.

**Read-only test, 18:15 local.** Read 0x0-0xFFF. Handshake OK, flash JEDEC `ef601880`, size `0x01000000`, `Read 4096/4096`, `[All Success]`, exit 0, then the CPU reset and a cosmetic `[Errno 5]`. Output was `flash.bin` (4096 bytes, starts with the `BFNP` boot header) in the tool's working directory, not in `--outdir`. Details in docs/how-it-works.md, "Reading the flash".

**Correction to the earlier plan.** I first looked for the read data in `--outdir` and found nothing; it was in `flashtool/flash.bin`. The tool also resets the chip after each read, so every attempt needs bootloader mode again.

**State.** No rollback image yet. `scripts/dump-flash.sh` written (read-only, keeps the file only if it is exactly 16,777,216 bytes). Not run at the time of this entry. Nothing has been flashed. The Docker build of the Oye Pepa! image was still compiling.

**Next.** Dump twice and compare sha256, then check `littlefs.bin` contains the Oye Pepa! files, then flash only with José's go-ahead.

**Addendum, 18:24 local.** The Docker build finished. Outputs: `firmware_9619710994.zip` (1,658,956 bytes) and `generated/littlefs.bin` (753,664 bytes, the size of the media partition). Whether the Oye Pepa! files are inside `littlefs.bin` has not been checked yet. This supersedes "still compiling" above.

## 2026-11-09 19:08-19:14: rollback image taken

Two full read-only dumps of the unit's flash (0x000000-0xFFFFFF), each 16,777,216 bytes, taken one power-cycle apart (19:08:30 and 19:13:46, about 6 s each). Both have sha256 `cd4d6b394fcaa8893b52595898ad8ea8d7d17e09e34c6f82e7bc0445bc91ae2b` and `cmp` reports them identical. Kept on mm2010 as `~/pinevoice-backup/pinevoice-full-20261109-190830.bin` and `...-191346.bin` (not in the repo; may contain Wi-Fi credentials).

Contents checked by byte search: `BFNP` boot header at 0x0; littlefs in the media partition at 0xEE8000 with stock `hey_jarvis.json` (0xF1F748) and `hey_jarvis.tflite` (0xF1F248) and no `oye_pepa` files; the string "hey jarvis" at 0x1E51F4. This is the stock state.

An earlier attempt at 19:06 failed with `BFLB IMG LOAD SHAKEHAND FAIL` because the unit was not in bootloader mode even though `/dev/ttyACM0` was listed. Nothing was written to the unit.

Still not verified: restoring the dump onto the unit. Nothing has been flashed.

**Addendum, 19:16 local: built image checked.** `data/mnt/hey_jarvis.tflite` equals `models/oye_pepa.tflite` byte for byte, and the JSON in the image is the Oye Pepa! manifest. Sampling 64-byte windows of the model against `generated/littlefs.bin` found 272 of 275; the stock Jarvis model matched 22 of 104 (probably bytes the two models share). Not a full unpack: mm2010 has no pip, so no littlefs reader was available. A first attempt to count the model as a contiguous run failed, which is expected because littlefs splits files across blocks with pointer bytes. Open decision before flashing: keep cutoff 0.99 or rebuild at 0.95. Nothing flashed.

## 2026-11-09 19:46: rebuild at cutoff 0.97

José chose 0.97 (between the trained 0.99 and the 0.95 I suggested). Done with `fetch-model.sh --cutoff 0.97`, `prepare.sh`, `build.sh`; build finished 19:46 (about 19 minutes, a full recompile each time).

- `generated/littlefs.bin`: 753,664 bytes, sha256 starts `1522d4c68cc461e1` (the 0.99 image started `05ca445538b29946`). `firmware_9619710994.zip`: 1,658,959 bytes.
- Compared with the 0.99 image: 411 bytes differ, all in three 4 KB blocks (0, 55, 100): the filesystem metadata and the JSON block.
- `.tflite` unchanged (sha256 starts `3bc32c76de0841b4`); 272 of 275 sampled model windows present. The JSON in the image says `"probability_cutoff": 0.97` and the `0.99` text is gone.
- `fetch-model.sh --cutoff` rewrites the manifest with `json.dumps`, so the `author` field now holds `\u00e9` escapes instead of a literal e-acute and the file is indented. The loader only reads the four numeric `micro` fields, so this should not matter; the boot log will confirm.

Nothing flashed yet.

## 2026-11-09 20:04-20:49: flashed, wake word never fires

**Flash 1, 20:06 (cutoff 0.97).** Firmware, partition table, mfg and media written and each verified on the device (media sha256 `1522d4c6...`). The unit rebooted, rejoined Wi-Fi by itself (no reprovisioning), answered ping, port 10700 open, `assist_satellite.pinevoice` idle. José: 5 attempts at "Oye Pepa" with simple commands, no response of any kind. HA logbook: nothing.

**Button check, 20:19.** Center button still starts a full pipeline (listening, processing, responding, idle in HA). The flash did not break the speech path.

**Flash 2, 20:21 (probe, cutoff 0.5).** Only `littlefs.bin` regenerated (`product lfs` in the SDK container: seconds instead of a 19-minute rebuild); media sha256 `9c2f0352...` verified. Still no trigger of any kind; HA shows only the button session.

**Key fact from José.** Stock "Hey Jarvis" never worked either, on the factory firmware, right after unboxing. The HA device page has no wake-word section; that is expected for a Wyoming satellite that detects on the device (Satellite1 and Voice PE expose wake-word selects because they run ESPHome). In `wyoming.c` a detection either starts a pipeline (HA logbook shows listening) or, if HA is not connected, plays `wsat-is-disconnected.opus`. Neither happened, so the device is not detecting anything. Some other `wsat_wake_detection()` errors would be silent; not ruled out.

**Stock-Jarvis reflash: prepared, then dropped.** `restore-stock.sh` plus an lfs repack put the stock files back in the image (103/104 sampled windows), and a flash watcher was armed at 20:26. Disarmed at 20:41 without flashing, because Jarvis is already known to fail on this unit. The unit is still on the 0.5 Oye Pepa image; the build tree now holds the stock model. Gotcha: `pkill -f <script>` run over the remote shell also kills that shell when its own command line contains the script name.

**Console, 20:41-20:45.** 200 s capture of the USB console (2,000,000 baud) while José said "Oye Pepa", "Hey Jarvis", talked, and pressed the button. The log is flooded and garbled by one warning repeated continuously: `codec_input.c _aui_recv 133`. That is the `MSP_LOGW` in `components/multimedia/xcodec/src/bl606p/codec/codec_input.c` when `mringbuffer_put_index()` returns <= 0, i.e. a mic capture ring buffer is full and nobody is draining it. It also appears in both post-flash boot captures, within the first ~15 KB. No "WAKE UP!!!" line even for the button press, so debug logs are off (package.sh comments out CONFIG_DEBUG) or lost in the flood. Not known whether the factory firmware shows the same warning; its console was never captured.

**Upstream.** SDK issue #2: other owners say the wake word works for them (LEDs react). Issue #4: mic gain is a fixed 27 dB in `boards/bl606p_pinevoice_e907/src/audio/board_audio.h`; the maintainer says there is AGC inside the wake-word processing only. No issue mentions a unit that never wakes or the `_aui_recv` warning.

**Reading.** Not the Oye Pepa model and not the HA configuration. Leading suspects: this unit's audio capture path (the full ring buffer), or neither model reaching threshold on this unit's mics. Not proven.

## 2026-11-10: why Oye Pepa! never loaded

**Finding.** The PineVoice firmware mallocs exactly `micro.tensor_arena_size` and does not retry. Oye Pepa! needs at least 42,896 bytes; the manifest from ai-for-aging.org says 30000. So the model failed to load on every flash on 2026-11-09 (cutoff 0.97 and 0.5 alike), and those tests say nothing about sensitivity. ESPHome grows the arena itself, which is why the same manifest works on the other satellites.

**How it was measured.** The SDK's `tflite_micro` and the firmware's load path, rebuilt on a 64-bit host (`tools/arena-probe`, `scripts/probe-arena.sh`). The model was read with its weights zeroed, which does not change the memory plan; its hash matched the flashed file (`3bc32c76…`). Stock Hey Jarvis: minimum 19,392 against its manifest's 22,860, so Jarvis does load. Details in docs/how-it-works.md, "Tensor arena".

**Change.** `fetch-model.sh` now writes 48000 (minimum + about 10%) into the flashed copy, from `config/arena.tsv`.

**Still open.** Stock Hey Jarvis never woke this unit either, with an arena that fits. That is a separate problem and is tracked separately. Not verified on the device: C906 heap headroom for the bigger arena and model, and inference time.

## 2026-12-29: "Hey Jarvis" wakes the unit, flashed from a Mac

**State found.** Same unit as 2026-11-09, on the MacBook's USB through its dock, running normally with the USB console. Full read-only copy taken from the Mac at 16:07 (sha256 `db8fc5b36d2c181dec373f5c54c0ef8821ef4ea835c07f5f6f82aaa26bb02a2c`). It still held flash 2 of 2026-11-09: Oye Pepa! at cutoff 0.5 with a 30,000-byte arena, which cannot load.

**Correction to 2026-11-10.** The 15-second reset did not restore the factory wake word. The copy shows our firmware, manufacturing image and wake-word partition still in place.

**Compared with the factory copy of 2026-11-09.** Different: firmware, mfg, media, user. Identical: boot2, partition table, settings, factory data. The factory firmware has no USB console, so microphone gain cannot be adjusted live on it.

**Change.** Only the wake-word partition was to be rewritten, with the factory files taken out of the 2026-11-09 copy (`pv flash-media`). The firmware stays our 2026-11-09 build. The flash output was not captured in this log.

**Result.** Go/no-go test by José: the unit responds to "Hey Jarvis". Production Home Assistant recorded two complete sessions, 16:21:44 to 16:22:01 and 16:22:31 to 16:22:38 (listening, processing, responding, idle). No wake counts were taken.

**What this settles.** The microphones, the on-device detector and the Home Assistant path work on this unit. The 2026-11-09 suspicion of a broken capture path is not supported.

**Not settled.** The microphone gain at the time of the test was not recorded. If it was the +40 dB test setting, a restart clears it and the wake word may stop answering until the gain is built into the firmware. Why "Hey Jarvis" failed on the factory firmware in November is also open; low microphone level is the leading explanation (ndom91/pinevoice-realtime-firmware measured stock peaks at -46.8 dBFS against -13.0 on a Voice PE).

**Upstream, checked the same day.** Pine64 branch `ralim/mic-test`, commit `5a9b4d5`, fixes the gain handling and defaults to +18 dB. Not merged. ndom91 used 40 dB.

**Next.** Read the gain register before any restart, take a full copy of the working state, then plan the new wake word.

**Addendum, 16:32 local: gain still unknown.** `pv micgain` got no readable answer on three tries, one of them `micgain 40`. So there is no evidence that the +40 dB setting was applied, and none that it was not. The kit sent commands while the console port was still opening and depended on a clean multi-line reply. It now waits, retries, reads the gain register directly (`p 0x20055408 1 4`) and saves the raw reply when it fails. Tested on the simulated speaker only. A restart returns the gain to the firmware default of 0 dB, so a "Hey Jarvis" test right after a restart settles whether extra gain is needed.

**Addendum, 16:41 local: working state backed up.** The updated kit read 0 dB on microphone channels 1 and 2 of the real speaker. Full copy at 16:40, sha256 `5c4b93f00e53d479afdeb9bff0bb2581c81276b3fa178b6122229e1d423c84a3`: stock Hey Jarvis, wake-word partition identical to the factory copy, so the earlier wake-word write is confirmed. The copy, the 16:07 copy, the factory copy and the kit are together in one folder on the MacBook with verified checksums (not in the repo).

**16:45-16:56 local: it stopped answering José, and why.** After a restart the unit did not answer José's "Hey Jarvis" at 0 dB, nor at a confirmed +40 dB. Checked over the Mac: unit healthy, on Wi-Fi, connected to Home Assistant, not muted, detector tasks running, and none of the November `_aui_recv` flood.

Then the MacBook said "Hey Jarvis" through its own speakers, with wakes counted from Home Assistant's satellite states:

- American voice (Samantha), full volume: woke it at every gain tried (0, 20, 30 and 40 dB on both channels, and channel 1 at 0 with channel 2 at 40); 9 of 10 tries, and the miss came during a reply.
- British voice (Daniel): 0 of 7 tries; one was clearly on an idle unit, the others overlapped or bordered a session.
- Spanish voice (Paulina): 0 of 4 tries, two of them on an idle unit.
- American voice at 10% volume: woke it at +40 dB, not at 0 dB. At 2% volume: no wake at either level.

**Reading.** Hardware, detector and Home Assistant path work. Stock "Hey Jarvis" looks sensitive to pronunciation, and extra gain helps with quiet speech. Weak points: few tries, synthetic voices, and the 0 dB quiet tries ran while Home Assistant still showed the unit as responding (16:53:25 to 16:54:56), so the gain comparison needs repeating. José's own voice was not measured.

## 2026-12-29 17:22: "Oye Pepa!" works on the PineVoice

**Change.** Wake-word partition only. The image came from the 16:07 full copy (the November "Oye Pepa" test image) with two settings edited in place: tensor arena 30000 to 48000, cutoff 0.5 to 0.9. Three bytes differ out of 753,664; the model is unchanged (sha256 starts `3bc32c76de0841b4`). Image sha256 `3486ab64e68ae092e2183201b3139fa9d2d3051bfe749c8e77520187cbb4212f`. José flashed it with the Mac kit at 17:22 and the speaker's own checksum matches.

**Result.** José: it works. Production Home Assistant logged a session from 17:22:37 to 17:22:48 and another starting 17:23:01. Gain read back as +40 dB on both microphone channels.

**What this settles.** The arena was what stopped "Oye Pepa!" from running in November. The chip has room for the full-size model, so a smaller model is not needed for it to fit.

**Not tested.** Waking at 0 dB, which is what a restart returns to. Miss rate, false wake-ups, distance, and speech stutter.
