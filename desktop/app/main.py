#!/usr/bin/env python3
"""Kaveh Video Studio - local desktop control center for AI Video Editing."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import shutil
import sys
import time
import urllib.error
import urllib.request
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from PySide6.QtCore import QProcess, QProcessEnvironment, Qt, QTimer, QUrl
from PySide6.QtGui import QAction, QFont, QPixmap, QIcon
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtMultimediaWidgets import QVideoWidget
from PySide6.QtWidgets import (
    QApplication, QComboBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QAbstractItemView,
    QLabel, QMainWindow, QMessageBox, QProgressBar, QPushButton, QSplitter,
    QTabWidget, QTextEdit, QVBoxLayout, QWidget, QListWidget, QListWidgetItem, QInputDialog, QLineEdit, QScrollArea,
    QTableWidget, QTableWidgetItem, QSlider, QStackedWidget,
)

VIDEO_EXTENSIONS = {".mp4", ".mov", ".m4v", ".mxf", ".avi", ".mkv", ".webm", ".mpg", ".mpeg"}
STAGES = [
    ("inventory", "شناخت ویدئو و مشخصات رسانه", 5),
    ("scenes", "تشخیص صحنه‌ها و کات‌ها", 12),
    ("keyframes", "استخراج فریم‌های کلیدی", 10),
    ("visual", "مقایسه بصری با رفرنس", 15),
    ("audio", "تحلیل صدا و گفتار", 15),
    ("transcript", "اصلاح و آماده‌سازی متن فارسی", 12),
    ("edit", "طراحی تصمیم‌های تدوین", 12),
    ("graphics", "طراحی نوشته و موشن‌گرافیک", 8),
    ("render", "رندر و کنترل کیفیت خروجی", 11),
]


class StudioWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.root = self._resolve_workspace_root()
        self.process: QProcess | None = None
        self.tool_process: QProcess | None = None
        self.tool_action_after_finish: str | None = None
        self.external_apps = self._load_external_apps()
        self.started_at = 0.0
        self.current_mode = ""
        self.current_stage = 0
        self.session_dir: Path | None = None
        self.media_player = QMediaPlayer(self)
        self.media_audio_output = QAudioOutput(self)
        self.media_player.setAudioOutput(self.media_audio_output)
        self.media_video_widget = QVideoWidget()
        self.media_player.setVideoOutput(self.media_video_widget)
        self.timeline_preview_process: QProcess | None = None
        self.timeline_preview_output: Path | None = None
        self.timeline_preview_pixmap: QPixmap | None = None
        self.timeline_proxy_process: QProcess | None = None
        self.timeline_proxy_output: Path | None = None
        self.timeline_proxy_temp: Path | None = None
        self.timeline_proxy_clip_id: str | None = None
        self.timeline_proxy_mode = "clip"
        self.timeline_sequence_duration_frames = 0
        self.timeline_player = QMediaPlayer(self)
        self.timeline_audio_output = QAudioOutput(self)
        self.timeline_audio_output.setMuted(True)
        self.timeline_player.setAudioOutput(self.timeline_audio_output)
        self.timeline_preview_audio_enabled = False
        self.timeline_player.positionChanged.connect(self._on_timeline_player_position_changed)
        self.timeline_player.playbackStateChanged.connect(self._on_timeline_player_state_changed)
        self.timeline_player.errorOccurred.connect(self._on_timeline_player_error)
        self.setWindowTitle("Kaveh Video Studio | AI Video Editing")
        self.resize(1240, 820)
        self.setMinimumSize(980, 680)
        self._build_ui()
        self._refresh_lists()
        self._log("نرم‌افزار آماده است. ابتدا رفرنس‌ها را اضافه و تحلیل کنید.")

    def _build_ui(self) -> None:
        central = QWidget()
        central.setObjectName("central")
        root_layout = QVBoxLayout(central)
        root_layout.setContentsMargins(24, 20, 24, 20)
        root_layout.setSpacing(16)

        header = QHBoxLayout()
        brand = QVBoxLayout()
        title = QLabel("KAVEH VIDEO STUDIO")
        title.setObjectName("brand")
        subtitle = QLabel("مرکز تحلیل رفرنس، تدوین هوشمند و کنترل کیفیت")
        subtitle.setObjectName("muted")
        brand.addWidget(title)
        brand.addWidget(subtitle)
        header.addLayout(brand)
        header.addStretch()
        self.status = QLabel("آماده")
        self.status.setObjectName("status")
        header.addWidget(self.status)
        root_layout.addLayout(header)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._references_tab(), "کتابخانه رسانه‌ها")
        self.tabs.addTab(self._production_tab(), "تولید ویدئو")
        self.tabs.addTab(self._timeline_tab(), "تایم‌لاین تدوین")
        self.tabs.addTab(self._tools_tab(), "مرکز ابزارها")
        self.tabs.addTab(self._reports_tab(), "گزارش‌ها و سوابق")
        root_layout.addWidget(self.tabs, 1)

        self.progress_label = QLabel("در انتظار شروع عملیات")
        self.progress_label.setObjectName("muted")
        root_layout.addWidget(self.progress_label)
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        root_layout.addWidget(self.progress)
        self.setCentralWidget(central)

        self.setStyleSheet("""
            QWidget#central { background:#111827; color:#e5e7eb; font-family:'Vazirmatn','Segoe UI'; font-size:13px; }
            QLabel#brand { color:#f8fafc; font-size:23px; font-weight:800; letter-spacing:2px; }
            QLabel#muted { color:#94a3b8; }
            QLabel#status { background:#1e293b; color:#a7f3d0; padding:8px 16px; border-radius:12px; }
            QFrame#panel { background:#182235; border:1px solid #29364b; border-radius:16px; }
            QPushButton { background:#394b68; color:#f8fafc; border:0; border-radius:9px; padding:10px 16px; font-weight:600; }
            QPushButton:hover { background:#4b6388; }
            QPushButton:disabled { background:#273449; color:#718096; }
            QPushButton#primary { background:#7657d5; }
            QPushButton#primary:hover { background:#886be5; }
            QPushButton#danger { background:#713b49; }
            QListWidget, QTextEdit, QComboBox { background:#0f172a; border:1px solid #29364b; border-radius:10px; padding:8px; color:#e2e8f0; min-height:30px; }
            QPushButton { min-height:38px; padding:9px 16px; }
            QComboBox { min-height:38px; padding:5px 10px; }
            QLabel { min-height:22px; }
            QTabBar::tab { min-height:30px; padding:10px 18px; }
            QTabWidget::pane { border:1px solid #29364b; border-radius:12px; padding:10px; }
            QTabBar::tab { background:#182235; color:#94a3b8; padding:11px 20px; margin-right:5px; border-radius:8px; }
            QTabBar::tab:selected { background:#394b68; color:#fff; }
            QProgressBar { background:#0f172a; border:1px solid #29364b; border-radius:7px; height:15px; text-align:center; }
            QProgressBar::chunk { background:#8b70e8; border-radius:6px; }
        """)

    def _panel(self, title: str, hint: str = "") -> tuple[QFrame, QVBoxLayout]:
        frame = QFrame()
        frame.setObjectName("panel")
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(16, 14, 16, 14)
        label = QLabel(title)
        label.setStyleSheet("font-size:16px;font-weight:700;color:#f8fafc")
        layout.addWidget(label)
        if hint:
            note = QLabel(hint)
            note.setObjectName("muted")
            note.setWordWrap(True)
            layout.addWidget(note)
        return frame, layout

    def _references_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setSpacing(12)
        actions = QHBoxLayout()
        for label, handler in (("افزودن خام", self._add_raw), ("افزودن رفرنس", self._add_references), ("تحلیل رفرنس‌ها", self._analyze_references), ("به‌روزرسانی", self._refresh_lists)):
            button = QPushButton(label)
            if label == "تحلیل رفرنس‌ها":
                button.setObjectName("primary")
            button.clicked.connect(handler)
            actions.addWidget(button)
        actions.addStretch()
        layout.addLayout(actions)
        split = QSplitter(Qt.Horizontal)
        raw_panel, raw_box = self._panel("ویدئوهای خام", "ویدئوهای اصلی پروژه")
        self.raw_list = QListWidget()
        ref_panel, ref_box = self._panel("کتابخانه رفرنس‌ها", "نمونه‌های تدوین و سبک دلخواه")
        self.reference_list = QListWidget()
        for widget in (self.raw_list, self.reference_list):
            widget.setViewMode(QListWidget.IconMode)
            widget.setIconSize(QPixmap(160, 90).size())
            widget.setGridSize(__import__("PySide6.QtCore", fromlist=["QSize"]).QSize(190, 142))
            widget.setResizeMode(QListWidget.Adjust)
            widget.setMovement(QListWidget.Static)
            widget.setMinimumHeight(220)
            widget.currentItemChanged.connect(lambda current, previous: self._preview_media_item(current))
        raw_box.addWidget(self.raw_list)
        ref_box.addWidget(self.reference_list)
        split.addWidget(raw_panel)
        split.addWidget(ref_panel)
        layout.addWidget(split, 3)
        preview, preview_box = self._panel("پیش‌نمایش ویدئو", "یک ویدئو را انتخاب کن تا تصویر واقعی آن پخش شود.")
        row = QHBoxLayout()
        self.media_video_widget.setMinimumSize(420, 236)
        row.addWidget(self.media_video_widget, 2)
        self.media_info = QLabel("ویدئویی انتخاب نشده است.")
        self.media_info.setWordWrap(True)
        self.media_info.setObjectName("muted")
        row.addWidget(self.media_info, 1)
        preview_box.addLayout(row)
        controls = QHBoxLayout()
        for label, action in (("پخش", self.media_player.play), ("مکث", self.media_player.pause), ("توقف", self.media_player.stop)):
            button = QPushButton(label)
            button.clicked.connect(action)
            controls.addWidget(button)
        controls.addStretch()
        preview_box.addLayout(controls)
        layout.addWidget(preview, 2)
        return page

    def _thumbnail_for(self, path: Path) -> QIcon:
        cache = self.root / "Out" / "Thumbnails"
        cache.mkdir(parents=True, exist_ok=True)
        thumb = cache / (hashlib.sha1(str(path).encode("utf-8")).hexdigest() + ".jpg")
        ffmpeg = self.root / "tools" / "ffmpeg" / "bin" / "ffmpeg.exe"
        if not ffmpeg.is_file():
            ffmpeg = shutil.which("ffmpeg")
        if not thumb.is_file() and ffmpeg:
            try:
                import subprocess
                subprocess.run([str(ffmpeg), "-y", "-ss", "1", "-i", str(path), "-frames:v", "1", "-vf", "scale=320:180:force_original_aspect_ratio=decrease,pad=320:180:(ow-iw)/2:(oh-ih)/2", "-q:v", "4", str(thumb)], capture_output=True, timeout=20, check=False)
            except (OSError, subprocess.TimeoutExpired):
                pass
        pixmap = QPixmap(str(thumb)) if thumb.is_file() else QPixmap(160, 90)
        if pixmap.isNull():
            pixmap = QPixmap(160, 90)
            pixmap.fill(Qt.darkGray)
        return QIcon(pixmap)

    def _preview_media_item(self, item: QListWidgetItem | None) -> None:
        if item is None:
            return
        path = item.data(Qt.UserRole)
        if not path or not Path(path).is_file():
            return
        media = Path(path)
        self.media_info.setText(
            f"{media.name}\n"
            f"حجم: {media.stat().st_size / (1024 * 1024):.1f} MB\n"
            f"مسیر: {media}"
        )
        self.media_info.setToolTip(str(media))
        self.media_player.setSource(QUrl.fromLocalFile(str(media)))
        self.media_player.pause()

    def _production_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        split = QSplitter(Qt.Horizontal)
        left, left_box = self._panel("ورودی‌های تولید", "فایل خام و رفرنس‌های تحلیل‌شده را برای ساخت پروژه تدوین انتخاب کنید.")
        self.source_choice = QComboBox()
        left_box.addWidget(QLabel("ویدئوی خام برای تدوین"))
        left_box.addWidget(self.source_choice)
        self.reference_choice = QComboBox()
        left_box.addWidget(QLabel("رفرنس اصلی برای این تدوین"))
        left_box.addWidget(self.reference_choice)
        self.profile_choice = QComboBox()
        self.profile_choice.addItems(["مستند صنعتی", "کلینیک و پزشکی", "تبلیغاتی", "تحلیل بدون رندر"])
        left_box.addWidget(QLabel("پروفایل بصری و تایپوگرافی"))
        left_box.addWidget(self.profile_choice)
        self.aspect_choice = QComboBox()
        self.aspect_choice.addItem("افقی 16:9 (1920×1080)", "1920x1080")
        self.aspect_choice.addItem("عمودی 9:16 (1080×1920)", "1080x1920")
        self.aspect_choice.addItem("مربع 1:1 (1080×1080)", "1080x1080")
        left_box.addWidget(QLabel("نسبت تصویر خروجی"))
        left_box.addWidget(self.aspect_choice)
        self.fit_choice = QComboBox()
        self.fit_choice.addItem("پر کردن کادر با برش کنترل‌شده", "crop")
        self.fit_choice.addItem("حفظ کامل تصویر با حاشیه", "pad")
        left_box.addWidget(QLabel("نحوه تطبیق تصویر با کادر"))
        left_box.addWidget(self.fit_choice)
        self.music_path: Path | None = None
        music_row = QHBoxLayout()
        self.music_button = QPushButton("انتخاب موسیقی پس‌زمینه")
        self.music_button.clicked.connect(self._choose_music)
        self.music_clear_button = QPushButton("حذف موسیقی")
        self.music_clear_button.clicked.connect(self._clear_music)
        self.music_clear_button.setEnabled(False)
        music_row.addWidget(self.music_button)
        music_row.addWidget(self.music_clear_button)
        left_box.addLayout(music_row)
        self.music_label = QLabel("موسیقی انتخاب نشده؛ صدای اصلی حفظ می‌شود.")
        self.music_label.setObjectName("muted")
        self.music_label.setWordWrap(True)
        left_box.addWidget(self.music_label)
        self.motion_choice = QComboBox()
        self.motion_choice.addItems(["طبیعی و مستند", "حرکت ظریف", "پویا"])
        left_box.addWidget(QLabel("حرکت دوربین"))
        left_box.addWidget(self.motion_choice)
        self.start_button = QPushButton("شروع تحلیل و ساخت پروژه")
        self.start_button.setObjectName("primary")
        self.start_button.clicked.connect(self._start_production)
        left_box.addWidget(self.start_button)
        right, right_box = self._panel("مراحل پردازش", "درصد پیشرفت بر اساس مرحله‌های واقعی گزارش‌شده توسط موتور پردازش به‌روزرسانی می‌شود.")
        self.stage_list = QListWidget()
        for _, name, _ in STAGES:
            self.stage_list.addItem(QListWidgetItem("○  " + name))
        right_box.addWidget(self.stage_list, 1)
        self.stop_button = QPushButton("توقف عملیات")
        self.stop_button.setObjectName("danger")
        self.stop_button.setEnabled(False)
        self.stop_button.clicked.connect(self._stop_process)
        right_box.addWidget(self.stop_button)
        left_scroll = QScrollArea()
        left_scroll.setWidgetResizable(True)
        left_scroll.setFrameShape(QFrame.NoFrame)
        left_scroll.setWidget(left)
        right_scroll = QScrollArea()
        right_scroll.setWidgetResizable(True)
        right_scroll.setFrameShape(QFrame.NoFrame)
        right_scroll.setWidget(right)
        split.addWidget(left_scroll)
        split.addWidget(right_scroll)
        split.setSizes([520, 520])
        layout.addWidget(split, 1)
        return page

    def _resolve_workspace_root(self) -> Path:
        candidates = []
        if getattr(sys, "frozen", False):
            executable_dir = Path(sys.executable).resolve().parent
            candidates.extend([executable_dir, *executable_dir.parents])
        else:
            candidates.extend(Path(__file__).resolve().parents)
        for candidate in candidates:
            if (candidate / "scripts" / "run_pipeline.py").is_file():
                return candidate
        return candidates[0] if candidates else Path.cwd()

    def _load_external_apps(self) -> dict:
        config = self.root / "config" / "desktop_apps.json"
        try:
            data = json.loads(config.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, json.JSONDecodeError):
            return {}

    def _save_external_apps(self) -> None:
        config = self.root / "config" / "desktop_apps.json"
        config.parent.mkdir(parents=True, exist_ok=True)
        config.write_text(json.dumps(self.external_apps, ensure_ascii=False, indent=2), encoding="utf-8")

    def _timeline_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        panel, box = self._panel(
            "تایم‌لاین چندلایه پروژه",
            "تغییر غیرمخرب ترتیب نماها در لایه تصویر؛ صدای لینک‌شده، زیرنویس و نشانگرهای داخل هر نما همراه آن جابه‌جا می‌شوند. پیشنهادها تا زمان تأیید انسانی اعمال نمی‌شوند.",
        )
        actions = QHBoxLayout()
        refresh = QPushButton("بارگذاری آخرین تایم‌لاین")
        refresh.clicked.connect(self._refresh_timeline)
        approve = QPushButton("تأیید بررسی آیتم")
        approve.clicked.connect(lambda: self._set_timeline_review_status("approved"))
        reject = QPushButton("رد آیتم")
        reject.clicked.connect(lambda: self._set_timeline_review_status("rejected"))
        move_up = QPushButton("انتقال نما به بالا")
        move_up.clicked.connect(lambda: self._move_timeline_clip("up"))
        move_down = QPushButton("انتقال نما به پایین")
        move_down.clicked.connect(lambda: self._move_timeline_clip("down"))
        adjust_start = QPushButton("تنظیم مرز شروع نما")
        adjust_start.clicked.connect(lambda: self._adjust_timeline_cut("start"))
        adjust_end = QPushButton("تنظیم مرز پایان نما")
        adjust_end.clicked.connect(lambda: self._adjust_timeline_cut("end"))
        reset_review = QPushButton("بازگردانی به بررسی")
        reset_review.clicked.connect(lambda: self._set_timeline_review_status("pending"))
        export_timeline = QPushButton("ساخت پروژه تدوین Premiere")
        export_timeline.clicked.connect(self._export_edited_timeline_to_premiere)
        export_reviews = QPushButton("خروجی وضعیت بازبینی برای Premiere")
        export_reviews.clicked.connect(self._export_timeline_review_markers)
        open_folder = QPushButton("باز کردن پوشه پروژه‌های تدوین")
        open_folder.clicked.connect(lambda: self._open_path(self.root / "Out" / "Analysis" / "edit_plan"))
        actions.addWidget(refresh)
        actions.addWidget(approve)
        actions.addWidget(reject)
        actions.addWidget(move_up)
        actions.addWidget(move_down)
        actions.addWidget(adjust_start)
        actions.addWidget(adjust_end)
        actions.addWidget(reset_review)
        actions.addWidget(export_timeline)
        actions.addWidget(export_reviews)
        actions.addWidget(open_folder)
        actions.addStretch()
        box.addLayout(actions)
        audio_actions = QHBoxLayout()
        add_music = QPushButton("افزودن موسیقی به A2")
        add_music.clicked.connect(lambda: self._add_a2_audio("music"))
        add_sfx = QPushButton("افزودن افکت صوتی به A2")
        add_sfx.clicked.connect(lambda: self._add_a2_audio("sfx"))
        edit_audio = QPushButton("تنظیم کلیپ صوتی انتخاب‌شده")
        edit_audio.clicked.connect(self._edit_a2_audio)
        toggle_audio = QPushButton("قطع / وصل کلیپ صوتی")
        toggle_audio.clicked.connect(self._toggle_a2_audio_mute)
        remove_audio = QPushButton("حذف کلیپ صوتی")
        remove_audio.clicked.connect(self._remove_a2_audio)
        for control in (add_music, add_sfx, edit_audio, toggle_audio, remove_audio):
            audio_actions.addWidget(control)
        audio_actions.addStretch()
        box.addLayout(audio_actions)
        self.timeline_project_path = None
        self.timeline_project = None
        self.timeline_row_refs = []
        self.timeline_clip_refs = []
        self.timeline_summary = QLabel("هنوز تایم‌لاین ساخته نشده است.")
        self.timeline_summary.setObjectName("muted")
        self.timeline_summary.setWordWrap(True)
        box.addWidget(self.timeline_summary)

        preview_row = QHBoxLayout()
        self.timeline_preview_image = QLabel("برای مشاهده فریم، یک کلیپ از لایه تصویر را انتخاب کنید.")
        self.timeline_preview_image.setAlignment(Qt.AlignCenter)
        self.timeline_preview_image.setMinimumSize(480, 270)
        self.timeline_preview_image.setMaximumHeight(340)
        self.timeline_preview_image.setStyleSheet(
            "background:#0b1220;border:1px solid #29364b;border-radius:10px;color:#94a3b8;padding:8px"
        )
        self.timeline_video_widget = QVideoWidget()
        self.timeline_video_widget.setMinimumSize(480, 270)
        self.timeline_preview_stack = QStackedWidget()
        self.timeline_preview_stack.addWidget(self.timeline_preview_image)
        self.timeline_preview_stack.addWidget(self.timeline_video_widget)
        self.timeline_player.setVideoOutput(self.timeline_video_widget)
        preview_row.addWidget(self.timeline_preview_stack, 2)
        preview_controls = QVBoxLayout()
        self.timeline_preview_info = QLabel("پیش‌نمایش فریم انتخاب‌شده")
        self.timeline_preview_info.setObjectName("muted")
        self.timeline_preview_info.setWordWrap(True)
        preview_controls.addWidget(self.timeline_preview_info)
        preview_controls.addWidget(QLabel("موقعیت فریم در نمای انتخاب‌شده"))
        self.timeline_preview_slider = QSlider(Qt.Horizontal)
        self.timeline_preview_slider.setRange(0, 0)
        self.timeline_preview_slider.setEnabled(False)
        self.timeline_preview_slider.valueChanged.connect(self._update_timeline_preview_frame_label)
        self.timeline_preview_slider.sliderReleased.connect(self._seek_or_render_timeline_preview)
        preview_controls.addWidget(self.timeline_preview_slider)
        self.timeline_preview_frame_label = QLabel("—")
        self.timeline_preview_frame_label.setObjectName("muted")
        preview_controls.addWidget(self.timeline_preview_frame_label)
        self.timeline_play_button = QPushButton("پخش نما")
        self.timeline_play_button.setEnabled(False)
        self.timeline_play_button.clicked.connect(self._toggle_timeline_playback)
        preview_controls.addWidget(self.timeline_play_button)
        self.timeline_sequence_play_button = QPushButton("پخش کل تایم‌لاین")
        self.timeline_sequence_play_button.setEnabled(False)
        self.timeline_sequence_play_button.clicked.connect(self._toggle_timeline_sequence_playback)
        preview_controls.addWidget(self.timeline_sequence_play_button)
        self.timeline_audio_button = QPushButton("صدای خاموش")
        self.timeline_audio_button.setCheckable(True)
        self.timeline_audio_button.setChecked(False)
        self.timeline_audio_button.clicked.connect(self._toggle_timeline_preview_audio)
        preview_controls.addWidget(self.timeline_audio_button)
        preview_button = QPushButton("نمایش فریم")
        preview_button.clicked.connect(self._render_timeline_preview)
        preview_controls.addWidget(preview_button)
        preview_controls.addStretch()
        preview_row.addLayout(preview_controls, 1)
        box.addLayout(preview_row)

        self.timeline_table = QTableWidget(0, 6)
        self.timeline_table.setHorizontalHeaderLabels(
            ["لایه", "نوع", "شروع (ثانیه)", "پایان (ثانیه)", "مدت", "محتوا / وضعیت"]
        )
        self.timeline_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.timeline_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.timeline_table.setAlternatingRowColors(True)
        self.timeline_table.horizontalHeader().setStretchLastSection(True)
        self.timeline_table.setMinimumHeight(260)
        self.timeline_table.itemSelectionChanged.connect(self._on_timeline_selection_changed)
        box.addWidget(self.timeline_table, 1)
        layout.addWidget(panel, 1)
        return page

    def _refresh_timeline(self) -> None:
        directory = self.root / "Out" / "Analysis" / "edit_plan"
        candidates = sorted(
            directory.glob("*_timeline_project.json"),
            key=lambda item: item.stat().st_mtime,
            reverse=True,
        ) if directory.is_dir() else []
        if not candidates:
            self.timeline_table.setRowCount(0)
            self.timeline_row_refs = []
            self.timeline_clip_refs = []
            self.timeline_project_path = None
            self.timeline_project = None
            self._clear_timeline_preview()
            self.timeline_sequence_play_button.setEnabled(False)
            self.timeline_summary.setText("تایم‌لاینی پیدا نشد؛ ابتدا تحلیل و تولید پروژه را اجرا کنید.")
            return
        path = candidates[0]
        try:
            project = json.loads(path.read_text(encoding="utf-8-sig"))
            if project.get("schema") != "kaveh-video-timeline" or project.get("schema_version") != 1:
                raise ValueError("نسخه یا ساختار تایم‌لاین پشتیبانی نمی‌شود.")
            sidecar = path.with_suffix(".reviews.json")
            if sidecar.is_file():
                scripts_dir = str(self.root / "scripts")
                if scripts_dir not in sys.path:
                    sys.path.insert(0, scripts_dir)
                from build_timeline_project import apply_review_decisions
                saved_decisions = json.loads(sidecar.read_text(encoding="utf-8-sig"))
                apply_review_decisions(project, saved_decisions)
            settings = project["project"]
            fps = settings["frame_rate"]["numerator"] / settings["frame_rate"]["denominator"]
            if fps <= 0:
                raise ValueError("فریم‌ریت تایم‌لاین نامعتبر است.")
            rows = []
            row_refs = []
            clip_refs = []
            review_labels = {"pending": "در انتظار بررسی", "approved": "تأیید بررسی", "rejected": "رد شده"}
            for track in project.get("tracks", []):
                track_name = str(track.get("name", track.get("id", "—")))
                track_type = str(track.get("type", "—"))
                for clip in track.get("clips", []):
                    start = int(clip.get("timeline_in_frame", 0))
                    end = int(clip.get("timeline_out_frame", start))
                    if start < 0 or end <= start:
                        continue
                    if track_type == "subtitle":
                        detail = str(clip.get("text", ""))[:420]
                    elif track_type == "marker":
                        detail = str(clip.get("label", "نشانگر")) + " — " + str(clip.get("note", ""))
                    elif track_type == "audio":
                        if track.get("id") == "A2":
                            state = "خاموش" if clip.get("muted") or not clip.get("enabled", True) else "فعال"
                            detail = (
                                f"{clip.get('role', 'صدا')} | {clip.get('gain_db', 0)} dB | "
                                f"Fade: {clip.get('fade_in_frames', 0)}/{clip.get('fade_out_frames', 0)} فریم | "
                                f"{'Ducking' if clip.get('ducking', False) else 'بدون Ducking'} | {state}"
                            )
                        else:
                            detail = str(clip.get("role", "صدای اصلی")) + (
                                " — لینک‌شده به تصویر" if clip.get("linked_video_id") else ""
                            )
                    else:
                        detail = str(clip.get("id", "کلیپ"))
                    status = review_labels.get(clip.get("review_status", "pending"), "در انتظار بررسی")
                    detail = f"{detail} | {status}"
                    rows.append((track_name, track_type, start / fps, end / fps, (end-start) / fps, detail))
                    row_refs.append((track.get("id"), clip.get("id")) if clip.get("requires_human_review") else None)
                    clip_refs.append((track.get("id"), clip.get("id")))
            self.timeline_table.setRowCount(len(rows))
            self.timeline_row_refs = row_refs
            self.timeline_clip_refs = clip_refs
            self.timeline_project_path = path
            self.timeline_project = project
            self.timeline_sequence_play_button.setEnabled(bool(project.get("sources")))
            for row_index, values in enumerate(rows):
                for column, value in enumerate(values):
                    item = QTableWidgetItem(f"{value:.3f}" if isinstance(value, float) else str(value))
                    self.timeline_table.setItem(row_index, column, item)
            self.timeline_summary.setText(
                f"پروژه: {settings.get('name', path.stem)} | منبع: {settings.get('source_file', '—')} | "
                f"مدت: {settings['duration_frames'] / fps:.2f} ثانیه | "
                f"{settings['width']}×{settings['height']} | {fps:.3f} fps | "
                f"{len(project.get('tracks', []))} لایه | {len(rows)} آیتم"
            )
            self.timeline_table.resizeColumnsToContents()
            self._clear_timeline_preview()
        except (OSError, UnicodeError, json.JSONDecodeError, KeyError, TypeError, ValueError, ZeroDivisionError) as exc:
            self.timeline_table.setRowCount(0)
            self.timeline_row_refs = []
            self.timeline_clip_refs = []
            self.timeline_project_path = None
            self.timeline_project = None
            self._clear_timeline_preview()
            self.timeline_summary.setText(f"خواندن تایم‌لاین ناموفق بود: {exc}")


    def _save_timeline_audio_edit(self, success_message: str) -> None:
        if not self.timeline_project or not self.timeline_project_path:
            return
        temporary = self.timeline_project_path.with_name(self.timeline_project_path.name + ".tmp")
        temporary.write_text(
            json.dumps(self.timeline_project, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        temporary.replace(self.timeline_project_path)
        self._refresh_timeline()
        self.timeline_summary.setText(self.timeline_summary.text() + " | " + success_message)

    def _selected_timeline_audio_clip(self):
        row = self.timeline_table.currentRow()
        if row < 0 or row >= len(self.timeline_clip_refs) or not self.timeline_project:
            return None
        reference = self.timeline_clip_refs[row]
        if not reference or reference[0] != "A2":
            return None
        track = next(
            (item for item in self.timeline_project.get("tracks", [])
             if isinstance(item, dict) and item.get("id") == "A2"), None
        )
        if not isinstance(track, dict):
            return None
        return next(
            (item for item in track.get("clips", [])
             if isinstance(item, dict) and item.get("id") == reference[1]), None
        )

    def _add_a2_audio(self, role: str) -> None:
        if role not in {"music", "sfx"}:
            return
        if not self.timeline_project or not self.timeline_project_path:
            QMessageBox.information(self, "لایه صوتی A2", "ابتدا یک تایم‌لاین را بارگذاری کنید.")
            return
        path_text, _ = QFileDialog.getOpenFileName(
            self, "انتخاب فایل موسیقی یا افکت صوتی", str(self.root),
            "Audio files (*.wav *.mp3 *.m4a *.aac *.flac *.ogg *.wma *.aiff *.aif);;All files (*)",
        )
        if not path_text:
            return
        try:
            scripts_dir = str(self.root / "scripts")
            if scripts_dir not in sys.path:
                sys.path.insert(0, scripts_dir)
            from export_premiere_xml import probe_audio_media
            from fractions import Fraction
            audio_path = Path(path_text).resolve()
            ffprobe = self.root / "tools" / "ffmpeg" / "bin" / "ffprobe.exe"
            if not ffprobe.is_file():
                raise ValueError("FFprobe پروژه‌ای در tools/ffmpeg/bin پیدا نشد.")
            metadata = probe_audio_media(audio_path, str(ffprobe))
            settings = self.timeline_project["project"]
            rate_data = settings["frame_rate"]
            frame_rate = Fraction(int(rate_data["numerator"]), int(rate_data["denominator"]))
            duration_frames = int(settings["duration_frames"])
            source_frames = round(metadata["duration"] * float(frame_rate))
            start_frame, accepted = QInputDialog.getInt(
                self, "موقعیت فایل صوتی",
                "شروع کلیپ در تایم‌لاین (فریم):", 0, 0, max(0, duration_frames - 1), 1,
            )
            if not accepted:
                return
            available = min(source_frames, duration_frames - start_frame)
            if available <= 0:
                raise ValueError("فایل صوتی در این موقعیت هیچ بازه قابل استفاده‌ای ندارد.")
            clip_length, accepted = QInputDialog.getInt(
                self, "مدت کلیپ صوتی",
                f"مدت کلیپ بر حسب فریم (حداکثر {available}):",
                available, 1, available, 1,
            )
            if not accepted:
                return
            sources = self.timeline_project.setdefault("sources", [])
            source = next(
                (item for item in sources if isinstance(item, dict)
                 and item.get("kind") == "audio"
                 and Path(str(item.get("path", ""))).resolve() == audio_path), None
            )
            if source is None:
                source_number = 1
                existing_ids = {item.get("id") for item in sources if isinstance(item, dict)}
                while f"a2-source-{source_number}" in existing_ids:
                    source_number += 1
                source = {
                    "id": f"a2-source-{source_number}", "path": str(audio_path),
                    "kind": "audio", "has_audio": True,
                }
                sources.append(source)
            tracks = self.timeline_project.setdefault("tracks", [])
            track = next(
                (item for item in tracks if isinstance(item, dict) and item.get("id") == "A2"), None
            )
            if track is None:
                track = {"id": "A2", "type": "audio", "name": "موسیقی و طراحی صدا", "clips": []}
                tracks.append(track)
            clips = track.setdefault("clips", [])
            existing_ids = {item.get("id") for item in clips if isinstance(item, dict)}
            clip_number = 1
            while f"a2-clip-{clip_number}" in existing_ids:
                clip_number += 1
            clips.append({
                "id": f"a2-clip-{clip_number}", "source_ref": source["id"],
                "role": role, "source_in_frame": 0, "source_out_frame": clip_length,
                "timeline_in_frame": start_frame, "timeline_out_frame": start_frame + clip_length,
                "gain_db": 0.0, "fade_in_frames": 0, "fade_out_frames": 0,
                "enabled": True, "muted": False, "ducking": role == "music",
            })
            self._save_timeline_audio_edit(
                "کلیپ موسیقی اضافه شد." if role == "music" else "افکت صوتی اضافه شد."
            )
        except (OSError, UnicodeError, KeyError, TypeError, ValueError, ImportError) as exc:
            QMessageBox.warning(self, "افزودن فایل صوتی ناموفق بود", str(exc))

    def _edit_a2_audio(self) -> None:
        clip = self._selected_timeline_audio_clip()
        if not clip or not self.timeline_project:
            QMessageBox.information(self, "تنظیم لایه صوتی", "ابتدا یک کلیپ از لایه A2 را انتخاب کنید.")
            return
        try:
            from fractions import Fraction
            scripts_dir = str(self.root / "scripts")
            if scripts_dir not in sys.path:
                sys.path.insert(0, scripts_dir)
            from export_premiere_xml import probe_audio_media
            source = next(
                item for item in self.timeline_project.get("sources", [])
                if isinstance(item, dict) and item.get("id") == clip.get("source_ref")
            )
            source_path = Path(source["path"]).resolve()
            ffprobe = self.root / "tools" / "ffmpeg" / "bin" / "ffprobe.exe"
            if not ffprobe.is_file() or not source_path.is_file():
                raise ValueError("فایل صوتی یا FFprobe پروژه‌ای پیدا نشد.")
            metadata = probe_audio_media(source_path, str(ffprobe))
            rate_data = self.timeline_project["project"]["frame_rate"]
            frame_rate = Fraction(int(rate_data["numerator"]), int(rate_data["denominator"]))
            source_total = round(metadata["duration"] * float(frame_rate))
            timeline_total = int(self.timeline_project["project"]["duration_frames"])
            source_in, accepted = QInputDialog.getInt(
                self, "برش منبع صوتی", "شروع از فایل اصلی (فریم):",
                int(clip["source_in_frame"]), 0, max(0, source_total - 1), 1,
            )
            if not accepted:
                return
            available_source = source_total - source_in
            clip_length, accepted = QInputDialog.getInt(
                self, "مدت کلیپ صوتی", "مدت استفاده از فایل (فریم):",
                min(int(clip["source_out_frame"]) - int(clip["source_in_frame"]), available_source),
                1, available_source, 1,
            )
            if not accepted:
                return
            start, accepted = QInputDialog.getInt(
                self, "موقعیت کلیپ صوتی", "شروع کلیپ در تایم‌لاین (فریم):",
                int(clip["timeline_in_frame"]), 0, max(0, timeline_total - clip_length), 1,
            )
            if not accepted:
                return
            gain, accepted = QInputDialog.getDouble(
                self, "شدت صدای کلیپ", "Gain بر حسب dB:",
                float(clip.get("gain_db", 0.0)), -60.0, 12.0, 1,
            )
            if not accepted:
                return
            fade_in, accepted = QInputDialog.getInt(
                self, "Fade In", "مدت محوشدن ابتدا (فریم):",
                min(int(clip.get("fade_in_frames", 0)), clip_length), 0, clip_length, 1,
            )
            if not accepted:
                return
            fade_out, accepted = QInputDialog.getInt(
                self, "Fade Out", "مدت محوشدن انتها (فریم):",
                min(int(clip.get("fade_out_frames", 0)), clip_length), 0, clip_length, 1,
            )
            if not accepted:
                return
            ducking = clip.get("ducking", clip.get("role") == "music")
            if clip.get("role") == "music":
                choice, accepted = QInputDialog.getItem(
                    self, "Ducking موسیقی", "کاهش خودکار موسیقی هنگام گفتار:",
                    ["فعال", "غیرفعال"], 0 if ducking else 1, False,
                )
                if not accepted:
                    return
                ducking = choice == "فعال"
            clip.update({
                "source_in_frame": source_in, "source_out_frame": source_in + clip_length,
                "timeline_in_frame": start, "timeline_out_frame": start + clip_length,
                "gain_db": gain, "fade_in_frames": fade_in, "fade_out_frames": fade_out,
                "ducking": ducking,
            })
            self._save_timeline_audio_edit("برش، موقعیت و تنظیمات کلیپ صوتی ذخیره شد.")
        except (OSError, UnicodeError, KeyError, TypeError, ValueError, ImportError, StopIteration) as exc:
            QMessageBox.warning(self, "ذخیره تنظیمات صوتی ناموفق بود", str(exc))

    def _toggle_a2_audio_mute(self) -> None:
        clip = self._selected_timeline_audio_clip()
        if not clip:
            QMessageBox.information(self, "لایه صوتی", "ابتدا یک کلیپ از لایه A2 را انتخاب کنید.")
            return
        clip["muted"] = not bool(clip.get("muted", False))
        try:
            self._save_timeline_audio_edit("وضعیت صدای کلیپ تغییر کرد.")
        except (OSError, UnicodeError, ValueError) as exc:
            QMessageBox.warning(self, "ذخیره وضعیت صوتی ناموفق بود", str(exc))

    def _remove_a2_audio(self) -> None:
        clip = self._selected_timeline_audio_clip()
        if not clip or not self.timeline_project:
            QMessageBox.information(self, "حذف لایه صوتی", "ابتدا یک کلیپ از لایه A2 را انتخاب کنید.")
            return
        answer = QMessageBox.question(
            self, "حذف کلیپ صوتی", "این کلیپ از تایم‌لاین حذف شود؟",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        track = next(
            item for item in self.timeline_project["tracks"]
            if isinstance(item, dict) and item.get("id") == "A2"
        )
        track["clips"] = [item for item in track.get("clips", []) if item.get("id") != clip.get("id")]
        used_sources = {
            item.get("source_ref")
            for item in track.get("clips", []) if isinstance(item, dict)
        }
        used_sources.update(
            clip_item.get("source_ref")
            for other_track in self.timeline_project.get("tracks", [])
            if isinstance(other_track, dict) and other_track.get("id") != "A2"
            for clip_item in other_track.get("clips", []) if isinstance(clip_item, dict)
        )
        self.timeline_project["sources"] = [
            item for item in self.timeline_project.get("sources", [])
            if not (isinstance(item, dict) and item.get("kind") == "audio"
                    and item.get("id") not in used_sources)
        ]
        try:
            self._save_timeline_audio_edit("کلیپ صوتی حذف شد.")
        except (OSError, UnicodeError, ValueError) as exc:
            QMessageBox.warning(self, "حذف کلیپ صوتی ناموفق بود", str(exc))

    def _stop_timeline_proxy_process(self) -> None:
        process = self.timeline_proxy_process
        self.timeline_proxy_process = None
        if process:
            if process.state() != QProcess.NotRunning:
                process.kill()
                process.waitForFinished(1000)
            process.deleteLater()
        if self.timeline_proxy_temp and self.timeline_proxy_temp.is_file():
            try:
                self.timeline_proxy_temp.unlink()
            except OSError:
                pass
        self.timeline_proxy_temp = None

    def _stop_timeline_playback(self, clear_source: bool = True) -> None:
        self.timeline_player.stop()
        if clear_source:
            self.timeline_player.setSource(QUrl())
        self.timeline_proxy_clip_id = None
        self.timeline_proxy_mode = "clip"
        self.timeline_proxy_output = None
        self._stop_timeline_proxy_process()
        if hasattr(self, "timeline_preview_stack"):
            self.timeline_preview_stack.setCurrentWidget(self.timeline_preview_image)
        if hasattr(self, "timeline_play_button"):
            self.timeline_play_button.setText("پخش نما")
        if hasattr(self, "timeline_sequence_play_button"):
            self.timeline_sequence_play_button.setText("پخش کل تایم‌لاین")

    def _clear_timeline_preview(self) -> None:
        process = self.timeline_preview_process
        self.timeline_preview_process = None
        if process:
            if process.state() != QProcess.NotRunning:
                process.kill()
                process.waitForFinished(1000)
            process.deleteLater()
        self.timeline_preview_output = None
        self.timeline_preview_pixmap = None
        self._stop_timeline_playback()
        if hasattr(self, "timeline_preview_image"):
            self.timeline_preview_image.setPixmap(QPixmap())
            self.timeline_preview_image.setText("برای مشاهده فریم، یک کلیپ از لایه تصویر را انتخاب کنید.")
            self.timeline_preview_info.setText("پیش‌نمایش فریم انتخاب‌شده")
            self.timeline_preview_slider.setRange(0, 0)
            self.timeline_preview_slider.setEnabled(False)
            self.timeline_preview_frame_label.setText("—")
            self.timeline_play_button.setEnabled(False)
            self.timeline_sequence_play_button.setEnabled(False)

    def _selected_timeline_video_clip(self):
        row = self.timeline_table.currentRow()
        if row < 0 or row >= len(self.timeline_clip_refs) or not self.timeline_project:
            return None
        reference = self.timeline_clip_refs[row]
        if not reference or reference[0] != "V1":
            return None
        tracks = {track.get("id"): track for track in self.timeline_project.get("tracks", [])
                  if isinstance(track, dict)}
        video_track = tracks.get("V1", {})
        clip = next((item for item in video_track.get("clips", [])
                     if isinstance(item, dict) and item.get("id") == reference[1]), None)
        if not clip:
            return None
        return clip

    def _on_timeline_selection_changed(self) -> None:
        self._stop_timeline_playback()
        clip = self._selected_timeline_video_clip()
        if not clip:
            self._clear_timeline_preview()
            if self.timeline_table.currentRow() >= 0:
                self.timeline_preview_image.setText("پیش‌نمایش فقط برای کلیپ‌های تصویری لایه V1 فعال است.")
            return
        start = clip.get("source_in_frame")
        end = clip.get("source_out_frame")
        if (isinstance(start, bool) or not isinstance(start, int)
                or isinstance(end, bool) or not isinstance(end, int) or end <= start):
            self._clear_timeline_preview()
            self.timeline_preview_image.setText("بازه فریم این کلیپ معتبر نیست.")
            return
        length = end - start
        self.timeline_preview_slider.setRange(0, length - 1)
        self.timeline_preview_slider.setValue((length - 1) // 2)
        self.timeline_preview_slider.setEnabled(True)
        self.timeline_play_button.setEnabled(True)
        self._update_timeline_preview_frame_label()
        self._render_timeline_preview()

    def _update_timeline_preview_frame_label(self) -> None:
        clip = self._selected_timeline_video_clip()
        if not clip:
            self.timeline_preview_frame_label.setText("—")
            return
        offset = self.timeline_preview_slider.value()
        source_frame = int(clip["source_in_frame"]) + offset
        self.timeline_preview_frame_label.setText(
            f"فریم منبع: {source_frame} | موقعیت در نما: {offset + 1} از "
            f"{int(clip['source_out_frame']) - int(clip['source_in_frame'])}"
        )

    def _seek_or_render_timeline_preview(self) -> None:
        if (self.timeline_proxy_mode == "sequence" and self.timeline_proxy_output
                and self.timeline_proxy_output.is_file()):
            rate = self.timeline_project["project"]["frame_rate"]
            numerator, denominator = int(rate["numerator"]), int(rate["denominator"])
            self.timeline_player.setPosition(round(self.timeline_preview_slider.value() * 1000 * denominator / numerator))
            return
        clip = self._selected_timeline_video_clip()
        if not clip:
            return
        if (self.timeline_proxy_clip_id == clip.get("id")
                and self.timeline_proxy_output and self.timeline_proxy_output.is_file()):
            rate = self.timeline_project["project"]["frame_rate"]
            numerator, denominator = int(rate["numerator"]), int(rate["denominator"])
            self.timeline_player.setPosition(
                round(self.timeline_preview_slider.value() * 1000 * denominator / numerator)
            )
        else:
            self._render_timeline_preview()

    def _toggle_timeline_preview_audio(self, enabled: bool) -> None:
        self.timeline_preview_audio_enabled = bool(enabled)
        self.timeline_audio_output.setMuted(not self.timeline_preview_audio_enabled)
        self.timeline_audio_button.setText(
            "صدای روشن" if self.timeline_preview_audio_enabled else "صدای خاموش"
        )
        if not self.timeline_preview_audio_enabled:
            message = "صدای پیش‌نمایش خاموش است."
        elif self.timeline_proxy_mode == "sequence":
            message = "صدای اصلی، موسیقی و افکت‌های فعال A2 پخش می‌شوند."
        else:
            message = "صدای اصلی فایل خام فعال است."
        self.timeline_preview_info.setText(message)

    def _toggle_timeline_sequence_playback(self) -> None:
        if not self.timeline_project or not self.timeline_project_path:
            return
        if (self.timeline_proxy_mode == "sequence" and self.timeline_proxy_output
                and self.timeline_proxy_output.is_file() and self.timeline_player.source().isValid()):
            if self.timeline_player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
                self.timeline_player.pause()
            else:
                if self.timeline_player.duration() > 0 and self.timeline_player.position() >= self.timeline_player.duration() - 80:
                    self.timeline_player.setPosition(0)
                self.timeline_preview_stack.setCurrentWidget(self.timeline_video_widget)
                self.timeline_player.play()
            return
        self._build_timeline_sequence_proxy()

    def _build_timeline_sequence_proxy(self) -> None:
        try:
            scripts_dir = str(self.root / "scripts")
            if scripts_dir not in sys.path:
                sys.path.insert(0, scripts_dir)
            from timeline_preview import build_sequence_proxy_arguments, resolve_preview_sequence
            sequence = resolve_preview_sequence(self.timeline_project)
            if not self.timeline_project_path or not self.timeline_project_path.is_file():
                raise ValueError("فایل پروژه تایم‌لاین پیدا نشد.")
            for segment in sequence["segments"]:
                if not Path(segment["source_path"]).is_file():
                    raise ValueError(f"فایل منبع پیدا نشد: {segment['source_path']}")
            audio_clips = [
                clip for clip in sequence.get("audio_track", {}).get("clips", [])
                if clip.get("enabled", True) and not clip.get("muted", False)
            ]
            for clip in audio_clips:
                if not Path(clip["source_path"]).is_file():
                    raise ValueError(f"فایل موسیقی یا افکت پیدا نشد: {clip['source_path']}")
            ffmpeg = self.root / "tools" / "ffmpeg" / "bin" / "ffmpeg.exe"
            if not ffmpeg.is_file():
                raise ValueError("FFmpeg پروژه‌ای در tools/ffmpeg/bin پیدا نشد.")
            signature = {
                "timeline_mtime": self.timeline_project_path.stat().st_mtime_ns,
                "segments": [
                    {**segment, "source_mtime": Path(segment["source_path"]).stat().st_mtime_ns}
                    for segment in sequence["segments"]
                ],
                "audio_clips": [
                    {**clip, "source_mtime": Path(clip["source_path"]).stat().st_mtime_ns}
                    for clip in audio_clips
                ],
            }
            digest = hashlib.sha256(json.dumps(signature, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:20]
            cache_dir = self.root / "Out" / "PreviewCache"
            cache_dir.mkdir(parents=True, exist_ok=True)
            output = cache_dir / f"{self.timeline_project_path.stem}_full_{digest}.mp4"
            temporary = output.with_name(output.stem + ".part.mp4")
            self._stop_timeline_proxy_process()
            self.timeline_player.stop()
            self.timeline_player.setSource(QUrl())
            self.timeline_proxy_mode = "sequence"
            self.timeline_proxy_clip_id = "__sequence__"
            self.timeline_proxy_output = output
            self.timeline_proxy_temp = temporary
            self.timeline_sequence_duration_frames = sequence["duration_frames"]
            self.timeline_preview_slider.setRange(0, max(0, sequence["duration_frames"] - 1))
            self.timeline_preview_slider.setValue(0)
            self.timeline_preview_slider.setEnabled(True)
            self.timeline_sequence_play_button.setEnabled(False)
            self.timeline_preview_info.setText(
                "در حال ساخت پیش‌نمایش کل تایم‌لاین با صدای اصلی، موسیقی و افکت‌ها…"
                if audio_clips else "در حال ساخت پیش‌نمایش پیوسته کل تایم‌لاین…"
            )
            if output.is_file() and output.stat().st_size > 0:
                self.timeline_proxy_temp = None
                self._load_timeline_preview_proxy(output)
                return
            process = QProcess(self)
            self.timeline_proxy_process = process
            process.setProgram(str(ffmpeg))
            process.setArguments(build_sequence_proxy_arguments(sequence, str(temporary)))
            process.setProcessChannelMode(QProcess.MergedChannels)
            process.finished.connect(
                lambda code, status, current=process, target=output, temp=temporary:
                self._timeline_proxy_process_finished(current, target, temp, code, status)
            )
            process.errorOccurred.connect(
                lambda error, current=process:
                self._timeline_proxy_process_error(current, error)
            )
            process.start()
        except (OSError, KeyError, TypeError, ValueError, ZeroDivisionError) as exc:
            self.timeline_sequence_play_button.setEnabled(True)
            self.timeline_preview_info.setText(f"ساخت پیش‌نمایش کل تایم‌لاین ناموفق: {exc}")

    def _toggle_timeline_playback(self) -> None:
        clip = self._selected_timeline_video_clip()
        if not clip or not self.timeline_project:
            return
        if (self.timeline_proxy_clip_id == clip.get("id")
                and self.timeline_proxy_output and self.timeline_proxy_output.is_file()
                and self.timeline_player.source().isValid()):
            if self.timeline_player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
                self.timeline_player.pause()
            else:
                if self.timeline_player.duration() > 0 and self.timeline_player.position() >= self.timeline_player.duration() - 80:
                    self.timeline_player.setPosition(0)
                self.timeline_preview_stack.setCurrentWidget(self.timeline_video_widget)
                self.timeline_player.play()
            return
        self._build_timeline_preview_proxy(clip)

    def _build_timeline_preview_proxy(self, clip: dict) -> None:
        try:
            scripts_dir = str(self.root / "scripts")
            if scripts_dir not in sys.path:
                sys.path.insert(0, scripts_dir)
            from timeline_preview import build_preview_proxy_arguments, resolve_preview_clip
            preview = resolve_preview_clip(self.timeline_project, str(clip.get("id", "")))
            source_entry = next((item for item in self.timeline_project.get("sources", [])
                                 if isinstance(item, dict) and item.get("kind") == "video"), None)
            source_path = Path(source_entry.get("path", "")) if source_entry else None
            if not source_path or not source_path.is_file():
                raise ValueError("فایل ویدئوی خام این تایم‌لاین پیدا نشد.")
            ffmpeg = self.root / "tools" / "ffmpeg" / "bin" / "ffmpeg.exe"
            if not ffmpeg.is_file():
                raise ValueError("FFmpeg پروژه‌ای در tools/ffmpeg/bin پیدا نشد.")
            cache_dir = self.root / "Out" / "PreviewCache"
            cache_dir.mkdir(parents=True, exist_ok=True)
            clip_token = "".join(char for char in str(clip.get("id", "clip"))
                                 if char.isalnum() or char in "-_")[:48] or "clip"
            output = cache_dir / (
                f"{self.timeline_project_path.stem}_{clip_token}_"
                f"{clip['source_in_frame']}_{clip['source_out_frame']}_"
                f"{source_path.stat().st_mtime_ns}_av2.mp4"
            )
            temporary = output.with_name(output.stem + ".part.mp4")
            self._stop_timeline_proxy_process()
            self.timeline_player.stop()
            self.timeline_player.setSource(QUrl())
            self.timeline_proxy_mode = "clip"
            self.timeline_proxy_clip_id = str(clip.get("id"))
            self.timeline_proxy_output = output
            self.timeline_proxy_temp = temporary
            self.timeline_play_button.setEnabled(False)
            self.timeline_preview_info.setText("در حال ساخت پیش‌نمایش ویدئویی کم‌حجم…")
            if output.is_file() and output.stat().st_size > 0:
                self.timeline_proxy_temp = None
                self._load_timeline_preview_proxy(output)
                return
            process = QProcess(self)
            self.timeline_proxy_process = process
            process.setProgram(str(ffmpeg))
            process.setArguments(build_preview_proxy_arguments(
                str(source_path), str(temporary),
                preview["source_start_seconds"], preview["duration_seconds"]
            ))
            process.setProcessChannelMode(QProcess.MergedChannels)
            process.finished.connect(
                lambda code, status, current=process, target=output, temp=temporary:
                self._timeline_proxy_process_finished(current, target, temp, code, status)
            )
            process.errorOccurred.connect(
                lambda error, current=process:
                self._timeline_proxy_process_error(current, error)
            )
            process.start()
        except (OSError, KeyError, TypeError, ValueError, ZeroDivisionError) as exc:
            self.timeline_play_button.setEnabled(True)
            self.timeline_preview_info.setText(f"ساخت پیش‌نمایش ویدئویی ناموفق: {exc}")

    def _timeline_proxy_process_finished(self, process, output: Path, temporary: Path,
                                         exit_code: int, exit_status: QProcess.ExitStatus) -> None:
        if process is not self.timeline_proxy_process:
            process.deleteLater()
            return
        self.timeline_proxy_process = None
        process.deleteLater()
        if exit_code == 0 and exit_status == QProcess.NormalExit and temporary.is_file() and temporary.stat().st_size:
            try:
                temporary.replace(output)
                self.timeline_proxy_temp = None
                self._load_timeline_preview_proxy(output)
            except OSError as exc:
                self.timeline_preview_info.setText(f"ذخیره پیش‌نمایش ناموفق: {exc}")
                self.timeline_play_button.setEnabled(True)
        else:
            self.timeline_proxy_temp = None
            self.timeline_preview_info.setText("ساخت پیش‌نمایش ویدئویی ناموفق بود؛ FFmpeg و کدک H.264 را بررسی کنید.")
            self.timeline_play_button.setEnabled(True)

    def _timeline_proxy_process_error(self, process, error: QProcess.ProcessError) -> None:
        if process is not self.timeline_proxy_process:
            process.deleteLater()
            return
        self.timeline_proxy_process = None
        self.timeline_proxy_temp = None
        self.timeline_preview_info.setText(f"اجرای FFmpeg برای پیش‌نمایش ناموفق بود: {error}")
        self.timeline_play_button.setEnabled(True)
        self.timeline_sequence_play_button.setEnabled(True)
        process.deleteLater()

    def _load_timeline_preview_proxy(self, output: Path) -> None:
        self.timeline_proxy_output = output
        self.timeline_preview_stack.setCurrentWidget(self.timeline_video_widget)
        self.timeline_player.setSource(QUrl.fromLocalFile(str(output)))
        self.timeline_player.setPosition(0)
        self.timeline_player.play()
        self.timeline_play_button.setEnabled(True)
        self.timeline_sequence_play_button.setEnabled(True)
        self.timeline_audio_output.setMuted(not self.timeline_preview_audio_enabled)
        self.timeline_preview_info.setText(
            "پیش‌نمایش آماده است؛ صدا خاموش است."
            if not self.timeline_preview_audio_enabled
            else (
                "پیش‌نمایش آماده است؛ صدای اصلی و لایه‌های A2 در میکس شنیده می‌شوند."
                if self.timeline_proxy_mode == "sequence"
                else "پیش‌نمایش آماده است؛ صدای اصلی فایل خام فعال است."
            )
        )

    def _on_timeline_player_position_changed(self, position_ms: int) -> None:
        if self.timeline_proxy_mode == "sequence" and self.timeline_project:
            rate = self.timeline_project["project"]["frame_rate"]
            numerator, denominator = int(rate["numerator"]), int(rate["denominator"])
            frame = round(position_ms * numerator / (1000 * denominator))
            self.timeline_preview_slider.blockSignals(True)
            self.timeline_preview_slider.setValue(max(0, min(self.timeline_preview_slider.maximum(), frame)))
            self.timeline_preview_slider.blockSignals(False)
            self.timeline_preview_frame_label.setText(
                f"فریم تایم‌لاین: {frame} از {self.timeline_sequence_duration_frames}"
            )
            return
        clip = self._selected_timeline_video_clip()
        if not clip or not self.timeline_project or self.timeline_proxy_clip_id != clip.get("id"):
            return
        rate = self.timeline_project["project"]["frame_rate"]
        numerator, denominator = int(rate["numerator"]), int(rate["denominator"])
        offset = round(position_ms * numerator / (1000 * denominator))
        self.timeline_preview_slider.blockSignals(True)
        self.timeline_preview_slider.setValue(max(0, min(self.timeline_preview_slider.maximum(), offset)))
        self.timeline_preview_slider.blockSignals(False)
        self._update_timeline_preview_frame_label()

    def _on_timeline_player_state_changed(self, state: QMediaPlayer.PlaybackState) -> None:
        playing = state == QMediaPlayer.PlaybackState.PlayingState
        if self.timeline_proxy_mode == "sequence":
            self.timeline_play_button.setText("پخش نما")
            self.timeline_sequence_play_button.setText("مکث" if playing else "پخش کل تایم‌لاین")
        else:
            self.timeline_play_button.setText("مکث" if playing else "پخش نما")
            self.timeline_sequence_play_button.setText("پخش کل تایم‌لاین")

    def _on_timeline_player_error(self, error: QMediaPlayer.Error, error_string: str) -> None:
        if error != QMediaPlayer.Error.NoError:
            self.timeline_preview_info.setText(f"پخش پیش‌نمایش ناموفق: {error_string}")
            if self.timeline_proxy_mode == "sequence":
                self.timeline_sequence_play_button.setText("تلاش دوباره")
            else:
                self.timeline_play_button.setText("تلاش دوباره")

    def _render_timeline_preview(self) -> None:
        clip = self._selected_timeline_video_clip()
        project = self.timeline_project
        if not clip or not project or not self.timeline_project_path:
            return
        try:
            settings = project["project"]
            rate = settings["frame_rate"]
            numerator, denominator = int(rate["numerator"]), int(rate["denominator"])
            if numerator <= 0 or denominator <= 0:
                raise ValueError("فریم‌ریت پروژه نامعتبر است.")
            scripts_dir = str(self.root / "scripts")
            if scripts_dir not in sys.path:
                sys.path.insert(0, scripts_dir)
            from timeline_preview import resolve_preview_frame
            preview = resolve_preview_frame(
                project, str(clip.get("id", "")), self.timeline_preview_slider.value()
            )
            source_frame = preview["source_frame"]
            timestamp = float(preview["timestamp_seconds"])
            source_entry = next((item for item in project.get("sources", [])
                                 if isinstance(item, dict) and item.get("kind") == "video"), None)
            source_path = Path(source_entry.get("path", "")) if source_entry else None
            if not source_path or not source_path.is_file():
                raise ValueError("فایل ویدئوی خام این تایم‌لاین پیدا نشد.")
            ffmpeg = self.root / "tools" / "ffmpeg" / "bin" / "ffmpeg.exe"
            if not ffmpeg.is_file():
                raise ValueError("FFmpeg پروژه‌ای در tools/ffmpeg/bin پیدا نشد.")
            cache_dir = self.root / "Out" / "PreviewCache"
            cache_dir.mkdir(parents=True, exist_ok=True)
            clip_token = "".join(char for char in str(clip.get("id", "clip"))
                                 if char.isalnum() or char in "-_")[:48] or "clip"
            cache_name = (
                f"{self.timeline_project_path.stem}_{clip_token}_"
                f"{source_frame}_{source_path.stat().st_mtime_ns}.jpg"
            )
            output = cache_dir / cache_name
            previous_process = self.timeline_preview_process
            self.timeline_preview_process = None
            if previous_process:
                if previous_process.state() != QProcess.NotRunning:
                    previous_process.kill()
                    previous_process.waitForFinished(1000)
                previous_process.deleteLater()
            self.timeline_preview_info.setText(
                f"در حال استخراج فریم {source_frame} از ویدئوی اصلی…"
            )
            self.timeline_preview_frame_label.setText(
                f"فریم منبع: {source_frame} | زمان منبع: {timestamp:.3f} ثانیه"
            )
            if output.is_file() and output.stat().st_size > 0:
                self._show_timeline_preview(output)
                return
            process = QProcess(self)
            self.timeline_preview_process = process
            self.timeline_preview_output = output
            process.setProgram(str(ffmpeg))
            process.setArguments([
                "-hide_banner", "-loglevel", "error", "-ss", f"{timestamp:.9f}",
                "-i", str(source_path), "-an", "-frames:v", "1",
                "-vf", "scale=960:540:force_original_aspect_ratio=decrease",
                "-q:v", "3", "-y", str(output),
            ])
            process.setProcessChannelMode(QProcess.MergedChannels)
            process.finished.connect(
                lambda code, status, current=process, target=output:
                self._timeline_preview_process_finished(current, target, code, status)
            )
            process.errorOccurred.connect(
                lambda error, current=process:
                self._timeline_preview_process_error(current, error)
            )
            process.start()
        except (OSError, KeyError, TypeError, ValueError, ZeroDivisionError) as exc:
            self.timeline_preview_info.setText(f"پیش‌نمایش ناموفق: {exc}")
            self.timeline_preview_image.setText("استخراج فریم انجام نشد.")

    def _timeline_preview_process_finished(self, process, output: Path, exit_code: int,
                                           exit_status: QProcess.ExitStatus) -> None:
        if process is not self.timeline_preview_process:
            process.deleteLater()
            return
        self.timeline_preview_process = None
        process.deleteLater()
        if exit_code == 0 and exit_status == QProcess.NormalExit and output.is_file() and output.stat().st_size:
            self._show_timeline_preview(output)
        else:
            self.timeline_preview_info.setText("استخراج فریم ناموفق بود؛ مسیر منبع و FFmpeg را بررسی کنید.")
            self.timeline_preview_image.setText("فریم قابل نمایش نیست.")

    def _timeline_preview_process_error(self, process, error: QProcess.ProcessError) -> None:
        if process is not self.timeline_preview_process:
            process.deleteLater()
            return
        self.timeline_preview_process = None
        self.timeline_preview_info.setText(f"اجرای FFmpeg ناموفق بود: {error}")
        self.timeline_preview_image.setText("فریم قابل نمایش نیست.")
        process.deleteLater()

    def _show_timeline_preview(self, path: Path) -> None:
        pixmap = QPixmap(str(path))
        if pixmap.isNull():
            self.timeline_preview_info.setText("فایل پیش‌نمایش تصویر معتبر نیست.")
            self.timeline_preview_image.setText("فریم قابل نمایش نیست.")
            return
        self.timeline_preview_pixmap = pixmap
        self.timeline_preview_stack.setCurrentWidget(self.timeline_preview_image)
        self._scale_timeline_preview()

    def _scale_timeline_preview(self) -> None:
        if self.timeline_preview_pixmap and not self.timeline_preview_pixmap.isNull():
            self.timeline_preview_image.setPixmap(
                self.timeline_preview_pixmap.scaled(
                    self.timeline_preview_image.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation
                )
            )
            self.timeline_preview_info.setText(
                f"پیش‌نمایش آماده است | {self.timeline_preview_pixmap.width()}×"
                f"{self.timeline_preview_pixmap.height()}"
            )

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if hasattr(self, "timeline_preview_image"):
            self._scale_timeline_preview()

    def _export_edited_timeline_to_premiere(self) -> None:
        if not self.timeline_project_path or not self.timeline_project_path.is_file() or not self.timeline_project:
            QMessageBox.information(self, "خروجی Premiere", "ابتدا آخرین تایم‌لاین را بارگذاری کنید.")
            return
        if self.tool_process and self.tool_process.state() != QProcess.NotRunning:
            QMessageBox.information(self, "ابزار فعال", "ابتدا اجرای ابزار فعلی تمام شود.")
            return
        sources = self.timeline_project.get("sources", [])
        source_path = Path(sources[0].get("path", "")) if sources and isinstance(sources[0], dict) else None
        if not source_path or not source_path.is_file():
            QMessageBox.warning(self, "ویدئوی خام موجود نیست", "مسیر منبع ویدئو در پروژه پیدا نشد.")
            return
        python = self.root / "tools" / "python310" / "python.exe"
        if not python.is_file():
            QMessageBox.warning(self, "Python پروژه‌ای موجود نیست", "Runtime داخل tools/python310 پیدا نشد.")
            return
        exporter = self.root / "scripts" / "export_premiere_xml.py"
        if not exporter.is_file():
            QMessageBox.warning(self, "ابزار خروجی موجود نیست", str(exporter))
            return
        output = self.timeline_project_path.with_name(
            self.timeline_project_path.stem.replace("_timeline_project", "_edited_premiere") + ".xml"
        )
        self.timeline_premiere_output = output
        self.tool_process = QProcess(self)
        self.tool_action_after_finish = "timeline_premiere_export"
        self.tool_progress.setRange(0, 0)
        self.tool_process.setWorkingDirectory(str(self.root))
        environment = QProcessEnvironment.systemEnvironment()
        ffmpeg_bin = self.root / "tools" / "ffmpeg" / "bin"
        if ffmpeg_bin.is_dir():
            environment.insert("PATH", str(ffmpeg_bin) + os.pathsep + os.environ.get("PATH", ""))
        self.tool_process.setProcessEnvironment(environment)
        self.tool_process.setProgram(str(python))
        self.tool_process.setArguments([
            str(exporter), "--timeline", str(self.timeline_project_path),
            "--input", str(source_path), "--output", str(output),
        ])
        self.tool_process.setProcessChannelMode(QProcess.MergedChannels)
        self.tool_process.readyReadStandardOutput.connect(self._read_tool_output)
        self.tool_process.finished.connect(self._tool_process_finished)
        self.tool_process.errorOccurred.connect(self._tool_process_error)
        self.tool_process.start()
        self._log("ساخت توالی Premiere از نسخه ویرایش‌شده تایم‌لاین شروع شد.")

    def _export_timeline_review_markers(self) -> None:
        if not self.timeline_project_path or not self.timeline_project_path.is_file():
            QMessageBox.information(self, "خروجی Premiere", "ابتدا آخرین تایم‌لاین را بارگذاری کنید.")
            return
        if self.tool_process and self.tool_process.state() != QProcess.NotRunning:
            QMessageBox.information(self, "ابزار فعال", "ابتدا اجرای ابزار فعلی تمام شود.")
            return
        python = self.root / "tools" / "python310" / "python.exe"
        if not python.is_file():
            QMessageBox.warning(self, "Python پروژه‌ای موجود نیست",
                                "Runtime داخل tools/python310 پیدا نشد.")
            return
        exporter = self.root / "scripts" / "export_premiere_review_decisions.py"
        if not exporter.is_file():
            QMessageBox.warning(self, "ابزار خروجی موجود نیست", str(exporter))
            return
        output = self.timeline_project_path.with_name(
            self.timeline_project_path.name.replace("_timeline_project.json", "_premiere_review_decisions.tsv")
        )
        self.review_export_output = output
        self.tool_process = QProcess(self)
        self.tool_action_after_finish = "timeline_review_export"
        self.tool_progress.setRange(0, 0)
        self.tool_process.setWorkingDirectory(str(self.root))
        self.tool_process.setProgram(str(python))
        self.tool_process.setArguments([
            str(exporter), "--timeline", str(self.timeline_project_path), "--output", str(output),
        ])
        self.tool_process.setProcessChannelMode(QProcess.MergedChannels)
        self.tool_process.readyReadStandardOutput.connect(self._read_tool_output)
        self.tool_process.finished.connect(self._tool_process_finished)
        self.tool_process.errorOccurred.connect(self._tool_process_error)
        self.tool_process.start()
        self._log("ساخت نشانگرهای وضعیت بازبینی برای Premiere آغاز شد؛ هیچ برشی اعمال نمی‌شود.")


    def _move_timeline_clip(self, direction: str) -> None:
        row = self.timeline_table.currentRow()
        if row < 0 or row >= len(self.timeline_row_refs):
            QMessageBox.information(self, "ویرایش تایم‌لاین", "ابتدا یک نمای تصویری از لایه V1 را انتخاب کنید.")
            return
        reference = self.timeline_row_refs[row]
        if not reference or reference[0] != "V1" or not self.timeline_project or not self.timeline_project_path:
            QMessageBox.information(self, "ویرایش تایم‌لاین", "برای تغییر ترتیب، یک کلیپ تصویری از لایه V1 را انتخاب کنید.")
            return
        try:
            scripts_dir = str(self.root / "scripts")
            if scripts_dir not in sys.path:
                sys.path.insert(0, scripts_dir)
            from build_timeline_project import move_timeline_clip, save_review_decisions
            move_timeline_clip(self.timeline_project, reference[1], direction)
            temporary = self.timeline_project_path.with_name(self.timeline_project_path.name + ".tmp")
            temporary.write_text(json.dumps(self.timeline_project, ensure_ascii=False, indent=2), encoding="utf-8")
            temporary.replace(self.timeline_project_path)
            save_review_decisions(self.timeline_project_path.with_suffix(".reviews.json"), self.timeline_project)
            self._refresh_timeline()
            self.timeline_summary.setText(self.timeline_summary.text() + " | ترتیب نماها ذخیره شد.")
        except (OSError, UnicodeError, ValueError, ImportError) as exc:
            QMessageBox.warning(self, "تغییر ترتیب انجام نشد", str(exc))


    def _adjust_timeline_cut(self, edge: str) -> None:
        row = self.timeline_table.currentRow()
        if row < 0 or row >= len(self.timeline_row_refs):
            QMessageBox.information(self, "تنظیم مرز نما", "ابتدا یک نمای تصویری از لایه V1 را انتخاب کنید.")
            return
        reference = self.timeline_row_refs[row]
        if not reference or reference[0] != "V1" or not self.timeline_project or not self.timeline_project_path:
            QMessageBox.information(self, "تنظیم مرز نما", "این عملیات فقط برای کلیپ‌های تصویری لایه V1 فعال است.")
            return
        label = "شروع نما" if edge == "start" else "پایان نما"
        delta, accepted = QInputDialog.getInt(
            self, "تنظیم دقیق مرز تدوین",
            f"تغییر مرز {label} بر حسب فریم (مثبت یا منفی):",
            1, -10000, 10000, 1,
        )
        if not accepted:
            return
        try:
            scripts_dir = str(self.root / "scripts")
            if scripts_dir not in sys.path:
                sys.path.insert(0, scripts_dir)
            from build_timeline_project import adjust_timeline_cut, save_review_decisions
            adjust_timeline_cut(self.timeline_project, reference[1], edge, delta)
            temporary = self.timeline_project_path.with_name(self.timeline_project_path.name + ".tmp")
            temporary.write_text(json.dumps(self.timeline_project, ensure_ascii=False, indent=2), encoding="utf-8")
            temporary.replace(self.timeline_project_path)
            save_review_decisions(self.timeline_project_path.with_suffix(".reviews.json"), self.timeline_project)
            self._refresh_timeline()
            self.timeline_summary.setText(self.timeline_summary.text() + f" | مرز {label} به‌اندازه {delta:+d} فریم تنظیم شد.")
        except (OSError, UnicodeError, ValueError, ImportError) as exc:
            QMessageBox.warning(self, "تنظیم مرز انجام نشد", str(exc))

    def _set_timeline_review_status(self, status: str) -> None:
        if status not in {"pending", "approved", "rejected"}:
            return
        row = self.timeline_table.currentRow()
        if row < 0 or row >= len(self.timeline_row_refs):
            QMessageBox.information(self, "بازبینی تایم‌لاین", "ابتدا یک آیتم قابل بازبینی را انتخاب کنید.")
            return
        reference = self.timeline_row_refs[row]
        if not reference or not self.timeline_project or not self.timeline_project_path:
            QMessageBox.information(self, "بازبینی تایم‌لاین", "این آیتم برای بازبینی انسانی علامت‌گذاری نشده است.")
            return
        note = ""
        if status == "rejected":
            note, accepted = QInputDialog.getText(self, "رد آیتم", "دلیل رد (اختیاری):")
            if not accepted:
                return
        try:
            scripts_dir = str(self.root / "scripts")
            if scripts_dir not in sys.path:
                sys.path.insert(0, scripts_dir)
            from build_timeline_project import save_review_decisions, update_review_status
            update_review_status(self.timeline_project, reference[0], reference[1], status, note)
            sidecar = self.timeline_project_path.with_suffix(".reviews.json")
            save_review_decisions(sidecar, self.timeline_project)
            self._refresh_timeline()
            self.timeline_summary.setText(self.timeline_summary.text() + " | تصمیم بازبینی ذخیره شد.")
        except (OSError, UnicodeError, ValueError, ImportError) as exc:
            QMessageBox.warning(self, "ذخیره بازبینی ناموفق بود", str(exc))

    def _tools_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        panel, box = self._panel("مرکز فرمان پروژه", "رابط یکپارچه برای مدیریت موتورهای تحلیل، تدوین، موشن‌گرافیک، نرم‌افزارهای Adobe و پوشه‌های کاری؛ تمام مسیرها از ریشه همین پروژه مدیریت می‌شوند.")
        grid = QGridLayout()
        folders = [
            ("پوشه اصلی پروژه", self.root), ("رفرنس‌ها", self.root / "رفرنس"),
            ("ویدئوهای خام", self.root / "خام"), ("مدل‌های AI", self.root / "models"),
            ("ابزارها و Runtime", self.root / "tools"), ("تحلیل‌ها و خروجی‌ها", self.root / "Out"),
            ("اسکریپت‌ها", self.root / "scripts"), ("پروژه‌های موشن", self.root / "motion"),
        ]
        for i, (label, path) in enumerate(folders):
            button = QPushButton(label)
            button.clicked.connect(lambda checked=False, p=path: self._open_path(p))
            grid.addWidget(button, i // 4, i % 4)
        box.addLayout(grid)
        layout.addWidget(panel)

        engine, engine_box = self._panel("موتورها و ابزارهای داخلی", "وضعیت وابستگی‌ها و اجرای ابزارهای پروژه‌ای از این قسمت کنترل می‌شود.")
        actions = QGridLayout()
        check = QPushButton("بررسی سلامت ابزارها")
        check.clicked.connect(self._check_toolchain)
        remotion = QPushButton("اجرای محیط Remotion")
        remotion.clicked.connect(self._launch_remotion)
        install_node = QPushButton("نصب Node.js داخل پوشه پروژه")
        install_node.clicked.connect(self._install_project_node)
        analysis = QPushButton("گزارش تحلیل رفرنس")
        analysis.clicked.connect(lambda: self._open_path(self.root / "Out" / "Analysis" / "reference_motion"))
        actions.addWidget(check, 0, 0)
        actions.addWidget(remotion, 0, 1)
        actions.addWidget(install_node, 1, 0)
        actions.addWidget(analysis, 1, 1)
        engine_box.addLayout(actions)
        self.tool_status = QTextEdit()
        self.tool_status.setReadOnly(True)
        self.tool_status.setMaximumHeight(145)
        engine_box.addWidget(self.tool_status)
        self.tool_progress = QProgressBar()
        self.tool_progress.setRange(0, 100)
        self.tool_progress.setValue(0)
        engine_box.addWidget(self.tool_progress)
        layout.addWidget(engine)

        apps, apps_box = self._panel("نرم‌افزارهای بیرونی", "مسیر برنامه‌ها در config محلی ذخیره می‌شود و برای هر سیستم جداگانه است.")
        app_grid = QGridLayout()
        for i, (key, label) in enumerate([
            ("premiere", "Adobe Premiere Pro"),
            ("after_effects", "Adobe After Effects"),
            ("photoshop", "Adobe Photoshop"),
        ]):
            choose = QPushButton("انتخاب مسیر " + label)
            choose.clicked.connect(lambda checked=False, k=key, n=label: self._choose_external_app(k, n))
            launch = QPushButton("اجرای " + label)
            launch.clicked.connect(lambda checked=False, k=key, n=label: self._launch_external_app(k, n))
            app_grid.addWidget(choose, i, 0)
            app_grid.addWidget(launch, i, 1)
        apps_box.addLayout(app_grid)
        ae_subtitles = QPushButton("ساخت پروژه زیرنویس لایه‌باز در After Effects")
        ae_subtitles.clicked.connect(self._run_after_effects_subtitles)
        premiere_delivery = QPushButton("باز کردن خروجی‌های قابل ویرایش Premiere")
        premiere_delivery.clicked.connect(lambda: self._open_path(self.root / "Out" / "Analysis" / "edit_plan"))
        apps_box.addWidget(ae_subtitles)
        apps_box.addWidget(premiere_delivery)
        layout.addWidget(apps)
        layout.addStretch()
        self._check_toolchain()
        return page

    def _check_toolchain(self) -> None:
        python = self.root / "tools" / "python310" / "python.exe"
        ffmpeg = self.root / "tools" / "ffmpeg" / "bin" / "ffmpeg.exe"
        node_home = self.root / "tools" / "node" / "22.24.0"
        checks = [
            ("Python پروژه", python.is_file(), str(python)),
            ("FFmpeg پروژه", ffmpeg.is_file(), str(ffmpeg)),
            ("Node.js پروژه", (node_home / "node.exe").is_file(), str(node_home / "node.exe")),
            ("npm پروژه", (node_home / "node_modules" / "npm" / "bin" / "npm-cli.js").is_file(), "tools/node/22.24.0/node_modules/npm/bin/npm-cli.js"),
            ("Whisper small", (self.root / "models" / "whisper" / "small.pt").is_file(), "models/whisper/small.pt"),
            ("RealESRGAN", (self.root / "models" / "image" / "RealESRGAN_x4plus.pth").is_file(), "models/image/RealESRGAN_x4plus.pth"),
            ("Remotion dependencies", (self.root / "motion" / "remotion" / "node_modules").is_dir(), "motion/remotion/node_modules"),
            ("Pipeline", (self.root / "scripts" / "run_pipeline.py").is_file(), "scripts/run_pipeline.py"),
            ("After Effects subtitle generator", (self.root / "scripts" / "build_after_effects_subtitles.py").is_file(), "scripts/build_after_effects_subtitles.py"),
        ]
        self.tool_status.setPlainText("\n".join(
            ("آماده" if ok else "نیازمند بررسی") + " | " + name + " | " + detail
            for name, ok, detail in checks
        ))

    def _install_project_node(self) -> None:
        if self.tool_process and self.tool_process.state() != QProcess.NotRunning:
            QMessageBox.information(self, "ابزار فعال", "یک ابزار دیگر در حال اجراست.")
            return
        python = self.root / "tools" / "python310" / "python.exe"
        if not python.is_file():
            python = Path(sys.executable)
        installer = self.root / "scripts" / "install_project_node.py"
        self.tool_process = QProcess(self)
        self.tool_action_after_finish = "refresh_tools"
        self.tool_progress.setRange(0, 100)
        self.tool_progress.setValue(0)
        self.tool_process.setWorkingDirectory(str(self.root))
        self.tool_process.setProgram(str(python))
        self.tool_process.setArguments([str(installer), "--workspace", str(self.root)])
        self.tool_process.setProcessChannelMode(QProcess.MergedChannels)
        self.tool_process.readyReadStandardOutput.connect(self._read_tool_output)
        self.tool_process.finished.connect(self._tool_process_finished)
        self.tool_process.errorOccurred.connect(self._tool_process_error)
        self.tool_process.start()
        self._log("نصب Runtime محلی Node.js شروع شد.")

    def _start_project_npm(self, arguments: list[str], *, after_finish: str | None = None) -> None:
        if self.tool_process and self.tool_process.state() != QProcess.NotRunning:
            QMessageBox.information(self, "ابزار فعال", "یک ابزار دیگر در حال اجراست.")
            return
        node_home = self.root / "tools" / "node" / "22.24.0"
        node = node_home / "node.exe"
        npm_cli = node_home / "node_modules" / "npm" / "bin" / "npm-cli.js"
        if not node.is_file() or not npm_cli.is_file():
            QMessageBox.warning(self, "Node.js موجود نیست", "ابتدا Node.js پروژه‌ای را از همین مرکز ابزارها نصب کنید.")
            return
        self.tool_process = QProcess(self)
        self.tool_action_after_finish = after_finish
        if arguments and arguments[0] == "install":
            self.tool_progress.setRange(0, 0)
        else:
            self.tool_progress.setRange(0, 100)
            self.tool_progress.setValue(0)
        self.tool_process.setWorkingDirectory(str(self.root / "motion" / "remotion"))
        environment = QProcessEnvironment.systemEnvironment()
        environment.insert("PATH", str(node_home) + os.pathsep + os.environ.get("PATH", ""))
        environment.insert("npm_config_cache", str(self.root / "tools" / "node" / "npm-cache"))
        environment.insert("npm_config_audit", "false")
        environment.insert("npm_config_fund", "false")
        self.tool_process.setProcessEnvironment(environment)
        self.tool_process.setProgram(str(node))
        self.tool_process.setArguments([str(npm_cli), *arguments])
        self.tool_process.setProcessChannelMode(QProcess.MergedChannels)
        self.tool_process.readyReadStandardOutput.connect(self._read_tool_output)
        self.tool_process.finished.connect(self._tool_process_finished)
        self.tool_process.errorOccurred.connect(self._tool_process_error)
        self.tool_process.start()

    def _launch_remotion(self) -> None:
        package_dir = self.root / "motion" / "remotion"
        if not package_dir.is_dir():
            QMessageBox.warning(self, "Remotion موجود نیست", "پروژه Remotion در motion/remotion پیدا نشد.")
            return
        node = self.root / "tools" / "node" / "22.24.0" / "node.exe"
        if not node.is_file():
            QMessageBox.information(self, "Node.js نصب نشده", "ابتدا دکمه نصب Node.js داخل پوشه پروژه را بزنید.")
            return
        if not (package_dir / "node_modules").is_dir():
            self._log("نصب وابستگی‌های Remotion در پوشه پروژه آغاز شد.")
            self._start_project_npm(
                ["install", "--package-lock=false", "--no-audit", "--no-fund"],
                after_finish="launch_remotion",
            )
            return
        self._start_project_npm(["run", "dev"])

    def _tool_process_error(self, error: QProcess.ProcessError) -> None:
        self.tool_action_after_finish = None
        self.tool_progress.setRange(0, 100)
        self.tool_progress.setValue(0)
        self._log(f"خطای اجرای ابزار داخلی: {error}")
        self._check_toolchain()

    def _tool_process_finished(self, exit_code: int, exit_status: QProcess.ExitStatus) -> None:
        action = self.tool_action_after_finish
        self.tool_action_after_finish = None
        success = exit_code == 0 and exit_status == QProcess.NormalExit
        self.tool_progress.setRange(0, 100)
        self.tool_progress.setValue(100 if success else 0)
        self._log(f"پایان ابزار داخلی؛ exit_code={exit_code}; success={success}")
        self._check_toolchain()
        if success and action == "launch_remotion":
            self._launch_remotion()
        elif success and action == "timeline_review_export":
            output = getattr(self, "review_export_output", None)
            if output and output.is_file():
                QMessageBox.information(
                    self, "خروجی Premiere آماده شد",
                    f"فایل‌های JSON و TSV نشانگرهای بازبینی ساخته شدند:\n{output}\n\nوضعیت تأیید/رد منتقل شده؛ هیچ برشی اعمال نشده است."
                )
                self._open_path(output.parent)
        elif success and action == "timeline_premiere_export":
            output = getattr(self, "timeline_premiere_output", None)
            if output and output.is_file():
                QMessageBox.information(
                    self, "پروژه Premiere آماده شد",
                    f"توالی قابل ویرایش از ترتیب فعلی تایم‌لاین ساخته شد:\\n{output}\\n\\nتصویر و صدای اصلی در لایه‌های جداگانه قرار دارند."
                )
                self._open_path(output.parent)
        elif not success and action in {"timeline_review_export", "timeline_premiere_export"}:
            QMessageBox.warning(self, "ساخت خروجی Premiere ناموفق بود",
                                "گزارش خطا را در بخش گزارش‌ها و سوابق بررسی کنید.")

    def _read_tool_output(self) -> None:
        if self.tool_process:
            data = bytes(self.tool_process.readAllStandardOutput()).decode("utf-8", errors="replace")
            for line in data.splitlines():
                if line.startswith("DOWNLOAD_PROGRESS:"):
                    try:
                        self.tool_progress.setRange(0, 100)
                        self.tool_progress.setValue(max(0, min(100, int(line.split(":", 1)[1]))))
                    except ValueError:
                        pass
                self._log("[Tool] " + line)

    def _choose_external_app(self, key: str, label: str) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "انتخاب فایل اجرایی " + label, "", "Applications (*.exe)")
        if path:
            self.external_apps[key] = path
            self._save_external_apps()
            self._log("مسیر " + label + " در تنظیمات محلی ثبت شد.")

    def _launch_external_app(self, key: str, label: str) -> None:
        path = Path(self.external_apps.get(key, ""))
        if not path.is_file():
            QMessageBox.information(self, "مسیر ثبت نشده", "ابتدا مسیر فایل اجرایی " + label + " را انتخاب کنید.")
            return
        QProcess.startDetached(str(path), [], str(self.root))
        self._log(label + " از مرکز فرمان اجرا شد.")

    def _run_after_effects_subtitles(self) -> None:
        delivery = self.root / "Out" / "Delivery"
        scripts = list(delivery.glob("*_after_effects_subtitles.jsx"))
        scripts.sort(key=lambda item: item.stat().st_mtime if item.exists() else 0, reverse=True)
        if not scripts:
            QMessageBox.information(
                self, "اسکریپت زیرنویس موجود نیست",
                "ابتدا تحلیل و تولید ویدئو را اجرا کنید تا اسکریپت زیرنویس After Effects ساخته شود."
            )
            return
        app_path = Path(self.external_apps.get("after_effects", ""))
        if not app_path.is_file():
            selected, _ = QFileDialog.getOpenFileName(
                self, "انتخاب فایل اجرایی After Effects", "", "Applications (*.exe)"
            )
            if not selected:
                return
            app_path = Path(selected)
            self.external_apps["after_effects"] = str(app_path)
            self._save_external_apps()
        script = scripts[0]
        try:
            launched = QProcess.startDetached(str(app_path), ["-r", str(script)], str(self.root))
            if isinstance(launched, tuple):
                launched = launched[0]
            if launched:
                self._log("درخواست اجرای اسکریپت ساخت لایه‌های زیرنویس در After Effects ارسال شد.")
                QMessageBox.information(
                    self, "ارسال به After Effects",
                    "اسکریپت به After Effects ارسال شد. پس از تأیید داخل After Effects، پروژه جدید ساخته می‌شود.\n\n"
                    "برای جلوگیری از بسته‌شدن پروژه فعلی، ابتدا آن را ذخیره کنید."
                )
            else:
                raise RuntimeError("After Effects did not accept the script launch request.")
        except Exception as exc:
            QMessageBox.critical(self, "خطای اجرای After Effects", str(exc))
            self._log("اجرای اسکریپت After Effects ناموفق بود: " + str(exc))

    def _reports_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        panel, box = self._panel("گزارش‌ها و بسته تشخیصی", "برای هر عملیات یک پوشه مستقل شامل گزارش JSON، لاگ اجرا، مشخصات ورودی و خروجی‌ها ساخته می‌شود.")
        self.report_text = QTextEdit()
        self.report_text.setReadOnly(True)
        box.addWidget(self.report_text, 1)
        buttons = QHBoxLayout()
        refresh = QPushButton("بازخوانی سوابق")
        refresh.clicked.connect(self._refresh_reports)
        open_folder = QPushButton("باز کردن پوشه گزارش‌ها")
        open_folder.clicked.connect(lambda: self._open_path(self.root / "Out" / "Sessions"))
        export = QPushButton("ساخت بسته تشخیصی")
        export.clicked.connect(self._export_diagnostics)
        upload = QPushButton("ارسال گزارش به GitHub")
        upload.setObjectName("primary")
        upload.clicked.connect(self._upload_diagnostics)
        buttons.addWidget(refresh)
        buttons.addWidget(open_folder)
        buttons.addWidget(export)
        buttons.addWidget(upload)
        box.addLayout(buttons)
        layout.addWidget(panel)
        self._refresh_reports()
        return page

    def _log(self, message: str) -> None:
        stamp = datetime.now().strftime("%H:%M:%S")
        line = f"[{stamp}] {message}"
        self.report_text.append(line)
        if self.session_dir:
            self.session_dir.mkdir(parents=True, exist_ok=True)
            with (self.session_dir / "application.log").open("a", encoding="utf-8") as handle:
                handle.write(line + "\n")

    def _refresh_lists(self) -> None:
        refs = self.root / "رفرنس"
        raws = self.root / "خام"
        refs.mkdir(parents=True, exist_ok=True)
        raws.mkdir(parents=True, exist_ok=True)
        self.reference_list.clear()
        self.raw_list.clear()
        self.reference_choice.clear()
        self.source_choice.clear()
        for path in sorted(refs.iterdir()):
            if path.is_file() and path.suffix.lower() in VIDEO_EXTENSIONS:
                item = QListWidgetItem(self._thumbnail_for(path), path.name)
                item.setData(Qt.UserRole, str(path))
                self.reference_list.addItem(item)
                self.reference_choice.addItem(path.name, str(path))
        for path in sorted(raws.iterdir()):
            if path.is_file() and path.suffix.lower() in VIDEO_EXTENSIONS:
                item = QListWidgetItem(self._thumbnail_for(path), path.name)
                item.setData(Qt.UserRole, str(path))
                self.raw_list.addItem(item)
                self.source_choice.addItem(path.name, str(path))

    def _copy_videos(self, paths: list[str], folder_name: str) -> int:
        destination = self.root / folder_name
        destination.mkdir(parents=True, exist_ok=True)
        copied = 0
        for raw in paths:
            source = Path(raw)
            target = destination / source.name
            if target.exists():
                if source.resolve() == target.resolve():
                    continue
                target = destination / f"{source.stem}_{int(time.time())}{source.suffix}"
            shutil.copy2(source, target)
            copied += 1
        self._refresh_lists()
        return copied

    def _add_references(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(self, "انتخاب ویدئوهای رفرنس", "", "Video files (*.mp4 *.mov *.mkv *.avi *.mxf *.webm)")
        if paths:
            count = self._copy_videos(paths, "رفرنس")
            self._log(f"{count} رفرنس به کتابخانه اضافه شد.")

    def _add_raw(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(self, "انتخاب ویدئوهای خام", "", "Video files (*.mp4 *.mov *.mkv *.avi *.mxf *.webm)")
        if paths:
            count = self._copy_videos(paths, "خام")
            self._log(f"{count} فایل خام اضافه شد.")

    def _new_session(self, mode: str, settings: dict | None = None) -> None:
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        self.session_dir = self.root / "Out" / "Sessions" / f"{stamp}_{mode}"
        self.session_dir.mkdir(parents=True, exist_ok=True)
        manifest = {
            "session_id": self.session_dir.name,
            "mode": mode,
            "started_at_utc": datetime.now(timezone.utc).isoformat(),
            "application_version": "0.2.0",
            "references": [p.name for p in (self.root / "رفرنس").glob("*") if p.is_file() and p.suffix.lower() in VIDEO_EXTENSIONS],
            "sources": [p.name for p in (self.root / "خام").glob("*") if p.is_file() and p.suffix.lower() in VIDEO_EXTENSIONS],
            "settings": settings or {},
            "stages": [],
        }
        (self.session_dir / "session.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        self.started_at = time.time()
        self.current_stage = 0
        self.progress.setValue(0)

    def _start_process(self, mode: str, command: list[str], settings: dict | None = None) -> None:
        if self.process and self.process.state() != QProcess.NotRunning:
            QMessageBox.warning(self, "عملیات فعال", "یک عملیات در حال اجراست.")
            return
        self._new_session(mode, settings)
        self.current_mode = mode
        self.current_stage = 0
        self.progress.setValue(0)
        self.progress_label.setText("آماده‌سازی عملیات")
        for index, (_, stage_name, _) in enumerate(STAGES):
            self.stage_list.item(index).setText("○  " + stage_name)
        self.process = QProcess(self)
        self.process.setWorkingDirectory(str(self.root))
        environment = QProcessEnvironment.systemEnvironment()
        ffmpeg_bin = self.root / "tools" / "ffmpeg" / "bin"
        if ffmpeg_bin.is_dir():
            environment.insert("PATH", str(ffmpeg_bin) + os.pathsep + os.environ.get("PATH", ""))
        environment.insert("PYTHONUTF8", "1")
        environment.insert("PYTHONIOENCODING", "utf-8")
        self.process.setProcessEnvironment(environment)
        self.process.setProgram(command[0])
        self.process.setArguments(command[1:])
        self.process.setProcessChannelMode(QProcess.MergedChannels)
        self.process.readyReadStandardOutput.connect(self._read_output)
        self.process.finished.connect(self._process_finished)
        self.process.errorOccurred.connect(lambda error: self._log(f"خطای اجرای فرایند: {error}"))
        self.start_button.setEnabled(False)
        self.stop_button.setEnabled(True)
        self.status.setText("در حال اجرا")
        self._log(f"شروع عملیات: {mode}")
        self.process.start()

    def _read_output(self) -> None:
        if not self.process:
            return
        data = bytes(self.process.readAllStandardOutput()).decode("utf-8", errors="replace")
        for line in data.splitlines():
            self._log(line)
            if line.startswith("KAVEH_PROGRESS:"):
                try:
                    event = json.loads(line.split(":", 1)[1])
                    event_type = event.get("event")
                    if event_type == "reference_progress" and self.current_mode == "reference_analysis":
                        completed = max(0, int(event.get("completed", 0)))
                        total = max(1, int(event.get("total", 1)))
                        self.progress.setValue(round(completed * 100 / total))
                        self.progress_label.setText(f"تحلیل رفرنس {completed} از {total}: {event.get('file', '')}")
                    elif event_type in {"stage_start", "stage_complete", "stage_failed"} and self.current_mode != "reference_analysis":
                        stage = max(0, min(len(STAGES) - 1, int(event.get("stage", 0))))
                        label = str(event.get("label", STAGES[stage][1]))
                        if event_type == "stage_start":
                            self._set_stage(stage)
                            self.stage_list.item(stage).setText("●  " + STAGES[stage][1])
                            self.progress_label.setText(f"در حال اجرا: {label}")
                        elif event_type == "stage_complete":
                            self._set_stage(stage)
                            self.stage_list.item(stage).setText("✓  " + STAGES[stage][1])
                            completed = sum(weight for _, _, weight in STAGES[:stage + 1])
                            self.progress.setValue(max(self.progress.value(), completed))
                            self.progress_label.setText(f"تکمیل شد: {label}")
                        else:
                            self.stage_list.item(stage).setText("✕  " + STAGES[stage][1])
                            self.progress_label.setText(f"خطا در مرحله: {label}")
                    elif event_type == "render_progress":
                        percent = max(0, min(100, int(event.get("percent", 0))))
                        self._set_stage(8)
                        overall = 89 + round(11 * percent / 100)
                        self.progress.setValue(overall)
                        self.progress_label.setText(f"رندر واقعی FFmpeg: {percent}%")
                except (ValueError, TypeError, json.JSONDecodeError):
                    pass
                continue
            lowered = line.lower()
            if "media inventory" in lowered:
                self._set_stage(0)
            elif "scene boundary" in lowered:
                self._set_stage(1)
            elif "keyframe" in lowered or "contact sheet" in lowered:
                self._set_stage(2)
            elif "visual" in lowered or "reference" in lowered:
                self._set_stage(3)
            elif "audio" in lowered or "transcrib" in lowered or "whisper" in lowered:
                self._set_stage(4)
            elif "subtitle" in lowered or "transcript" in lowered or "persian" in lowered:
                self._set_stage(5)
            elif "edit plan" in lowered or "decision packet" in lowered:
                self._set_stage(6)
            elif "graphics" in lowered or "motion" in lowered:
                self._set_stage(7)
            elif "render" in lowered or "draft" in lowered:
                self._set_stage(8)

    def _set_stage(self, index: int) -> None:
        index = max(0, min(index, len(STAGES) - 1))
        if index < self.current_stage:
            return
        self.current_stage = index
        self.stage_list.setCurrentRow(index)
        total = sum(weight for _, _, weight in STAGES[:index])
        self.progress.setValue(total)
        self.progress_label.setText(f"مرحله {index + 1} از {len(STAGES)}: {STAGES[index][1]}")

    def _analyze_references(self) -> None:
        refs = self.root / "رفرنس"
        refs.mkdir(parents=True, exist_ok=True)
        reference_files = sorted(
            p for p in refs.iterdir()
            if p.is_file() and p.suffix.lower() in VIDEO_EXTENSIONS
        )
        if not reference_files:
            QMessageBox.information(self, "رفرنس موجود نیست", "ابتدا ویدئوهای رفرنس را اضافه کنید.")
            return
        python = self.root / "tools" / "python310" / "python.exe"
        if not python.is_file():
            python = Path(sys.executable)
        script = self.root / "scripts" / "analyze_reference_motion.py"
        if not script.is_file():
            QMessageBox.warning(self, "ابزار تحلیل موجود نیست", f"فایل تحلیل پیدا نشد:\n{script}")
            return
        self._start_process(
            "reference_analysis",
            [str(python), str(script), "--folder", str(refs)],
            {"reference_count": len(reference_files)}
        )

    def _choose_music(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "انتخاب موسیقی پس‌زمینه", str(self.root),
            "Audio files (*.wav *.mp3 *.m4a *.aac *.flac *.ogg *.opus);;All files (*.*)",
        )
        if not path:
            return
        self.music_path = Path(path).resolve()
        self.music_label.setText(self.music_path.name)
        self.music_clear_button.setEnabled(True)

    def _clear_music(self) -> None:
        self.music_path = None
        self.music_label.setText("موسیقی انتخاب نشده؛ صدای اصلی حفظ می‌شود.")
        self.music_clear_button.setEnabled(False)

    def _start_production(self) -> None:
        source_value = self.source_choice.currentData()
        if not source_value:
            QMessageBox.information(self, "ویدئوی خام موجود نیست", "ابتدا ویدئوی خام را اضافه و انتخاب کنید.")
            return
        python = self.root / "tools" / "python310" / "python.exe"
        if not python.is_file():
            python = Path(sys.executable)
        command = [str(python), str(self.root / "scripts" / "run_pipeline.py"), "--input", str(source_value)]
        if self.reference_choice.currentData():
            command.extend(["--reference", self.reference_choice.currentData()])
        profile = {0: "industrial_documentary", 1: "clinic", 2: "advertising", 3: "industrial_documentary"}[self.profile_choice.currentIndex()]
        command.extend(["--profile", profile])
        if self.profile_choice.currentIndex() == 3:
            command.append("--skip-render")
        dimensions = self.aspect_choice.currentData().split("x")
        command.extend(["--width", dimensions[0], "--height", dimensions[1]])
        fit_mode = self.fit_choice.currentData()
        command.extend(["--fit-mode", fit_mode])
        if self.music_path is not None:
            if not self.music_path.is_file():
                QMessageBox.warning(self, "موسیقی در دسترس نیست", "فایل موسیقی انتخاب‌شده پیدا نشد.")
                return
            command.extend(["--music", str(self.music_path), "--music-gain", "0.12"])
        motion = {0: "documentary", 1: "subtle", 2: "dynamic"}[self.motion_choice.currentIndex()]
        command.extend(["--camera-motion", motion])
        settings = {
            "source": Path(source_value).name,
            "reference": Path(self.reference_choice.currentData()).name if self.reference_choice.currentData() else None,
            "profile": profile,
            "width": int(dimensions[0]),
            "height": int(dimensions[1]),
            "camera_motion": motion,
            "fit_mode": fit_mode,
            "music": self.music_path.name if self.music_path else None,
            "music_gain": 0.12 if self.music_path else 0.0,
            "render_enabled": self.profile_choice.currentIndex() != 3,
        }
        self._start_process("video_production", command, settings)

    def _process_finished(self, exit_code: int, exit_status: QProcess.ExitStatus) -> None:
        success = exit_code == 0 and exit_status == QProcess.NormalExit
        self.start_button.setEnabled(True)
        self.stop_button.setEnabled(False)
        self.status.setText("پایان موفق" if success else "پایان با خطا")
        if self.current_mode == "reference_analysis":
            summary_path = self.root / "Out" / "Analysis" / "reference_motion" / "references_summary.json"
            try:
                summary = json.loads(summary_path.read_text(encoding="utf-8"))
                results = summary.get("results", [])
                completed = sum(1 for item in results if item.get("status") == "completed")
                failed = [item for item in results if item.get("status") != "completed"]
                total = len(results)
                self.progress.setValue(round((completed + len(failed)) * 100 / max(1, total)))
                if success and not failed:
                    self.progress_label.setText(f"تحلیل همه رفرنس‌ها کامل شد: {completed} از {total}")
                else:
                    self.progress_label.setText(
                        f"تحلیل تمام شد: {completed} موفق، {len(failed)} ناموفق از {total}؛ جزئیات در گزارش‌ها ثبت شد."
                    )
                    for item in failed:
                        self._log(f"رفرنس ناموفق: {item.get('file', 'نامشخص')} | {item.get('error', 'خطای نامشخص')}")
            except (OSError, UnicodeError, json.JSONDecodeError, TypeError):
                self.progress_label.setText(
                    "تحلیل رفرنس‌ها با موفقیت پایان یافت" if success
                    else f"تحلیل رفرنس‌ها متوقف شد یا خطا داشت (کد خروج: {exit_code})"
                )
        elif success:
            self.progress.setValue(100)
            self.progress_label.setText("عملیات با موفقیت پایان یافت")
        else:
            self.progress_label.setText(f"عملیات متوقف شد یا خطا داشت (کد خروج: {exit_code})")
        self._log(f"پایان عملیات؛ exit_code={exit_code}; success={success}")
        if self.session_dir:
            manifest_path = self.session_dir / "session.json"
            try:
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                manifest["finished_at_utc"] = datetime.now(timezone.utc).isoformat()
                manifest["duration_seconds"] = round(time.time() - self.started_at, 2)
                manifest["exit_code"] = exit_code
                manifest["success"] = success
                manifest["progress_percent"] = self.progress.value()
                manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
            except (OSError, json.JSONDecodeError):
                pass
        self._refresh_reports()
        self._refresh_timeline()

    def _stop_process(self) -> None:
        if self.process and self.process.state() != QProcess.NotRunning:
            self.process.terminate()
            QTimer.singleShot(4000, lambda: self.process.kill() if self.process and self.process.state() != QProcess.NotRunning else None)
            self._log("درخواست توقف عملیات ثبت شد.")

    def _refresh_reports(self) -> None:
        folder = self.root / "Out" / "Sessions"
        folder.mkdir(parents=True, exist_ok=True)
        rows = []
        for session in sorted(folder.iterdir(), reverse=True):
            manifest = session / "session.json"
            if manifest.is_file():
                try:
                    data = json.loads(manifest.read_text(encoding="utf-8"))
                    settings = data.get("settings", {})
                    output = ""
                    if isinstance(settings, dict) and settings.get("width") and settings.get("height"):
                        output = f"\n  خروجی: {settings.get('profile', '—')} | {settings['width']}×{settings['height']}"
                    rows.append(f"{session.name}\n  وضعیت: {'موفق' if data.get('success') else 'در حال اجرا/ناموفق'} | مدت: {data.get('duration_seconds', '—')} ثانیه\n  منابع: {len(data.get('sources', []))} خام | رفرنس: {len(data.get('references', []))}" + output + "\n")
                except (OSError, json.JSONDecodeError):
                    rows.append(session.name)
        self.report_text.setPlainText("\n".join(rows) if rows else "هنوز گزارشی ثبت نشده است.")

    def _export_diagnostics(self) -> None:
        sessions = self.root / "Out" / "Sessions"
        if not sessions.exists():
            QMessageBox.information(self, "گزارشی نیست", "هنوز گزارشی برای بسته‌بندی وجود ندارد.")
            return
        target, _ = QFileDialog.getSaveFileName(self, "ذخیره بسته تشخیصی", str(self.root / "Out" / "diagnostics_bundle.zip"), "ZIP (*.zip)")
        if not target:
            return
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
            for path in sessions.rglob("*"):
                if path.is_file():
                    archive.write(path, path.relative_to(self.root))
            analysis = self.root / "Out" / "Analysis"
            if analysis.exists():
                for path in analysis.rglob("*"):
                    if path.is_file() and path.suffix.lower() in {".json", ".txt", ".html", ".csv"}:
                        archive.write(path, path.relative_to(self.root))
        self._log(f"بسته تشخیصی ساخته شد: {target}")
        QMessageBox.information(self, "آماده شد", "بسته تشخیصی با موفقیت ساخته شد.")

    def _sanitize_diagnostic_data(self, value):
        if isinstance(value, dict):
            return {key: self._sanitize_diagnostic_data(item) for key, item in value.items()}
        if isinstance(value, list):
            return [self._sanitize_diagnostic_data(item) for item in value]
        if isinstance(value, str):
            return value.replace(str(self.root), "<PROJECT_ROOT>")
        return value

    def _upload_diagnostics(self) -> None:
        sessions = self.root / "Out" / "Sessions"
        if not sessions.exists():
            QMessageBox.information(self, "گزارشی نیست", "ابتدا یک عملیات اجرا کنید تا گزارش ساخته شود.")
            return
        candidates = sorted((p for p in sessions.iterdir() if p.is_dir()), reverse=True)
        if not candidates:
            QMessageBox.information(self, "گزارشی نیست", "گزارش جلسه‌ای برای ارسال وجود ندارد.")
            return
        session = candidates[0]
        token, accepted = QInputDialog.getText(
            self, "اتصال امن به GitHub",
            "توکن Fine-grained با دسترسی Contents: Read and write برای مخزن خصوصی lexounwp-eng/video را وارد کنید.\nتوکن فقط در حافظه همین اجرا استفاده می‌شود و ذخیره نخواهد شد:",
            QLineEdit.Password,
        )
        if not accepted or not token.strip():
            return
        archive_path = self.root / "Out" / f"{session.name}_diagnostics.zip"
        try:
            with zipfile.ZipFile(archive_path, "w", zipfile.ZIP_DEFLATED) as archive:
                for path in session.rglob("*"):
                    if path.is_file():
                        relative = path.relative_to(self.root)
                        if path.suffix.lower() == ".json":
                            try:
                                data = json.loads(path.read_text(encoding="utf-8"))
                                data = self._sanitize_diagnostic_data(data)
                                archive.writestr(str(relative), json.dumps(data, ensure_ascii=False, indent=2))
                                continue
                            except (OSError, UnicodeError, json.JSONDecodeError):
                                pass
                        content = path.read_bytes()
                        if path.suffix.lower() in {".txt", ".log", ".html", ".csv"}:
                            content = content.decode("utf-8", errors="replace").replace(str(self.root), "<PROJECT_ROOT>").encode("utf-8")
                        archive.writestr(str(relative), content)
                analysis = self.root / "Out" / "Analysis"
                if analysis.exists():
                    for path in analysis.rglob("*"):
                        if path.is_file() and path.suffix.lower() in {".json", ".txt", ".html", ".csv"}:
                            relative = path.relative_to(self.root)
                            if path.suffix.lower() == ".json":
                                try:
                                    data = self._sanitize_diagnostic_data(json.loads(path.read_text(encoding="utf-8")))
                                    archive.writestr(str(relative), json.dumps(data, ensure_ascii=False, indent=2))
                                    continue
                                except (OSError, UnicodeError, json.JSONDecodeError):
                                    pass
                            content = path.read_bytes()
                            if path.suffix.lower() in {".txt", ".html", ".csv"}:
                                content = content.decode("utf-8", errors="replace").replace(str(self.root), "<PROJECT_ROOT>").encode("utf-8")
                            archive.writestr(str(relative), content)
            payload = archive_path.read_bytes()
            if len(payload) > 25 * 1024 * 1024:
                raise ValueError("بسته گزارش بزرگ‌تر از 25 مگابایت است؛ ابتدا گزارش‌های قدیمی را آرشیو کنید.")
            remote_path = f"diagnostics/desktop/{session.name}.zip"
            api_url = f"https://api.github.com/repos/lexounwp-eng/video/contents/{remote_path}"
            request = urllib.request.Request(
                api_url,
                data=json.dumps({
                    "message": f"Upload desktop diagnostics {session.name}",
                    "content": base64.b64encode(payload).decode("ascii"),
                }).encode("utf-8"),
                headers={
                    "Authorization": f"Bearer {token.strip()}",
                    "Accept": "application/vnd.github+json",
                    "X-GitHub-Api-Version": "2022-11-28",
                    "Content-Type": "application/json",
                    "User-Agent": "Kaveh-Video-Studio",
                },
                method="PUT",
            )
            with urllib.request.urlopen(request, timeout=60) as response:
                result = json.loads(response.read().decode("utf-8"))
            self._log(f"بسته تشخیصی در GitHub ثبت شد: {remote_path}")
            QMessageBox.information(self, "ارسال موفق", f"گزارش در مخزن ثبت شد.\n{result.get('content', {}).get('html_url', remote_path)}")
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:1200]
            QMessageBox.critical(self, "خطای GitHub", f"HTTP {exc.code}\n{detail}")
            self._log(f"ارسال به GitHub ناموفق بود: HTTP {exc.code}")
        except Exception as exc:
            QMessageBox.critical(self, "خطا", str(exc))
            self._log(f"ارسال گزارش ناموفق بود: {exc}")
        finally:
            token = ""

    def _open_path(self, path: Path) -> None:
        path.mkdir(parents=True, exist_ok=True)
        if sys.platform == "win32":
            os.startfile(str(path))
        else:
            QMessageBox.information(self, "مسیر", str(path))


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("Kaveh Video Studio")
    app.setFont(QFont("Segoe UI", 10))
    window = StudioWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
