# FaceSort Pro - 数据模型层
"""
管理人脸数据、分组状态、删除与合并，与 UI 和引擎解耦。
"""
from face_engine import group_faces


class FaceModel:
    """
    存储扫描结果（人脸信息、编码、分组），提供分组/删除/合并等操作。
    """

    def __init__(self):
        # face_infos[i] = {"file_path", "file_name", "encoding", "face_image"}
        self._face_infos = []
        # groups = [[face_index, ...], ...]
        self._groups = []
        self._deleted_indices = []
        self._merged_history = []
        # 人物姓名：group_index -> str，由 UI 编辑，导出时用
        self._group_names = {}
        # 删除整组后，仅属于该组的原图路径，导出时归入「未识别」
        self._deleted_group_file_paths = set()

    # ---------- 数据设置与分组 ----------

    def set_scan_result(self, face_infos):
        """用新一轮扫描结果替换当前数据并清空分组。"""
        self._face_infos = list(face_infos) if face_infos else []
        self._groups = []
        self._deleted_indices = []
        self._merged_history = []
        self._group_names = {}
        self._deleted_group_file_paths = set()

    def regroup(self, tolerance=0.5):
        """根据当前 encodings 重新聚类，更新 _groups。"""
        encodings = self.get_encodings()
        self._groups = group_faces(encodings, tolerance=tolerance)

    def set_groups(self, groups):
        """直接设置分组（如扫描线程已算好）。"""
        self._groups = list(groups) if groups else []

    def get_encodings(self):
        return [info["encoding"] for info in self._face_infos]

    def get_face_infos(self):
        return self._face_infos

    def get_groups(self):
        return self._groups

    def get_face_count(self):
        return len(self._face_infos)

    def get_group_count(self):
        return len(self._groups)

    def get_group_name(self, group_index):
        """获取人物名称，空则返回 None，导出时用默认 人物_XXX。"""
        return self._group_names.get(group_index, "").strip() or None

    def set_group_name(self, group_index, name):
        self._group_names[group_index] = (name or "").strip()

    def get_all_group_names(self):
        """返回 {group_index: name}，供 UI 绑定。"""
        return dict(self._group_names)

    def set_all_group_names(self, names_dict):
        """names_dict: {group_index: name}。"""
        self._group_names = dict(names_dict)

    def get_deleted_group_file_paths(self):
        """删除整组后仅属于该组的原图路径，导出时应复制到「未识别」。"""
        return set(self._deleted_group_file_paths)

    def delete_group(self, group_index):
        """
        删除整组人物。该组中出现的原图，若不再属于任何剩余组，则加入
        _deleted_group_file_paths，导出时归入「未识别」。
        """
        if group_index < 0 or group_index >= len(self._groups):
            return False
        # 该组涉及的文件
        group = self._groups[group_index]
        files_in_group = set()
        for face_idx in group:
            if face_idx < len(self._face_infos):
                files_in_group.add(self._face_infos[face_idx].get("file_path"))
        # 剩余组涉及的文件
        other_files = set()
        for gi, g in enumerate(self._groups):
            if gi == group_index:
                continue
            for face_idx in g:
                if face_idx < len(self._face_infos):
                    other_files.add(self._face_infos[face_idx].get("file_path"))
        # 仅属于被删组的文件 -> 未识别
        for fp in files_in_group:
            if fp and fp not in other_files:
                self._deleted_group_file_paths.add(fp)
        # 从 face_infos 和 groups 中移除该组的人脸（先删组再按索引删人脸，并更新后续组下标）
        face_indices_to_remove = set(group)
        new_face_infos = []
        new_groups = []
        old_to_new = {}
        new_idx = 0
        for i in range(len(self._face_infos)):
            if i in face_indices_to_remove:
                continue
            old_to_new[i] = new_idx
            new_face_infos.append(self._face_infos[i])
            new_idx += 1
        for gi, g in enumerate(self._groups):
            if gi == group_index:
                continue
            new_g = [old_to_new[fi] for fi in g if fi in old_to_new]
            if new_g:
                new_groups.append(new_g)
        self._face_infos = new_face_infos
        self._groups = new_groups
        # 更新 _group_names 下标（被删的去掉，后面的前移）
        new_names = {}
        for gi, name in self._group_names.items():
            if gi == group_index:
                continue
            new_gi = gi if gi < group_index else gi - 1
            new_names[new_gi] = name
        self._group_names = new_names
        return True

    def get_image_person_mapping(self):
        """
        构建 原始图片 -> 人物分组下标 的映射。
        返回: {file_path: [group_index, ...]}
        """
        mapping = {}
        # face_index -> group_index
        face_to_group = {}
        for gi, group in enumerate(self._groups):
            for face_idx in group:
                face_to_group[face_idx] = gi

        for idx, info in enumerate(self._face_infos):
            file_path = info.get("file_path")
            if file_path is None:
                continue
            gi = face_to_group.get(idx)
            if gi is None:
                continue
            if file_path not in mapping:
                mapping[file_path] = []
            mapping[file_path].append(gi)

        # 每个文件内的分组去重并排序
        for fp, gids in mapping.items():
            unique = sorted(set(gids))
            mapping[fp] = unique
        return mapping

    # ---------- 删除单个人脸 ----------

    def delete_face(self, global_index):
        """
        删除指定下标的人脸，并更新分组（移除该下标、大于它的下标减 1）。
        返回是否成功。
        """
        if global_index < 0 or global_index >= len(self._face_infos):
            return False
        self._deleted_indices.append(global_index)
        self._face_infos.pop(global_index)
        self._update_groups_after_delete(global_index)
        return True

    def _update_groups_after_delete(self, removed_index):
        """删除某下标后：从各组中移除该下标，并将 > removed_index 的下标减 1。"""
        new_groups = []
        for group in self._groups:
            new_group = []
            for i in group:
                if i == removed_index:
                    continue
                if i > removed_index:
                    new_group.append(i - 1)
                else:
                    new_group.append(i)
            if new_group:
                new_groups.append(new_group)
        self._groups = new_groups

    # ---------- 合并分组 ----------

    def merge_groups(self, group_indices):
        """
        将多个分组合并为一个。group_indices 为分组下标列表，如 [0, 2, 3]。
        合并后新组放在前面，原组移除。
        """
        if not group_indices or len(group_indices) < 2:
            return
        group_indices = sorted(set(group_indices))
        merged = []
        for gi in group_indices:
            if 0 <= gi < len(self._groups):
                merged.extend(self._groups[gi])
        # 去重并保持顺序
        seen = set()
        merged_unique = []
        for idx in merged:
            if idx not in seen:
                seen.add(idx)
                merged_unique.append(idx)
        self._merged_history.append([self._groups[gi] for gi in group_indices])
        # 移除被合并的组，插入新组
        for gi in reversed(group_indices):
            del self._groups[gi]
        self._groups.insert(0, merged_unique)
