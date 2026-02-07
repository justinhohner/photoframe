from django.shortcuts import render
from pathlib import Path
from django.conf import settings
import random
import os


def kiosk_view(request):
    images_dir = Path(settings.BASE_DIR) / 'data' / 'images'
    
    # Get all image files
    image_files = []
    if images_dir.exists():
        for file in images_dir.iterdir():
            if file.is_file() and file.suffix.lower() in ['.jpg', '.jpeg', '.png', '.gif', '.bmp', '.webp']:
                image_files.append(file.name)
    
    # Shuffle for random display
    random.shuffle(image_files)
    
    context = {
        'images': image_files,
        'total_images': len(image_files),
        'display_duration': 5000,  # 5 seconds per image
    }
    
    return render(request, 'display/kiosk.html', context)
