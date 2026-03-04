# FaceSort Pro - 应用数据目录与配置
"""
全局配置仍使用与 exe 同级的 FaceSort_Data；
与具体「照片文件夹」强相关的数据（缓存、项目、人名、日志）改为存放在
各自的照片文件夹内的 FaceSort_Data 子目录中，便于打包和分发。
"""
import os
import sys
import json
import logging
from pathlib import Path

# 数据根目录名（与 exe/脚本同级）
DATA_DIR_NAME = "FaceSort_Data"

# 子目录
CACHE_DIR = "cache"
LOGS_DIR = "logs"
PROJECTS_DIR = "projects"

# 文件名
CONFIG_FILE = "config.json"
NAMES_FILE = "names.json"

# 默认配置
DEFAULT_CONFIG = {
    "max_image_size": 3000,
    "threshold_loose": 0.60,
    "threshold_strict": 0.40,
    "multi_person_limit": 3,
}


def get_app_data_dir():
    """
    返回全局 FaceSort_Data 根路径（与 exe 或主脚本同级）。
    注意：此函数**不再主动创建目录**，以避免程序一启动就产生空的 FaceSort_Data。
    需要写入文件时，由具体写入函数自行确保目录存在。
    """
    if getattr(sys, "frozen", False):
        base = os.path.dirname(sys.executable)
    else:
        base = os.path.dirname(os.path.abspath(__file__))
    root = os.path.join(base, DATA_DIR_NAME)
    return root


def get_folder_data_dir(folder_path: str) -> str:
    """
    返回某个「照片文件夹」下的 FaceSort_Data 根路径，并确保存在。
    例如：D:/photos -> D:/photos/FaceSort_Data
    """
    folder_path = (folder_path or "").strip()
    if not folder_path:
        # 兜底：若未提供文件夹，则仍回退到全局数据目录
        return get_app_data_dir()
    root = os.path.join(folder_path, DATA_DIR_NAME)
    os.makedirs(root, exist_ok=True)
    return root


def get_cache_dir():
    d = os.path.join(get_app_data_dir(), CACHE_DIR)
    os.makedirs(d, exist_ok=True)
    return d


def get_logs_dir():
    """
    仅保留给可能的旧代码使用：返回全局日志目录。
    目前新的日志逻辑更推荐使用 setup_file_logging(folder_path)。
    """
    d = os.path.join(get_app_data_dir(), LOGS_DIR)
    os.makedirs(d, exist_ok=True)
    return d


def get_projects_dir():
    d = os.path.join(get_app_data_dir(), PROJECTS_DIR)
    os.makedirs(d, exist_ok=True)
    return d


def get_config_path():
    return os.path.join(get_app_data_dir(), CONFIG_FILE)


def get_names_path():
    return os.path.join(get_app_data_dir(), NAMES_FILE)


def load_config():
    """加载 config.json，缺失项用默认值。"""
    cfg = dict(DEFAULT_CONFIG)
    path = get_config_path()
    try:
        if os.path.isfile(path):
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            cfg.update(data)
    except Exception:
        pass
    return cfg


def save_config(cfg):
    """保存 config.json。"""
    path = get_config_path()
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2, ensure_ascii=False)
    except Exception:
        pass


def _folder_key(folder_path):
    """用于 cache/project 文件名的文件夹标识（可含路径）。"""
    return folder_path.strip().rstrip("/\\").replace(":", "_").replace("/", "_").replace("\\", "_")


def get_cache_path_for_folder(folder_path):
    """
    某「照片文件夹」对应的缓存文件路径。
    现在改为存放在该文件夹下的 FaceSort_Data/cache 目录中，文件名固定为 encodings.pkl。
    """
    root = get_folder_data_dir(folder_path)
    d = os.path.join(root, CACHE_DIR)
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, "encodings.pkl")


def get_project_path_for_folder(folder_path):
    """
    某「照片文件夹」对应的项目文件路径。
    现在改为存放在该文件夹下的 FaceSort_Data/projects 目录中，文件名固定为 project.json。
    """
    root = get_folder_data_dir(folder_path)
    d = os.path.join(root, PROJECTS_DIR)
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, "project.json")


def load_names(folder_path):
    """加载某文件夹下的人物姓名映射 {稳定键: 姓名}。"""
    folder_path = (folder_path or "").strip()
    if not folder_path:
        return {}
    # 优先从「该照片文件夹自己的 FaceSort_Data/names.json」读取
    local_path = os.path.join(get_folder_data_dir(folder_path), NAMES_FILE)
    try:
        if os.path.isfile(local_path):
            with open(local_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                return data
    except Exception:
        pass
    # 兼容旧版本：若本地不存在，则尝试旧的全局 names.json 结构（索引 -> 姓名）
    try:
        path = get_names_path()
        if os.path.isfile(path):
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            key = _folder_key(folder_path)
            old = data.get(key, {})
            if isinstance(old, dict):
                return old
    except Exception:
        pass
    return {}


def save_names(folder_path, names_dict):
    """
    names_dict: {稳定键: 姓名}。
    直接写入到「该照片文件夹自己的 FaceSort_Data/names.json」中。
    """
    folder_path = (folder_path or "").strip()
    if not folder_path:
        return
    path = os.path.join(get_folder_data_dir(folder_path), NAMES_FILE)
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(names_dict, f, indent=2, ensure_ascii=False)
    except Exception:
        pass


def save_project(folder_path, face_infos, groups, group_names):
    """保存项目：face_entries（含 file_path, file_name, mtime, face_index_in_file）、groups、group_names。"""
    try:
        import os as _os
        face_entries = []
        file_count = {}
        for info in face_infos:
            path = info.get("file_path", "")
            name = info.get("file_name", "")
            try:
                mtime = _os.path.getmtime(path)
            except Exception:
                mtime = 0
            key = (path, name)
            idx = file_count.get(key, 0)
            file_count[key] = idx + 1
            face_entries.append({
                "file_path": path,
                "file_name": name,
                "mtime": mtime,
                "face_index_in_file": idx,
            })
        data = {
            "folder_path": folder_path,
            "face_entries": face_entries,
            "groups": groups,
            "group_names": {str(k): v for k, v in group_names.items()},
        }
        path = get_project_path_for_folder(folder_path)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
    except Exception:
        pass


def load_project(folder_path):
    """加载项目，返回 (face_entries, groups, group_names) 或 None。"""
    try:
        path = get_project_path_for_folder(folder_path)
        if not os.path.isfile(path):
            return None
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return (
            data.get("face_entries", []),
            data.get("groups", []),
            {int(k): v for k, v in data.get("group_names", {}).items()},
        )
    except Exception:
        return None


def setup_file_logging(folder_path: str | None = None):
    """
    配置将详细日志写入日志文件。
    - 若提供 folder_path，则写入到该「照片文件夹」下的 FaceSort_Data/logs/facesort.log。
    - 若未提供，则不再默认创建全局日志文件（防止一启动程序就往项目目录写日志）。
    """
    folder_path = (folder_path or "").strip()
    if not folder_path:
        # 不主动创建全局日志，避免一运行就写入项目目录
        return

    root = get_folder_data_dir(folder_path)
    log_dir = os.path.join(root, LOGS_DIR)
    os.makedirs(log_dir, exist_ok=True)
    log_file = os.path.join(log_dir, "facesort.log")
    try:
        fh = logging.FileHandler(log_file, mode="a", encoding="utf-8")
        fh.setLevel(logging.DEBUG)
        fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s")
        fh.setFormatter(fmt)
        root = logging.getLogger()
        root.addHandler(fh)
        root.setLevel(logging.DEBUG)
    except Exception:
        pass
