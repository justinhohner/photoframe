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

`kiosk.py` imports the specified application's actual kiosk view and measures Django startup separately from repeated directory scans/template renders. It uses an isolated data directory, ephemeral signing key and no production credentials. It deliberately excludes HTTP, TLS, browser decoding, transitions and first paint. Directory-size fixtures may hard-link a single image: disclose that shared-inode/warm-cache limitation and never describe those results as a Drive catalogue benchmark.

```sh
python3 benchmarks/kiosk.py --release /opt/photoframe/current --data /private/catalogue --requests 10
```

Keep all observed measurements distinct from acceptance budgets. Agree memory/latency/storage/transfer limits with Justin after baseline collection. Playback, offline/cold boot and Drive latency require their real service/browser/Google integrations; report unavailable measurements explicitly. Known device failures are tracked separately, including #23 for the system libwebp ARMv6 dispatch bug.
