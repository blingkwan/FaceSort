# FaceSort Pro - GUI 界面
"""
界面只负责展示与交互，数据由 FaceModel 管理，扫描在子线程中执行。
"""
import sys
import os
import shutil
import time
import logging
from PyQt6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QGridLayout,
    QLabel, QPushButton, QSlider, QScrollArea, QProgressBar,
    QTextEdit, QFileDialog, QLineEdit, QMessageBox, QComboBox,
    QSizePolicy,
)
from PyQt6.QtCore import Qt, QThread, pyqtSignal
from PyQt6.QtGui import QPixmap, QImage, QPainter, QPainterPath
from PIL import Image

from face_engine import scan_faces, group_faces
from face_model import FaceModel
from utils import resize_face_image
from app_data import (
    load_config, save_config, load_names, save_names,
    setup_file_logging, save_project, load_project,
)
from face_engine import build_face_infos_from_cache


def slider_to_tolerance(value, cfg=None):
    """滑块 0~100 映射到聚类阈值，可用 config 的 threshold_loose / threshold_strict。"""
    if cfg is None:
        cfg = load_config()
    lo, st = cfg.get("threshold_loose", 0.60), cfg.get("threshold_strict", 0.40)
    return lo - (value / 100.0) * (lo - st)


class ScanThread(QThread):
    progress_signal = pyqtSignal(int, int, str)
    finished_signal = pyqtSignal(object, object, bool, int, int)  # face_infos, groups, was_stopped, current, total

    def __init__(self, folder, tolerance=0.5, max_size=3000):
        super().__init__()
        self.folder = folder
        self.tolerance = tolerance
        self.max_size = max_size

    def run(self):
        def progress(current, total, message):
            self.progress_signal.emit(current, total, message)

        def should_stop():
            return self.isInterruptionRequested()

        face_infos, last_current, total_files = scan_faces(
            self.folder,
            progress_callback=progress,
            should_stop=should_stop,
            max_size=self.max_size,
            use_cache=True,
        )
        was_stopped = self.isInterruptionRequested()
        encodings = [info["encoding"] for info in face_infos]
        groups = group_faces(encodings, tolerance=self.tolerance)
        self.finished_signal.emit(face_infos, groups, was_stopped, last_current, total_files)


class FaceSortUI(QMainWindow):
    def __init__(self):
        super().__init__()
        self.model = FaceModel()
        self.current_folder = None
        self._scan_thread = None
        self.group_name_edits = []
        self._scan_start_time = None
        self._config = load_config()
        self._current_theme = "dark"

        self.setWindowTitle("FaceSort Pro - 照片智能整理系统")
        self.setGeometry(200, 100, 1200, 800)
        self.init_ui()
        self.apply_theme(self._current_theme)

    def init_ui(self):
        main_layout = QVBoxLayout()

        # 顶部状态栏（64px）：标题 + 扫描进度
        top_bar = QWidget()
        top_bar.setFixedHeight(64)
        top_layout = QHBoxLayout()
        top_layout.setContentsMargins(16, 8, 16, 8)

        title = QLabel("FaceSort Pro - 照片智能整理系统")
        title.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
        title.setObjectName("AppTitle")
        top_layout.addWidget(title, 1)

        status_layout = QVBoxLayout()
        status_layout.setContentsMargins(0, 0, 0, 0)
        status_layout.setSpacing(2)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setVisible(False)
        status_layout.addWidget(self.progress_bar)

        status_row = QHBoxLayout()
        status_row.setContentsMargins(0, 0, 0, 0)

        self.progress_text = QLabel("0/0")
        self.progress_text.setObjectName("ProgressLabel")
        self.progress_text.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
        self.progress_text.setVisible(False)
        status_row.addWidget(self.progress_text, 0)

        self.progress_eta = QLabel("预估剩余时间: --:--")
        self.progress_eta.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight)
        self.progress_eta.setVisible(False)
        status_row.addWidget(self.progress_eta, 1)

        status_layout.addLayout(status_row)
        top_layout.addLayout(status_layout, 1)

        top_bar.setLayout(top_layout)
        main_layout.addWidget(top_bar)

        # 中间区域：左侧操作区 + 右侧人物网格
        center_layout = QHBoxLayout()
        left_layout = QVBoxLayout()

        # 界面主题切换（基础设置）
        theme_row = QHBoxLayout()
        theme_label = QLabel("界面主题")
        self.theme_combo = QComboBox()
        self.theme_combo.addItems(["深色", "浅色"])
        self.theme_combo.setCurrentIndex(0)
        self.theme_combo.currentIndexChanged.connect(self._on_theme_changed)
        theme_row.addWidget(theme_label)
        theme_row.addWidget(self.theme_combo)
        theme_row.addStretch()
        left_layout.addLayout(theme_row)

        self.btn_select = QPushButton("选择照片文件夹")
        self.btn_select.clicked.connect(self.select_folder)
        left_layout.addWidget(self.btn_select)

        self.btn_scan = QPushButton("扫描照片")
        self.btn_scan.setProperty("primary", True)
        self.btn_scan.clicked.connect(self.start_scan)
        left_layout.addWidget(self.btn_scan)

        self.btn_export = QPushButton("开始智能整理")
        self.btn_export.setProperty("primary", False)
        self.btn_export.clicked.connect(self.start_export)
        left_layout.addWidget(self.btn_export)

        self.btn_stop = QPushButton("停止扫描")
        self.btn_stop.clicked.connect(self.stop_scan)
        self.btn_stop.setEnabled(False)
        left_layout.addWidget(self.btn_stop)

        # 高级设置（默认折叠）
        self.advanced_toggle_btn = QPushButton("高级设置 ▸")
        self.advanced_toggle_btn.setObjectName("AdvancedToggle")
        self.advanced_toggle_btn.setCheckable(True)
        self.advanced_toggle_btn.setChecked(False)
        self.advanced_toggle_btn.clicked.connect(self._toggle_advanced)
        left_layout.addWidget(self.advanced_toggle_btn)

        self.advanced_container = QWidget()
        self.advanced_container.setObjectName("AdvancedPanel")
        advanced_layout = QVBoxLayout()
        advanced_layout.setContentsMargins(0, 0, 0, 0)
        advanced_layout.setSpacing(6)

        # 识别阈值（高级）
        self.threshold_label = QLabel("识别阈值（左松右严）")
        advanced_layout.addWidget(self.threshold_label)
        threshold_row = QHBoxLayout()
        self.threshold_slider = QSlider(Qt.Orientation.Horizontal)
        self.threshold_slider.setRange(0, 100)
        self.threshold_slider.setValue(100)
        self.threshold_slider.setTickPosition(QSlider.TickPosition.TicksBelow)
        self.threshold_slider.setTickInterval(10)
        self.threshold_slider.valueChanged.connect(self.update_threshold_label)
        threshold_row.addWidget(self.threshold_slider)
        self.threshold_help = QPushButton("?")
        self.threshold_help.setObjectName("ThresholdHelp")
        self.threshold_help.setFlat(True)
        self.threshold_help.setFixedWidth(24)
        self.threshold_help.setToolTip(
            "数值越小越严格，更容易把不同的人分开；数值越大越宽松，更容易把同一人聚在一起。"
        )
        self.threshold_help.clicked.connect(self._show_threshold_help)
        threshold_row.addWidget(self.threshold_help)
        advanced_layout.addLayout(threshold_row)

        # 多人照片阈值（高级）
        self.multi_label = QLabel("多人照片阈值（超过几人仅入「多人照片」）")
        advanced_layout.addWidget(self.multi_label)
        self.multi_combo = QComboBox()
        self.multi_combo.addItems(["1", "2", "3"])
        idx = min(2, max(0, self._config.get("multi_person_limit", 3) - 1))
        self.multi_combo.setCurrentIndex(idx)
        self.multi_combo.currentIndexChanged.connect(self._on_multi_changed)
        advanced_layout.addWidget(self.multi_combo)

        # 重新分组（高级）
        self.btn_regroup = QPushButton("重新分组（按当前阈值）")
        self.btn_regroup.clicked.connect(self.regroup_from_slider)
        advanced_layout.addWidget(self.btn_regroup)

        # 头像预览导出（高级）
        self.btn_export_faces = QPushButton("导出头像预览")
        self.btn_export_faces.clicked.connect(self.export_face_previews)
        advanced_layout.addWidget(self.btn_export_faces)

        # 项目管理（高级）
        self.btn_save_project = QPushButton("保存项目")
        self.btn_save_project.clicked.connect(self.save_project_file)
        advanced_layout.addWidget(self.btn_save_project)

        self.btn_load_project = QPushButton("加载项目")
        self.btn_load_project.clicked.connect(self.load_project_file)
        advanced_layout.addWidget(self.btn_load_project)

        advanced_layout.addStretch()
        self.advanced_container.setLayout(advanced_layout)
        self.advanced_container.setVisible(False)
        left_layout.addWidget(self.advanced_container)

        left_layout.addStretch()

        left_widget = QWidget()
        left_widget.setLayout(left_layout)
        left_widget.setFixedWidth(260)
        left_widget.setObjectName("LeftPanel")

        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.display_widget = QWidget()
        self.display_widget.setObjectName("RightPanel")
        self.display_layout = QGridLayout()
        self.display_layout.setContentsMargins(16, 16, 16, 16)
        self.display_layout.setHorizontalSpacing(16)
        self.display_layout.setVerticalSpacing(16)
        self.display_layout.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.display_widget.setLayout(self.display_layout)
        self.scroll_area.setWidget(self.display_widget)

        center_layout.addWidget(left_widget)
        center_layout.addWidget(self.scroll_area)
        main_layout.addLayout(center_layout)

        # 底部可折叠日志区
        self.log_toggle_btn = QPushButton("▼ 查看处理详情")
        self.log_toggle_btn.setObjectName("LogToggle")
        self.log_toggle_btn.setCheckable(True)
        self.log_toggle_btn.setChecked(False)
        self.log_toggle_btn.clicked.connect(self._toggle_log)
        main_layout.addWidget(self.log_toggle_btn)

        self.log_output = QTextEdit()
        self.log_output.setFixedHeight(150)
        self.log_output.setReadOnly(True)
        self.log_output.setVisible(False)
        main_layout.addWidget(self.log_output)

        # 底部版本信息栏
        footer = QLabel("Version 1.0.0        © 2026 Kwan")
        footer.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        footer.setObjectName("FooterLabel")
        main_layout.addWidget(footer)

        container = QWidget()
        container.setLayout(main_layout)
        self.setCentralWidget(container)

        # 初始化一次阈值显示
        self.update_threshold_label()

    def select_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "选择照片文件夹")
        if folder:
            self.current_folder = folder
            self.log(f"已选择文件夹: {folder}")

    def _on_multi_changed(self):
        v = self.multi_combo.currentIndex() + 1
        self._config["multi_person_limit"] = v
        save_config(self._config)

    def start_scan(self):
        if not self.current_folder:
            self.log("请先选择文件夹！")
            return
        # 在开始扫描时，才为当前选定的「照片文件夹」配置日志输出目录，
        # 日志将写入 <当前文件夹>/FaceSort_Data/logs/facesort.log
        setup_file_logging(self.current_folder)

        self._config = load_config()
        tolerance = slider_to_tolerance(self.threshold_slider.value(), self._config)
        max_size = int(self._config.get("max_image_size", 3000))

        # 清空上一次结果
        self.model.set_scan_result([])
        self.model.set_groups([])
        self.update_ui_from_model()

        self.log("开始扫描...")
        self.progress_bar.setVisible(True)
        self.progress_text.setVisible(True)
        self.progress_eta.setVisible(True)
        self.progress_bar.setValue(0)
        self.progress_text.setText("0/0")
        self.progress_eta.setText("预估剩余时间: --:--")
        self._scan_start_time = time.time()

        # 当前步骤高亮：扫描中
        self.btn_scan.setProperty("primary", True)
        self.btn_scan.style().unpolish(self.btn_scan)
        self.btn_scan.style().polish(self.btn_scan)
        self.btn_export.setProperty("primary", False)
        self.btn_export.style().unpolish(self.btn_export)
        self.btn_export.style().polish(self.btn_export)

        self.btn_scan.setEnabled(False)
        self.btn_select.setEnabled(False)
        self.btn_regroup.setEnabled(False)
        self.btn_export.setEnabled(False)
        self.btn_export_faces.setEnabled(False)
        self.btn_save_project.setEnabled(False)
        self.btn_load_project.setEnabled(False)
        self.threshold_slider.setEnabled(False)
        self.multi_combo.setEnabled(False)
        self.btn_stop.setEnabled(True)

        self._scan_thread = ScanThread(
            self.current_folder, tolerance=tolerance, max_size=max_size
        )
        self._scan_thread.progress_signal.connect(self.on_scan_progress)
        self._scan_thread.finished_signal.connect(self.on_scan_finished)
        self._scan_thread.start()

    def on_scan_progress(self, current, total, message):
        if total and total > 0:
            self.progress_bar.setValue(int((current / total) * 100))
            self.progress_text.setText(f"{current}/{total}")
            # 只要已开始计时且 current > 0，就计算预估剩余时间
            if self._scan_start_time is not None and current > 0:
                elapsed = time.time() - self._scan_start_time
                avg_per = elapsed / current
                remaining = max(0.0, (total - current) * avg_per)
                mins, secs = divmod(int(remaining), 60)
                self.progress_eta.setText(f"预估剩余时间: {mins:02d}:{secs:02d}")
        else:
            # 无法获取 total 时，显示为未知
            self.progress_eta.setText("预估剩余时间: --:--")
        if message:
            self.log(message)

    def on_scan_finished(self, face_infos, groups, was_stopped, current, total):
        self.model.set_scan_result(face_infos)
        self.model.set_groups(groups)
        self.progress_bar.setValue(100)
        self.btn_scan.setEnabled(True)
        self.btn_select.setEnabled(True)
        self.btn_regroup.setEnabled(True)
        self.btn_export.setEnabled(True)
        self.btn_export_faces.setEnabled(True)
        self.btn_save_project.setEnabled(True)
        self.btn_load_project.setEnabled(True)
        self.btn_stop.setEnabled(False)
        self.threshold_slider.setEnabled(True)
        self.multi_combo.setEnabled(True)

        # 扫描结束后，高亮导出步骤
        self.btn_scan.setProperty("primary", False)
        self.btn_scan.style().unpolish(self.btn_scan)
        self.btn_scan.style().polish(self.btn_scan)
        self.btn_export.setProperty("primary", True)
        self.btn_export.style().unpolish(self.btn_export)
        self.btn_export.style().polish(self.btn_export)

        if was_stopped:
            self.log("扫描已停止。")
            self._show_info_dialog(
                "扫描已停止",
                f"扫描已停止。本次仅处理 {current}/{total} 张照片，当前分组并非完整结果，请谨慎导出。",
            )
        else:
            self.log(f"扫描完成，共 {len(face_infos)} 张人脸，{len(groups)} 个人物")
            self._show_info_dialog(
                "扫描完成",
                f"扫描完成。\n共检测到 {len(face_infos)} 张人脸，分成 {len(groups)} 个人物。",
            )

        # 无论扫描正常结束还是被停止，用户点击对话框「确定」后隐藏顶部进度显示
        self.progress_bar.setVisible(False)
        self.progress_text.setVisible(False)
        self.progress_eta.setVisible(False)

        # 加载该文件夹已保存的人物姓名
        if self.current_folder:
            names_map = load_names(self.current_folder)
            face_infos = self.model.get_face_infos()
            for gi, group in enumerate(groups):
                assigned = None
                for face_index in group:
                    if face_index >= len(face_infos):
                        continue
                    info = face_infos[face_index]
                    key = self._make_group_name_key(info)
                    if key in names_map:
                        assigned = names_map[key]
                        break
                if assigned:
                    self.model.set_group_name(gi, assigned)
        self.update_ui_from_model()

    def stop_scan(self):
        """停止当前扫描（尽快在下一张图片时生效）。"""
        if self._scan_thread and self._scan_thread.isRunning():
            self._scan_thread.requestInterruption()
            self.log("已请求停止扫描，将在当前照片处理完成后停止。")

    def regroup_from_slider(self):
        if self.model.get_face_count() == 0:
            self.log("请先完成扫描再重新分组。")
            return
        self._config = load_config()
        tolerance = slider_to_tolerance(self.threshold_slider.value(), self._config)
        self.model.regroup(tolerance)
        self.log(f"已按阈值 {tolerance:.2f} 重新分组，共 {self.model.get_group_count()} 个人物")
        self.update_ui_from_model()

    def update_ui_from_model(self):
        """根据 model 中的分组和人脸数据刷新中间展示区。"""
        # 清空旧内容与姓名编辑框记录
        self.group_name_edits = []
        while self.display_layout.count():
            item = self.display_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.setParent(None)

        face_infos = self.model.get_face_infos()
        groups = self.model.get_groups()

        for idx, group in enumerate(groups):
            card = QWidget()
            card_layout = QVBoxLayout()
            card.setLayout(card_layout)
            card.setFixedWidth(150)
            card.setObjectName("PersonCard")
            card.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

            label = QLabel(f"{len(group)} 张照片")
            label.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter)

            img_label = QLabel()
            img_label.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter)
            img_label.setFixedSize(72, 72)
            if group:
                face_index = group[0]
                if face_index < len(face_infos):
                    face_img = face_infos[face_index]["face_image"]
                    h, w = face_img.shape[:2]
                    ch = face_img.shape[2] if face_img.ndim > 2 else 1
                    bytes_per_line = ch * w
                    qimg = QImage(
                        face_img.tobytes(), w, h, bytes_per_line, QImage.Format.Format_RGB888
                    )
                    pixmap = QPixmap.fromImage(qimg).scaled(
                        72, 72, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
                    )
                    rounded = self._make_round_pixmap(pixmap, 72)
                    img_label.setPixmap(rounded)

            name_edit = QLineEdit()
            name_edit.setPlaceholderText("填写姓名（可选）")
            name_edit.setFixedWidth(130)
            # 默认填入「人物1 / 2 / 3...」，如果已有名称则优先使用已有名称
            default_name = f"人物{idx + 1}"
            name_edit.setText(self.model.get_group_name(idx) or default_name)
            name_edit.textChanged.connect(lambda t, i=idx: self.model.set_group_name(i, t))
            self.group_name_edits.append(name_edit)

            btn_del = QPushButton("删除该人物")
            btn_del.clicked.connect(lambda checked, i=idx: self._delete_group(i))

            card_layout.addWidget(label, 0, Qt.AlignmentFlag.AlignHCenter)
            card_layout.addWidget(img_label, 0, Qt.AlignmentFlag.AlignHCenter)
            card_layout.addWidget(name_edit)
            card_layout.addWidget(btn_del)

            row = idx // 3
            col = idx % 3
            self.display_layout.addWidget(card, row, col, Qt.AlignmentFlag.AlignTop)

    def _make_round_pixmap(self, pixmap: QPixmap, size: int) -> QPixmap:
        """将方形头像裁剪为圆形，更接近相册人物样式。"""
        target = QPixmap(size, size)
        target.fill(Qt.GlobalColor.transparent)
        painter = QPainter(target)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        path = QPainterPath()
        path.addEllipse(0, 0, size, size)
        painter.setClipPath(path)
        painter.drawPixmap(0, 0, size, size, pixmap)
        painter.end()
        return target

    def _toggle_advanced(self, checked: bool):
        self.advanced_container.setVisible(checked)
        self.advanced_toggle_btn.setText("高级设置 ▾" if checked else "高级设置 ▸")

    def _on_theme_changed(self, index: int):
        self._current_theme = "dark" if index == 0 else "light"
        self.apply_theme(self._current_theme)

    def apply_theme(self, theme: str):
        """应用统一的界面样式（深色 / 浅色）。"""
        if theme == "dark":
            self._apply_dark_theme()
        else:
            self._apply_light_theme()

    def _apply_dark_theme(self):
        self.setStyleSheet(
            """
            QMainWindow {
                background-color: #18181B;
            }
            QWidget#LeftPanel {
                background-color: #1F1F23;
            }
            QLabel {
                color: #E5E5F0;
            }
            QLabel#AppTitle {
                font-size: 20px;
                font-weight: 600;
                padding: 8px 0;
            }
            QLabel#ProgressLabel {
                font-weight: 600;
            }
            QLabel#FooterLabel {
                color: #9EA0B3;
                font-size: 11px;
                padding: 4px 16px 8px 0;
            }
            QPushButton {
                background-color: #3B82F6;
                color: #FFFFFF;
                border-radius: 10px;
                padding: 6px 12px;
                border: none;
            }
            QPushButton#AdvancedToggle {
                background-color: transparent;
                border: none;
                color: #9EA0B3;
                padding-left: 0;
                padding-right: 0;
                text-align: left;
            }
            QPushButton#AdvancedToggle:hover {
                color: #E5E5F0;
                text-decoration: underline;
            }
            QPushButton#ThresholdHelp {
                background-color: transparent;
                border: none;
                color: #E5E5F0;
                padding: 0;
            }
            QPushButton#ThresholdHelp:hover {
                background-color: transparent;
                color: #FFFFFF;
                text-decoration: none;
            }
            QPushButton:hover {
                background-color: #4C8DF7;
            }
            QPushButton:pressed {
                background-color: #2F6FDA;
            }
            QPushButton:disabled {
                background-color: #3A3A3A;
                color: #7C7C8A;
                border: 1px solid #3A3A3A;
            }
            QLineEdit, QComboBox, QTextEdit {
                background-color: #202027;
                color: #E5E5F0;
                border-radius: 8px;
                border: 1px solid #2F2F36;
                padding: 4px 6px;
            }
            QScrollArea {
                background-color: #171821;
                border: none;
            }
            QWidget#PersonCard {
                background-color: #26262B;
                border-radius: 12px;
                border: 1px solid #2F2F36;
            }
            QWidget#RightPanel {
                background-color: #1F2028;
            }
            QWidget#AdvancedPanel {
                background-color: transparent;
                border-top: 1px solid #333344;
                margin-top: 6px;
                padding-top: 6px;
            }
            QProgressBar {
                background-color: #202027;
                border-radius: 6px;
                border: 1px solid #2F2F36;
                color: #E5E5F0;
            }
            QProgressBar::chunk {
                background-color: #3B82F6;
                border-radius: 6px;
            }
            """
        )

    def _apply_light_theme(self):
        self.setStyleSheet(
            """
            QMainWindow {
                background-color: #F5F5F7;
            }
            QWidget#LeftPanel {
                background-color: #FFFFFF;
            }
            QLabel {
                color: #202124;
            }
            QLabel#AppTitle {
                font-size: 20px;
                font-weight: 600;
                padding: 8px 0;
            }
            QLabel#ProgressLabel {
                font-weight: 600;
            }
            QLabel#FooterLabel {
                color: #7A7A7A;
                font-size: 11px;
                padding: 4px 16px 8px 0;
            }
            QPushButton {
                background-color: #007AFF;
                color: #FFFFFF;
                border-radius: 10px;
                padding: 6px 14px;
                border: none;
            }
            QPushButton#AdvancedToggle {
                background-color: transparent;
                border: none;
                color: #7A7A7A;
                padding-left: 0;
                padding-right: 0;
                text-align: left;
            }
            QPushButton#AdvancedToggle:hover {
                color: #202124;
                text-decoration: underline;
            }
            QPushButton#ThresholdHelp {
                background-color: transparent;
                border: none;
                color: #007AFF;
                padding: 0;
            }
            QPushButton#ThresholdHelp:hover {
                background-color: transparent;
                color: #268FFF;
                text-decoration: none;
            }
            QPushButton:hover {
                background-color: #268FFF;
            }
            QPushButton:pressed {
                background-color: #0060D1;
            }
            QPushButton:disabled {
                background-color: #E0E0E0;
                color: #9E9E9E;
            }
            QLineEdit, QComboBox, QTextEdit {
                background-color: #FFFFFF;
                color: #202124;
                border-radius: 10px;
                border: 1px solid #DADADA;
                padding: 4px 6px;
            }
            QScrollArea {
                background-color: #F5F5F7;
                border: none;
            }
            QWidget#PersonCard {
                background-color: #FFFFFF;
                border-radius: 14px;
                border: none;
            }
            QWidget#AdvancedPanel {
                background-color: #F9F9FB;
                border-top: 1px solid #E0E0E0;
                margin-top: 6px;
                padding-top: 6px;
            }
            QProgressBar {
                background-color: #FFFFFF;
                border-radius: 8px;
                border: 1px solid #DADADA;
                color: #202124;
            }
            QProgressBar::chunk {
                background-color: #007AFF;
                border-radius: 8px;
            }
            """
        )

    def log(self, msg):
        self.log_output.append(msg)
        logging.getLogger("FaceSort").info(msg)

    def _show_threshold_help(self):
        self._show_info_dialog(
            "阈值说明",
            "数值越小越严格，更容易把不同的人分开；\n"
            "数值越大越宽松，更容易把同一人聚在一起。",
        )

    def _delete_group(self, group_index):
        if self.model.delete_group(group_index):
            self.log(f"已删除人物 {group_index + 1}，其原图将导出到「未识别」。")
            self.update_ui_from_model()

    def get_group_folder_name(self, group_index: int) -> str:
        """从 model 取人物名称，生成安全文件夹名。"""
        base = self.model.get_group_name(group_index) or f"人物_{group_index + 1:03d}"
        invalid = '<>:"/\\|?*'
        safe = "".join("_" if c in invalid else c for c in base)
        return safe or f"人物_{group_index + 1:03d}"

    def update_threshold_label(self):
        self._config = load_config()
        tol = slider_to_tolerance(self.threshold_slider.value(), self._config)
        self.threshold_label.setText(f"识别阈值（左松右严） 当前: {tol:.3f}")

    def export_face_previews(self):
        """
        将当前识别到的所有人脸头像缩小后，导出到临时文件夹，便于人工检查分组是否正确。
        结构：FaceSort_头像预览/人物_001/0001.jpg 等。
        """
        if not self.current_folder:
            self.log("请先选择照片文件夹。")
            return
        if self.model.get_face_count() == 0 or self.model.get_group_count() == 0:
            self.log("请先完成扫描并分组，再导出头像预览。")
            return

        preview_root = os.path.join(self.current_folder, "FaceSort_头像预览")
        os.makedirs(preview_root, exist_ok=True)

        face_infos = self.model.get_face_infos()
        groups = self.model.get_groups()

        saved = 0
        for gi, group in enumerate(groups):
            folder_name = self.get_group_folder_name(gi)
            person_folder = os.path.join(preview_root, folder_name)
            os.makedirs(person_folder, exist_ok=True)
            for idx_in_group, face_index in enumerate(group):
                if face_index >= len(face_infos):
                    continue
                face_img = face_infos[face_index]["face_image"]
                try:
                    small = resize_face_image(face_img, target_size=(256, 256))
                    img = Image.fromarray(small)
                    out_path = os.path.join(person_folder, f"{idx_in_group + 1:04d}.jpg")
                    img.save(out_path, format="JPEG")
                    saved += 1
                except Exception as e:
                    self.log(f"保存头像失败: {e}")

        self.log(f"头像预览导出完成，共 {saved} 张，路径: {preview_root}")

    def start_export(self):
        if not self.current_folder:
            self.log("请先选择照片文件夹，再导出。")
            return
        if self.model.get_group_count() == 0:
            self.log("请先完成扫描并分组，再导出。")
            return

        from utils import list_image_files

        export_root = os.path.join(self.current_folder, "FaceSort_导出")
        os.makedirs(export_root, exist_ok=True)

        try:
            image_files = list_image_files(self.current_folder)
            total_size = 0
            for full, _ in image_files:
                try:
                    total_size += os.path.getsize(full)
                except OSError:
                    continue
            usage = shutil.disk_usage(export_root)
            if usage.free < total_size * 3:
                self.log("磁盘剩余空间不足（需要至少原始照片大小的 3 倍），“开始执行”已取消。")
                return
        except Exception as e:
            self.log(f"空间检测失败：{e}，为安全起见取消导出。")
            return

        image_person_map = self.model.get_image_person_mapping()
        multi_limit = self.multi_combo.currentIndex() + 1  # 1, 2, 或 3
        all_files = {full for full, _ in list_image_files(self.current_folder)}
        recognized_files = set(image_person_map.keys())
        unrecognized_files = (all_files - recognized_files) | self.model.get_deleted_group_file_paths()

        # 估算复制张数用于确认
        copy_count = 0
        for file_path, group_indices in image_person_map.items():
            n = len(set(group_indices))
            if n > multi_limit:
                copy_count += 1
            else:
                copy_count += n
        copy_count += len(unrecognized_files)

        ok = self._ask_yes_no(
            "确认导出",
            f"将根据当前分组导出到「FaceSort_导出」，预计复制约 {copy_count} 张图片。是否继续？",
        )
        if not ok:
            return

        def copy_to_folder(src_path, dst_folder):
            os.makedirs(dst_folder, exist_ok=True)
            dst_path = os.path.join(dst_folder, os.path.basename(src_path))
            try:
                shutil.copy2(src_path, dst_path)
            except Exception as e:
                self.log(f"复制失败 {src_path} -> {dst_folder}: {e}")

        multi_folder = os.path.join(export_root, "多人照片")
        for file_path, group_indices in image_person_map.items():
            unique_groups = sorted(set(group_indices))
            n = len(unique_groups)
            if n == 0:
                continue
            if n > multi_limit:
                copy_to_folder(file_path, multi_folder)
            else:
                for gi in unique_groups:
                    folder_name = self.get_group_folder_name(gi)
                    person_folder = os.path.join(export_root, folder_name)
                    copy_to_folder(file_path, person_folder)

        if unrecognized_files:
            unknown_folder = os.path.join(export_root, "未识别")
            for file_path in unrecognized_files:
                copy_to_folder(file_path, unknown_folder)

        if self.current_folder:
            names_dict = self._build_names_dict_for_folder()
            save_names(self.current_folder, names_dict)

        self.log(f"导出完成，结果保存在: {export_root}")

    def save_project_file(self):
        if not self.current_folder:
            self.log("请先选择照片文件夹并完成扫描，再保存项目。")
            return
        if self.model.get_face_count() == 0:
            self.log("当前无分组结果，无法保存项目。")
            return
        save_project(
            self.current_folder,
            self.model.get_face_infos(),
            self.model.get_groups(),
            self.model.get_all_group_names(),
        )
        self.log("项目已保存到 FaceSort_Data/projects。")

    def load_project_file(self):
        folder = QFileDialog.getExistingDirectory(self, "选择要加载的项目对应的照片文件夹")
        if not folder:
            return
        proj = load_project(folder)
        if proj is None:
            self.log("未找到该项目或项目文件损坏。")
            return
        face_entries, groups, group_names = proj
        face_infos = build_face_infos_from_cache(folder, face_entries)
        if face_infos is None:
            self.log("缓存不完整，无法恢复项目，请重新扫描该文件夹。")
            return
        self.current_folder = folder
        self.model.set_scan_result(face_infos)
        self.model.set_groups(groups)
        self.model.set_all_group_names(group_names)
        self.update_ui_from_model()
        self.log(f"已加载项目：{folder}")

    def closeEvent(self, event):
        if self.current_folder and self.model.get_group_count() > 0:
            names_dict = self._build_names_dict_for_folder()
            save_names(self.current_folder, names_dict)
        event.accept()

    def _toggle_log(self, checked: bool):
        """底部日志区域折叠/展开。"""
        self.log_output.setVisible(checked)
        self.log_toggle_btn.setText("▲ 收起处理详情" if checked else "▼ 查看处理详情")

    def _make_group_name_key(self, info: dict) -> str:
        """根据人脸所在图片为该组生成一个稳定键，用于姓名保存与恢复。"""
        path = info.get("file_path") or ""
        # 使用完整路径作为 key，可唯一标识一张图片
        return path

    def _build_names_dict_for_folder(self) -> dict:
        """构建 {稳定键: 姓名}，避免因为分组索引变化导致姓名错位。"""
        face_infos = self.model.get_face_infos()
        groups = self.model.get_groups()
        result: dict[str, str] = {}
        for gi, group in enumerate(groups):
            name = self.model.get_group_name(gi)
            if not name:
                continue
            if not group:
                continue
            # 取该组中的第一张脸对应的图片作为代表
            face_index = group[0]
            if face_index >= len(face_infos):
                continue
            key = self._make_group_name_key(face_infos[face_index])
            if key:
                result[key] = name
        return result

    def _show_info_dialog(self, title: str, text: str):
        """统一的信息提示窗口，文本固定为深色，背景为浅色，避免在深色主题下难以辨认。"""
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Information)
        box.setWindowTitle(title)
        box.setText(text)
        box.setStandardButtons(QMessageBox.StandardButton.Ok)
        box.setStyleSheet(
            """
            QMessageBox {
                background-color: #FFFFFF;
            }
            QMessageBox QLabel {
                color: #202124;
            }
            QMessageBox QPushButton {
                background-color: #007AFF;
                color: #FFFFFF;
                border-radius: 8px;
                padding: 4px 10px;
                border: none;
            }
            QMessageBox QPushButton:hover {
                background-color: #268FFF;
            }
            """
        )
        box.exec()

    def _ask_yes_no(self, title: str, text: str) -> bool:
        """统一的确认对话框，按钮与文本均使用浅底深字风格。"""
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle(title)
        box.setText(text)
        box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        box.setDefaultButton(QMessageBox.StandardButton.No)
        box.setStyleSheet(
            """
            QMessageBox {
                background-color: #FFFFFF;
            }
            QMessageBox QLabel {
                color: #202124;
            }
            QMessageBox QPushButton {
                background-color: #007AFF;
                color: #FFFFFF;
                border-radius: 8px;
                padding: 4px 10px;
                border: none;
            }
            QMessageBox QPushButton:hover {
                background-color: #268FFF;
            }
            """
        )
        result = box.exec()
        return result == QMessageBox.StandardButton.Yes


def create_app():
    from PyQt6.QtWidgets import QApplication
    app = QApplication(sys.argv)
    window = FaceSortUI()
    window.show()
    return app, window


if __name__ == "__main__":
    from PyQt6.QtWidgets import QApplication
    app = QApplication(sys.argv)
    window = FaceSortUI()
    window.show()
    sys.exit(app.exec())
