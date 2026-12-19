"""文件选择界面：Fluent Design 风格，对齐 Ghost Downloader 的视觉语言。

结构：
    标题 / 副标题
    工具条：搜索框 + 类型下拉
    左侧操作栏（无边框按钮）+ 卡片式文件列表
    底部分隔线 + 输出目录 + 统计 + 操作按钮

关键决策：
- 用 QListWidget + 自绘 FileRow 做「一行一卡片」，而不是 QTableWidget。
  传统表格的行是格子，做不出圆角卡片、行间距与悬浮高亮。
- 完全不使用模态对话框（历史教训：无头环境下会永久阻塞进程）。
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer
from .config import config_dir
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .file_row import FileRow
from .models import FileTree, RemoteFile, human_size
from .theme import build_stylesheet, get_palette


class FilePickerDialog(QDialog):
    """文件勾选窗口。"""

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
        # 构建阶段先不做统计（那时列表还是空的），填充完成后再算
        self._update_summary()

    # ---------- 构建 ----------

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 18, 22, 16)
        root.setSpacing(14)

        # 标题
        title = QLabel(self.tree.info.title or "(无标题)")
        title.setObjectName("TitleLabel")
        root.addWidget(title)

        self.summary = QLabel()
        self.summary.setObjectName("HintLabel")
        root.addWidget(self.summary)

        # 工具条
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

        # 左侧栏 + 列表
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

        # 分隔线
        line = QFrame()
        line.setObjectName("Separator")
        line.setFixedHeight(1)
        root.addWidget(line)

        # 输出目录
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

        # 统计 + 按钮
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

    # ---------- 数据 ----------

    def _ext_stats(self) -> list[tuple[str, int]]:
        counts: dict[str, int] = {}
        for item in self.tree.files:
            ext = item.name.rsplit(".", 1)[-1].lower() if "." in item.name else "?"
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

    # ---------- 交互 ----------

    def _visible_rows(self) -> list[int]:
        """当前未被筛选隐藏的行号。

        以列表控件的隐藏状态为准：_populate 过程中 rows 尚未填完时
        也必须能正确回答「可见多少行」，否则底部统计会显示 0。
        """
        if self.list.count() == 0:
            return list(range(len(self.tree.files)))
        return [i for i in range(self.list.count()) if not self.list.item(i).isHidden()]

    def _set_all(self, checked: bool, *, filtered_only: bool = False) -> None:
        """设置勾选。filtered_only=True 表示「只选当前筛选结果」：
        可见行选中，被过滤掉的一律取消。"""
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
            item_ext = item.name.rsplit(".", 1)[-1].lower() if "." in item.name else "?"
            match_ext = not ext or item_ext == ext
            self.list.item(i).setHidden(not (match_text and match_ext))
        self._update_summary()

    def _choose_folder(self) -> None:
        # 非模态选择：不阻塞本窗口，也不弹系统模态目录框。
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
        # 只有真的在筛选时才提，否则初始状态显示「筛选后 0 个」很怪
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
        """就地提示，绝不弹模态框。"""
        color = self.palette_.danger if error else self.palette_.success
        self.picked.setText(f'<span style="color:{color}">{message}</span>')
        self.picked.setTextFormat(Qt.TextFormat.RichText)
        QTimer.singleShot(2200, self._update_summary)


# ---------- 输出目录记忆 ----------

class ImagePicker:
    """选一张图片，回调把路径交回来。

    为什么不用 QFileDialog 的静态取文件方法（真实事故 2026-12-10）：
    那个静态方法是**模态**的，项目规则本来也禁止模态对话框。
    用户在窗口里点「从图片识别…」，模态框压在窗口上，选完图后
    回调又是在模态事件循环里跑，识别一慢界面就像死掉一样。
    改成内存文件选择器：非模态、不阻塞事件循环、可测试。
    """

    FILTER = "图片 (*.png *.jpg *.jpeg *.webp *.bmp)"

    def __init__(self, parent: QWidget | None = None) -> None:
        self.parent = parent
        self._dialog = None   # 保持引用，否则窗口会被 Python 回收后闪退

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
    """非模态目录选择器：选中目录时回调传入该路径；取消或关闭不触发回调。

    为什么不用 `QFileDialog.getExistingDirectory` / `QFileDialog.exec()`：
    静态取目录方法和 exec() 都是嵌套模态事件循环，主窗口选目录时界面会
    「像死掉一样」（见 AGENTS.md 的模态禁令）。这里和 ImagePicker 一样，
    创建非模态 QFileDialog，用 finished 信号把结果交回主线程。
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        self.parent = parent
        self._dialog = None   # 保持引用，否则可能被 Python 回收后闪退
        self._on_done = None

    def pick(self, start: str, on_done) -> None:
        from PySide6.QtWidgets import QFileDialog

        # 已有窗口正在等选择时先取消旧的选择，避免叠出多个框。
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
        """起始目录不存在时退到最近的已存在父目录，再退到下载/主目录。

        否则 QFileDialog 会回落到进程当前工作目录（实测截图里显示仓库根），
        用户点「选择输出目录」看到的不是自己的下载位置。
        """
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
                    # 有些平台把当前目录视为选中项。
                    paths = [dialog.directory().absolutePath()]
                chosen = paths[0] if paths else ""
        except (RuntimeError, AttributeError):
            chosen = ""
        if chosen and callback is not None:
            callback(chosen)


def _config_file() -> Path:
    """界面配置路径。

    支持环境变量覆盖，测试时指向临时目录，避免污染真实配置。
    """
    base = config_dir()
    base.mkdir(parents=True, exist_ok=True)
    return base / "ui.json"


def load_last_folder() -> str:
    import json

    path = _config_file()
    if not path.exists():
        return ""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return str(data.get("last_folder") or "")
    except (json.JSONDecodeError, OSError):
        return ""


def save_last_folder(folder: str) -> None:
    import json

    if not folder:
        return
    path = _config_file()
    data: dict[str, object] = {}
    if path.exists():
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                data = loaded
        except (json.JSONDecodeError, OSError):
            data = {}
    data["last_folder"] = folder
    try:
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        pass