# Quiet-window baseline (#19)

This is the controlled rerun that replaces the provisional 2026-12-05 diagnostics as the #19 baseline. Raw numbers are in `measurements.json`. The fixtures are the ones pinned in `../2026-12-05/fixtures.json`.

## Conditions

- Raspberry Pi Zero W, ARMv6, Raspbian 13.6, display target 1024×768@60Hz. 47.6–49.2°C, no throttling.
- Application release 1560288, Pillow 13.0.0, Django 5.2.20, native GTK slideshow (#24).
- libwebp 1.5.0-0.1+photoframe1, the rebuilt library from #23 with runtime NEON detection.
- The duplicate desktop supervisors from #28 were fixed before the run.
- Background package and maintenance jobs were paused for the run and restored afterwards. packagekit was masked at runtime, and the apt-daily, apt-daily-upgrade, man-db, dpkg-db-backup, logrotate, fstrim and e2scrub_all timers were stopped.
- Load average was 1.1 at the start and at the end.
- The slideshow ran during the playback monitor. It was stopped for the idle, decode and kiosk-scan runs.
- The filesystem cache was warm. These are not cold-disk or boot measurements.

All 59 measured runs exited successfully: 45 suite runs, 9 orientation runs, 1 idle run and 4 kiosk scans.

## Playback (slideshow running, 300 s, 2 s samples)

| Measure | Value |
|---|---|
| Slideshow CPU | 16.6% |
| Application CPU | 0.6% |
| Host CPU busy (includes the ~2.4% monitor overhead) | 30.6% |
| Slideshow memory, max PSS / RSS | 53 / 69 MiB |
| Application memory, max PSS / RSS | 32 / 47 MiB |
| Minimum system memory available | 204 MiB |
| Maximum swap used | 95 MiB (8 pages in, 0 out) |
| SD card writes | 944 KiB |

With the slideshow stopped, a 120 s idle sample kept at least 237 MiB available.

## Image decode and preparation (one process per run, 3 repeats)

| Fixture | Decode median | Fit median | Crop median | Peak child RSS |
|---|---|---|---|---|
| 12MP JPEG | 4.88 s | 10.72 s | 10.32 s | 170 MiB |
| 12MP PNG | 6.02 s | 11.84 s | 11.59 s | 170 MiB |
| 12MP WebP | 8.09 s | 20.94 s | 21.07 s | 251 MiB |
| 12MP JPEG, EXIF orientation 6 | 6.13 s | 9.29 s | 8.90 s | 168 MiB |
| 1024×768 JPEG | 2.10 s | 2.55 s | 2.55 s | 30 MiB |

These times include Python process start-up. Fit and crop use the reference LANCZOS/JPEG 85 recipe, not an approved production setting. The orientation rows combine the main suite and the separate orientation cohort (6 runs each).

## Kiosk scan and render (Django view only, 10 requests)

| Photos in folder | Start-up | Render median | Render max | Peak child RSS |
|---|---|---|---|---|
| 0 | 7.76 s | 0.005 s | 0.29 s | 33 MiB |
| 100 | 5.91 s | 0.35 s | 6.57 s | 45 MiB |
| 1,000 | 5.90 s | 3.48 s | 8.48 s | 47 MiB |
| 10,000 | 5.98 s | 36.2 s | 42.5 s | 57 MiB |

The catalogues hard-link one image, so these numbers measure the current directory scan and template render. They are not a Drive catalogue benchmark. HTTP, TLS and image decoding in the slideshow are excluded.

## Takeaways for #10–#18

- A display-sized copy costs about 2 s to process, against 5–21 s for a 12MP original. Preparing once (#14) removes most of the per-photo cost.
- A full-size WebP needs about 251 MiB, out of about 426 MiB of RAM. Preparation must stay sequential, one image at a time.
- Render time grows linearly with folder size because the page lists every photo. A bounded playlist (#17) is needed before large libraries.

These are observations, not acceptance budgets. Targets still need to be agreed.

Not measured here: cold boot or offline start, first paint and transition stalls on the display, Drive discovery/download/upload-to-ready latency, and network transfer.
