# FaceSort Pro - 工具函数与数据处理
"""
图片加载、EXIF 校正、文件枚举等，与 UI / 引擎解耦。
"""
import os
from PIL import Image
import numpy as np

# 支持的图片扩展名
IMAGE_EXTENSIONS = (".jpg", ".jpeg", ".png", ".bmp", ".webp")


def list_image_files(folder_path):
    """
    枚举文件夹下所有支持的图片文件。
    返回: [(full_path, filename), ...]
    """
    if not folder_path or not os.path.isdir(folder_path):
        return []
    result = []
    for name in os.listdir(folder_path):
        if name.lower().endswith(IMAGE_EXTENSIONS):
            result.append((os.path.join(folder_path, name), name))
    return result


def load_image_fix_orientation(path):
    """
    加载图片并校正 EXIF 旋转，返回 RGB numpy 数组 (H, W, 3)。
    """
    image = Image.open(path)
    image = image.convert("RGB")
    try:
        exif = image._getexif()
        if exif:
            orientation = exif.get(274)
            if orientation == 3:
                image = image.rotate(180, expand=True)
            elif orientation == 6:
                image = image.rotate(270, expand=True)
            elif orientation == 8:
                image = image.rotate(90, expand=True)
    except Exception:
        pass
    return np.array(image)


def downscale_if_large(image, max_size=2000):
    """
    若图片长边超过 max_size，则按比例缩小，避免大图导致内存/计算爆掉（影楼照片常很大）。
    image: numpy (H, W, 3) RGB，返回同格式。
    """
    if image is None or image.size == 0:
        return image
    h, w = image.shape[:2]
    if max(h, w) <= max_size:
        return image
    pil = Image.fromarray(image)
    if w >= h:
        new_w, new_h = max_size, int(h * max_size / w)
    else:
        new_w, new_h = int(w * max_size / h), max_size
    pil = pil.resize((new_w, new_h), Image.Resampling.LANCZOS)
    return np.array(pil)


def resize_face_image(image, target_size=(256, 256)):
    """
    将人脸小图缩放到 target_size，用于显示或缓存时节省内存。
    image: numpy (H, W, 3) RGB
    """
    if image is None or image.size == 0:
        return image
    pil = Image.fromarray(image)
    pil = pil.resize(target_size, Image.Resampling.LANCZOS)
    return np.array(pil)
