# ABOUTME: Creates reproducible photographic variants and measures reference image operations.
# ABOUTME: Keeps decode and fit/crop comparisons separate from production pipeline behavior.
import argparse
import hashlib
import json
from pathlib import Path
import time

from PIL import Image, ImageOps


def make_fixtures(source, directory, large=(4000, 3000), small=(1024, 768)):
    directory = Path(directory)
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    records = []
    with Image.open(source) as original:
        photograph = ImageOps.fit(original.convert('RGB'), large, method=Image.Resampling.LANCZOS)
        for name, format, image, options in [
                ('landscape.jpg', 'JPEG', photograph, {'quality': 90, 'subsampling': 0}),
                ('landscape.png', 'PNG', photograph, {'compress_level': 6}),
                ('landscape.webp', 'WEBP', photograph, {'quality': 90}),
                ('display.jpg', 'JPEG', ImageOps.fit(photograph, small, method=Image.Resampling.LANCZOS), {'quality': 90, 'subsampling': 0})]:
            image.save(directory / name, format=format, **options)
        exif = Image.Exif()
        exif[274] = 6
        photograph.save(directory / 'orientation-6.jpg', quality=90, subsampling=0, exif=exif)
    for path in sorted(directory.iterdir()):
        if path.suffix not in ['.jpg', '.png', '.webp']:
            continue
        with Image.open(path) as image:
            oriented = ImageOps.exif_transpose(image)
            records.append({'name': path.name, 'bytes': path.stat().st_size,
                'sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
                'stored_dimensions': list(image.size), 'display_dimensions': list(oriented.size), 'format': image.format})
    return records


def run_image(source, output, mode, target):
    if mode not in ['decode', 'fit', 'crop']:
        raise ValueError('Unknown reference image mode')
    started = time.monotonic()
    with Image.open(source) as original:
        original.load()
        with ImageOps.exif_transpose(original) as image:
            result = {'mode': mode, 'oriented_dimensions': list(image.size), 'output_bytes': 0}
            if mode != 'decode':
                operation = ImageOps.pad if mode == 'fit' else ImageOps.fit
                with operation(image.convert('RGB'), target, method=Image.Resampling.LANCZOS) as prepared:
                    prepared.save(output, format='JPEG', quality=85)
                result['output_bytes'] = Path(output).stat().st_size
    result['operation_seconds'] = time.monotonic() - started
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('source')
    parser.add_argument('--output', required=True)
    parser.add_argument('--mode', choices=['decode', 'fit', 'crop'], required=True)
    parser.add_argument('--width', type=int, required=True)
    parser.add_argument('--height', type=int, required=True)
    args = parser.parse_args()
    print(json.dumps(run_image(args.source, args.output, args.mode, (args.width, args.height))))


if __name__ == '__main__':
    main()
