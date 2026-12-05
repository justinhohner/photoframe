# ABOUTME: Verifies real JPEG, PNG and WebP decoding before service activation.
# ABOUTME: Uses fixed small public fixtures without application credentials.
import argparse
import base64
from io import BytesIO

from PIL import Image


SAMPLES = [('JPEG', '/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0aHBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/2wBDAQkJCQwLDBgNDRgyIRwhMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjL/wAARCAACAAIDASIAAhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAECAxEEBSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElKU1RVVldYWVpjZGVmZ2hpanN0dXZ3eHl6goOEhYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq8vP09fb3+Pn6/9oADAMBAAIRAxEAPwDraKKK/KD7Q//Z'), ('PNG', 'iVBORw0KGgoAAAANSUhEUgAAAAIAAAACCAIAAAD91JpzAAAAFElEQVR4nGP8v5SBgYGBCUQwMAAAFNkBqJ08bi8AAAAASUVORK5CYII='), ('WEBP-lossy', 'UklGRj4AAABXRUJQVlA4IDIAAADQAQCdASoCAAIAAQAcJaACdLoB+AADsAD+8f/f/pK36St+krf+krf/bQ/rQ/rQ/6UAAA=='), ('WEBP-lossless', 'UklGRhwAAABXRUJQVlA4TBAAAAAvAUAAAAfQ0v5H/wMR0f8A')]


def verify_images(webp_only=False):
    decoded = []
    for name, content in SAMPLES:
        if webp_only and not name.startswith('WEBP'):
            continue
        with Image.open(BytesIO(base64.b64decode(content))) as image:
            image.load()
            if image.size != (2, 2):
                raise ValueError('Unexpected native image dimensions')
        decoded.append(name)
    return decoded


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--webp-only', action='store_true')
    args = parser.parse_args()
    print(', '.join(verify_images(webp_only=args.webp_only)))


if __name__ == '__main__':
    main()
