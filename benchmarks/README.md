# Pi baseline measurements (#19)

Run these tools as an unprivileged user in a private temporary directory. They do not require production credentials or modify the application's database/cache. Use a fresh output directory for each cohort; logs preserve actual failures rather than treating them as measurements of successful work.

`measure.py` wraps one command and records elapsed/user/system CPU time, kernel child high-water RSS, major faults, and kernel I/O block counters. Linux system memory and swap are sampled every250ms. System counters include other activity; child RSS is not simultaneous process-tree memory or PSS. Block counters are not logical transferred bytes or durable SD-card writes. Short-lived memory peaks can fall between system samples.

```sh
python3 benchmarks/measure.py --output /private/run --timeout 180 -- /path/to/python workload.py
```

`images.make_fixtures` creates center-cropped photographic JPEG/PNG/WebP variants, a display-sized JPEG, and an EXIF-orientation6 JPEG. The recorded manifest pins the source and each generated file by hash, byte count and dimensions. Exact output encoding also depends on the recorded Pillow/codec versions. Source: [Fronalpstock big.jpg, Hannes Röst](https://commons.wikimedia.org/wiki/File:Fronalpstock_big.jpg), [CC BY-SA3.0](https://creativecommons.org/licenses/by-sa/3.0/). Cropping/resizing, re-encoding and the EXIF-tag variant are modifications; derived photographs retain that license. Image binaries are kept outside Git.

```python
from benchmarks.images import make_fixtures
records = make_fixtures('/private/source.jpg', '/private/fixtures')
```

Write those records as the `fixtures` array in `manifest.json`, with `target: [width,height]`. The full recorded manifest is under `results/2026-12-05/fixtures.json`.

```sh
python3 -m benchmarks.suite --fixtures /private/fixtures --output /private/results --python /opt/photoframe/current/venv/bin/python --repeats 3
```

The suite checks all fixture hashes before starting and runs one process/image at a time. Each case preserves stdout/stderr, resource data, and any resulting JPEG. It stops on the first failure and retains completed results. Decode performs full decoding and EXIF orientation. Fit pads; crop fills; both use a reference LANCZOS/JPEG85 recipe. These are comparison microbenchmarks, not the installed preparation pipeline or approved production defaults.

Every repetition starts a Python process; filesystem caches are uncontrolled/warm after fixture transfer. Do not label these runs cold-disk, boot, browser, or upload-to-ready measurements. Three repeats support min/median/max comparisons, not reliable tail-percentile claims. One source photograph cannot characterize an entire image library.

`kiosk.py` imports the specified application's actual kiosk view and measures Django startup separately from repeated kiosk renders and first playlist pages. It uses an isolated data directory, ephemeral signing key and no production credentials. It deliberately excludes HTTP, TLS, browser decoding, transitions and first paint. `--photos N` seeds an empty catalogue with N one-byte prepared copies; disclose that these are synthetic rows and never describe those results as a Drive catalogue benchmark.

```sh
python3 benchmarks/kiosk.py --release /opt/photoframe/current --data /private/catalogue --requests 10
```

Keep all observed measurements distinct from acceptance budgets. Agree memory/latency/storage/transfer limits with Justin after baseline collection. Playback, offline/cold boot and Drive latency require their real service/browser/Google integrations; report unavailable measurements explicitly. Known device failures are tracked separately, including #23 for the system libwebp ARMv6 dispatch bug.

For installed management commands that already use protected JSON stdin, `--forward-stdin` passes that stream through without storing it or putting it in process arguments. Ordinary measurements still provide no input by default. `ansible/measure-drive.yml` uses this path to call the installed `test_drive --no-color` command three times as the application user. It lists folder metadata only; it does not run image downloading. Raw folder names and IDs stay in a0700 application-owned temporary directory, with0600 command logs. `reports.py` exports only whitelisted numeric counters and folder count, and rejects a handled management-command error as a successful sample. No personal-vault operation is involved. Run this measurement only after build/package work has finished.

`monitor.py` samples the application and kiosk cgroups independently, including CPU counters and summed proportional memory (PSS). Summed RSS is also retained and labelled separately. Missing PSS remains unavailable rather than becoming a false zero. Global CPU, swap, SD-sector and loopback/Wi-Fi counters include all host activity; network counters are not a Drive content-download meter. Run the monitor as an administrator if reading another user's PSS requires it. It never reads process arguments or photo data. Collection duration/interval are bounded and sampling CPU overhead is reported.

```sh
python3 -I benchmarks/monitor.py --application /sys/fs/cgroup/SERVICE_GROUP --kiosk /sys/fs/cgroup/KIOSK_GROUP --seconds 60 --interval 2
```

Resolve the real groups from systemd's `ControlGroup` property. Workload results include Unix and monotonic start times for alignment with service samples. All sampled memory peaks remain observations at the stated interval; the command wrapper's kernel child RSS high-water mark has a different scope.

The controlled quiet-window baseline is `results/2026-12-06/`. The `results/2026-12-05/` files are earlier diagnostics collected under load.
