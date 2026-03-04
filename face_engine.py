# FaceSort Pro - 人脸识别与分组引擎
"""
人脸检测、特征提取、聚类分组，仅依赖 face_recognition，便于打包 exe。
支持编码缓存（FaceSort_Data/cache），二次扫描同文件夹时复用。
"""
import os
import pickle
import numpy as np
import face_recognition

from utils import list_image_files, load_image_fix_orientation, downscale_if_large


def _detect_faces_multi_orientation(image):
    """
    在单张（已缩放）图片上做多角度检测：
    - 先按当前方向检测
    - 若无结果，再尝试旋转 90/180/270°（顺时针）
    返回 (used_image, locations)，用于后续编码和裁剪。
    为避免闪退，前提是图像已 downscale 且保证为 contiguous。
    """
    # 当前方向
    img0 = np.ascontiguousarray(image)
    locations = face_recognition.face_locations(img0)
    if locations:
        return img0, locations

    # 尝试旋转
    for k in (1, 2, 3):  # 90°, 180°, 270°
        rotated = np.rot90(image, k=k)
        rotated = np.ascontiguousarray(rotated)
        locations = face_recognition.face_locations(rotated)
        if locations:
            return rotated, locations

    return img0, []


def _load_encoding_cache(folder_path):
    """加载该文件夹的编码缓存：{(file_path, mtime): [face_info, ...]}。"""
    try:
        from app_data import get_cache_path_for_folder
        path = get_cache_path_for_folder(folder_path)
        if os.path.isfile(path):
            with open(path, "rb") as f:
                return pickle.load(f)
    except Exception:
        pass
    return {}


def build_face_infos_from_cache(folder_path, face_entries):
    """从缓存按 face_entries 顺序还原 face_infos，失败返回 None。"""
    cache = _load_encoding_cache(folder_path)
    face_infos = []
    for entry in face_entries:
        key = (entry["file_path"], entry["mtime"])
        if key not in cache:
            return None
        lst = cache[key]
        idx = entry.get("face_index_in_file", 0)
        if idx >= len(lst):
            return None
        face_infos.append(lst[idx])
    return face_infos


def _save_encoding_cache(folder_path, cache_dict):
    """保存编码缓存。"""
    try:
        from app_data import get_cache_path_for_folder
        path = get_cache_path_for_folder(folder_path)
        with open(path, "wb") as f:
            pickle.dump(cache_dict, f)
    except Exception:
        pass


def scan_faces(folder_path, progress_callback=None, should_stop=None, max_size=3000, use_cache=True):
    """
    扫描文件夹内所有图片，检测人脸并提取特征。
    progress_callback(current, total, message) 可选。
    max_size: 长边缩放上限，来自配置。
    use_cache: 是否使用 FaceSort_Data/cache 缓存编码，二次扫描加速。
    返回: face_infos = [{"file_path", "file_name", "encoding", "face_image"}, ...]
    """
    files = list_image_files(folder_path)
    total_files = len(files)
    face_infos = []
    cache = _load_encoding_cache(folder_path) if use_cache else {}
    cache_updated = False

    last_current = 0
    for idx, (full_path, file_name) in enumerate(files):
        if should_stop and should_stop():
            last_current = idx
            break
        last_current = idx + 1
        if progress_callback:
            progress_callback(idx + 1, total_files, f"处理: {file_name}")

        try:
            mtime = os.path.getmtime(full_path) if os.path.isfile(full_path) else 0
            cache_key = (full_path, mtime)
            if use_cache and cache_key in cache:
                face_infos.extend(cache[cache_key])
                continue
        except Exception:
            pass

        try:
            image = load_image_fix_orientation(full_path)
            image = downscale_if_large(image, max_size=max_size)
            used_img, locations = _detect_faces_multi_orientation(image)
            if not locations:
                continue

            encodings = face_recognition.face_encodings(used_img, locations)
            items = []
            for (top, right, bottom, left), encoding in zip(locations, encodings):
                # 为展示用途裁剪“比脸稍大”的区域，更接近整颗头部的头像效果。
                h, w = used_img.shape[:2]
                fh = bottom - top
                fw = right - left
                scale = 1.5  # 放大一点，包含额头和下巴
                cy = (top + bottom) / 2.0
                cx = (left + right) / 2.0
                nh = fh * scale
                nw = fw * scale
                ntop = max(0, int(cy - nh / 2))
                nbottom = min(h, int(cy + nh / 2))
                nleft = max(0, int(cx - nw / 2))
                nright = min(w, int(cx + nw / 2))
                face_img = used_img[ntop:nbottom, nleft:nright]
                items.append({
                    "file_path": full_path,
                    "file_name": file_name,
                    "encoding": encoding,
                    "face_image": face_img,
                })
            face_infos.extend(items)
            if use_cache:
                try:
                    cache[(full_path, os.path.getmtime(full_path))] = items
                    cache_updated = True
                except Exception:
                    pass
        except Exception as e:
            if progress_callback:
                progress_callback(idx + 1, total_files, f"跳过 {file_name}: {e}")
            continue

    if use_cache and cache_updated:
        _save_encoding_cache(folder_path, cache)

    return face_infos, last_current, total_files


def group_faces(encodings, tolerance=0.5):
    """
    用人脸编码逐对比较聚类，与 face_recognition 的 tolerance 语义一致。
    返回: groups = [[idx, ...], ...]，每组为编码列表中的下标。
    """
    if not encodings:
        return []

    n = len(encodings)
    used = [False] * n
    groups = []

    for i in range(n):
        if used[i]:
            continue
        current = [i]
        used[i] = True
        for j in range(i + 1, n):
            if used[j]:
                continue
            if face_recognition.compare_faces([encodings[i]], encodings[j], tolerance=tolerance)[0]:
                current.append(j)
                used[j] = True
        groups.append(current)

    return groups
