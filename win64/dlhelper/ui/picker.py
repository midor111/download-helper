from __future__ import annotations
from pathlib import Path
from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QDialog, QFrame, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QPushButton, QVBoxLayout, QWidget,
)
from dlhelper.infra.config import config_dir, load_last_folder, save_last_folder  # noqa: F401
from dlhelper.models import FileTree, RemoteFile, human_size
from dlhelper.ui.file_row import FileRow
from dlhelper.ui.theme import build_stylesheet, get_palette
def _ext_of(name: str) -> str:
    return name.rsplit(".", 1)[-1].lower() if "." in name else "?"
class FilePickerDialog(QDialog):
    def __init__(
        self,
        tree: FileTree,
        *,
        default_folder: str = "",
        parent: QWidget | None = None,
        dark: bool | None = None,
    ) -> None:
        super().__init__(parent)
        self.tree = tree
        self.selected: list[RemoteFile] = []
        self.output_folder = default_folder
        self.palette_ = get_palette(dark)
        self.rows: list[FileRow] = []
        self.setWindowTitle("选择要下载的文件")
        self.resize(1140, 740)
        self.setStyleSheet(build_stylesheet(self.palette_))
        self._build_ui()
        self._populate()
        self._update_summary()
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 18, 22, 16)
        root.setSpacing(14)
        title = QLabel(self.tree.info.title or "(无标题)")
        title.setObjectName("TitleLabel")
        root.addWidget(title)
        self.summary = QLabel()
        self.summary.setObjectName("HintLabel")
        root.addWidget(self.summary)
        toolbar = QHBoxLayout()
        toolbar.setSpacing(10)
        self.search = QLineEdit()
        self.search.setPlaceholderText("搜索文件名或所在文件夹…")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._apply_filter)
        toolbar.addWidget(self.search, 1)
        self.ext_box = QComboBox()
        self.ext_box.addItem("全部类型", "")
        for ext, _count in self._ext_stats():
            self.ext_box.addItem(f".{ext}", ext)
        self.ext_box.currentIndexChanged.connect(self._apply_filter)
        toolbar.addWidget(self.ext_box)
        root.addLayout(toolbar)
        body = QHBoxLayout()
        body.setSpacing(16)
        side = QVBoxLayout()
        side.setSpacing(2)
        side.setContentsMargins(0, 0, 0, 0)
        self.side_buttons = []
        for text, tip, slot in (
            ("全选", "勾选所有文件", lambda: self._set_all(True)),
            ("全不选", "取消所有勾选", lambda: self._set_all(False)),
            ("反选", "已勾选的取消，未勾选的勾上", self._invert),
            ("只选筛选结果", "只保留当前筛选出来的文件", lambda: self._set_all(True, filtered_only=True)),
        ):
            btn = QPushButton(text)
            btn.setObjectName("SideButton")
            btn.setToolTip(tip)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(slot)
            side.addWidget(btn)
            self.side_buttons.append(btn)
        side.addStretch(1)
        body.addLayout(side)
        self.list = QListWidget(self)
        self.list.setObjectName("FileList")
        self.list.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.list.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.list.setSpacing(3)
        self.list.setFrameShape(QFrame.Shape.NoFrame)
        self.list.setStyleSheet(
            f"QListWidget {{ background: {self.palette_.window_bg}; border: none; outline: none; }}"
        )
        body.addWidget(self.list, 1)
        root.addLayout(body, 1)
        line = QFrame()
        line.setObjectName("Separator")
        line.setFixedHeight(1)
        root.addWidget(line)
        footer = QHBoxLayout()
        footer.setSpacing(10)
        folder_box = QVBoxLayout()
        folder_box.setSpacing(1)
        caption = QLabel("输出目录")
        caption.setObjectName("CaptionLabel")
        folder_box.addWidget(caption)
        self.folder_label = QLabel(self.output_folder or "使用下载器默认目录")
        self.folder_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        folder_box.addWidget(self.folder_label)
        footer.addLayout(folder_box, 1)
        browse = QPushButton("更改…")
        browse.clicked.connect(self._choose_folder)
        footer.addWidget(browse)
        root.addLayout(footer)
        actions = QHBoxLayout()
        actions.setSpacing(10)
        self.picked = QLabel()
        self.picked.setObjectName("StatLabel")
        actions.addWidget(self.picked, 1)
        cancel = QPushButton("取消")
        cancel.clicked.connect(self.reject)
        actions.addWidget(cancel)
        self.start_button = QPushButton("开始下载")
        self.start_button.setObjectName("AccentButton")
        self.start_button.setDefault(True)
        self.start_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.start_button.clicked.connect(self._accept)
        actions.addWidget(self.start_button)
        root.addLayout(actions)
    def _ext_stats(self) -> list[tuple[str, int]]:
        counts: dict[str, int] = {}
        for item in self.tree.files:
            ext = _ext_of(item.name)
            counts[ext] = counts.get(ext, 0) + 1
        return sorted(counts.items(), key=lambda pair: -pair[1])[:14]
    def _populate(self) -> None:
        for index, item in enumerate(self.tree.files):
            list_item = QListWidgetItem(self.list)
            list_item.setSizeHint(QSize(0, 56))
            row = FileRow(index, item, self.palette_)
            row.check_changed.connect(self._update_summary)
            self.list.addItem(list_item)
            self.list.setItemWidget(list_item, row)
            self.rows.append(row)
    def _visible_rows(self) -> list[int]:
        if self.list.count() == 0:
            return list(range(len(self.tree.files)))
        return [i for i in range(self.list.count()) if not self.list.item(i).isHidden()]
    def _set_all(self, checked: bool, *, filtered_only: bool = False) -> None:
        visible = set(self._visible_rows())
        for i, row in enumerate(self.rows):
            if filtered_only and i not in visible:
                row.set_checked(False)
                continue
            row.set_checked(checked)
        self._update_summary()
    def _invert(self) -> None:
        for row in self.rows:
            row.set_checked(not row.checked)
        self._update_summary()
    def _apply_filter(self) -> None:
        keyword = self.search.text().strip().lower()
        ext = self.ext_box.currentData() or ""
        for i, item in enumerate(self.tree.files):
            match_text = (
                not keyword
                or keyword in item.name.lower()
                or keyword in item.parent_path.lower()
            )
            match_ext = not ext or _ext_of(item.name) == ext
            self.list.item(i).setHidden(not (match_text and match_ext))
        self._update_summary()
    def _choose_folder(self) -> None:
        picker = getattr(self, "_folder_picker", None)
        if picker is None:
            picker = DirectoryPicker(self)
            self._folder_picker = picker
        start = self.output_folder or str(Path.home() / "Downloads")
        picker.pick(start, self._folder_picked)
    def _folder_picked(self, chosen: str) -> None:
        if not chosen:
            return
        self.output_folder = chosen
        self.folder_label.setText(chosen)
        save_last_folder(chosen)
        self._update_summary()
    def _update_summary(self) -> None:
        total_files = len(self.tree.files)
        visible = len(self._visible_rows())
        chosen = [row.item for row in self.rows if row.checked]
        base = f"共 {total_files} 个文件　·　合计 {human_size(self.tree.total_size)}"
        if visible != total_files:
            base += f"　·　当前显示 {visible} 个"
        self.summary.setText(base)
        picked_size = sum(f.size for f in chosen)
        self.picked.setText(f"已选 {len(chosen)} 项　·　{human_size(picked_size)}")
        self.start_button.setEnabled(bool(chosen))
    def _accept(self) -> None:
        self.selected = [row.item for row in self.rows if row.checked]
        if not self.selected:
            self._flash("还没有选择任何文件", error=True)
            return
        self.accept()
    def _flash(self, message: str, *, error: bool = False) -> None:
        color = self.palette_.danger if error else self.palette_.success
        self.picked.setText(f'<span style="color:{color}">{message}</span>')
        self.picked.setTextFormat(Qt.TextFormat.RichText)
        QTimer.singleShot(2200, self._update_summary)
class ImagePicker:
    FILTER = "图片 (*.png *.jpg *.jpeg *.webp *.bmp)"
    def __init__(self, parent: QWidget | None = None) -> None:
        self.parent = parent
        self._dialog = None
    def pick(self, on_done) -> None:
        from PySide6.QtWidgets import QFileDialog
        dialog = QFileDialog(self.parent)
        dialog.setWindowTitle("选择含分享链接的图片")
        dialog.setNameFilter(self.FILTER)
        dialog.setFileMode(QFileDialog.FileMode.ExistingFile)
        dialog.setAcceptMode(QFileDialog.AcceptMode.AcceptOpen)
        dialog.setOption(QFileDialog.Option.DontUseNativeDialog, True)
        dialog.finished.connect(lambda code: self._on_finished(code, on_done))
        self._dialog = dialog
        dialog.show()
    def _on_finished(self, code: int, on_done) -> None:
        dialog = self._dialog
        self._dialog = None
        paths: list[str] = []
        try:
            if code:
                paths = [p for p in dialog.selectedFiles() if p]
        except (RuntimeError, AttributeError):
            paths = []
        on_done(paths[0] if paths else "")
class DirectoryPicker:
    def __init__(self, parent: QWidget | None = None) -> None:
        self.parent = parent
        self._dialog = None
        self._on_done = None
    def pick(self, start: str, on_done) -> None:
        from PySide6.QtWidgets import QFileDialog
        if self._dialog is not None:
            self._dialog.reject()
        dialog = QFileDialog(self.parent)
        dialog.setWindowTitle("选择输出目录")
        dialog.setOption(QFileDialog.Option.DontUseNativeDialog, True)
        dialog.setOption(QFileDialog.Option.ShowDirsOnly, True)
        dialog.setFileMode(QFileDialog.FileMode.Directory)
        dialog.setAcceptMode(QFileDialog.AcceptMode.AcceptOpen)
        resolved = self._existing_start(start)
        if resolved:
            dialog.setDirectory(resolved)
        self._dialog = dialog
        self._on_done = on_done
        dialog.finished.connect(self._on_finished)
        dialog.show()
    @staticmethod
    def _existing_start(start: str) -> str:
        candidates = [start] if start else []
        candidates += [str(Path.home() / "Downloads"), str(Path.home())]
        for raw in candidates:
            if not raw:
                continue
            path = Path(raw).expanduser()
            while not path.is_dir() and path.parent != path:
                path = path.parent
            if path.is_dir():
                return str(path)
        return ""
    def _on_finished(self, code: int) -> None:
        dialog = self._dialog
        self._dialog = None
        callback, self._on_done = self._on_done, None
        if dialog is None:
            return
        chosen = ""
        try:
            if code:
                paths = [p for p in dialog.selectedFiles() if p]
                if not paths:
                    paths = [dialog.directory().absolutePath()]
                chosen = paths[0] if paths else ""
        except (RuntimeError, AttributeError):
            chosen = ""
        if chosen and callback is not None:
            callback(chosen)
