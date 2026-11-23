"""文件选择界面：把解析出的文件树变成可勾选的列表。

设计要点：
- 默认全不选，避免误下几百个文件；提供「全选 / 反选 / 按类型选」。
- 顶部显示总数量与总大小，勾选变化时实时更新「已选 N 项 / X GB」。
- 支持按文件名搜索，资源分享动辄上千文件。
- 记住上次输出目录（写进配置）。
- 解析在开窗之前完成（见 cli.cmd_pick），所以这里只负责纯 UI，不碰网络。
"""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .models import FileTree, RemoteFile, human_size

COL_CHECK = 0
COL_INDEX = 1
COL_SIZE = 2
COL_NAME = 3
COL_PATH = 4


class FilePickerDialog(QDialog):
    """文件勾选窗口。"""

    def __init__(
        self,
        tree: FileTree,
        *,
        default_folder: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.tree = tree
        self.selected: list[RemoteFile] = []
        self.output_folder = default_folder

        self.setWindowTitle("选择要下载的文件")
        self.resize(1080, 720)
        self._build_ui()
        self._populate()

    # ---------- 构建 ----------

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)

        title = self.tree.info.title or "(无标题)"
        head = QLabel(f"<b>{title}</b>")
        head.setTextFormat(Qt.TextFormat.RichText)
        layout.addWidget(head)

        self.summary = QLabel()
        layout.addWidget(self.summary)

        # 过滤行
        filters = QHBoxLayout()
        filters.addWidget(QLabel("搜索"))
        self.search = QLineEdit()
        self.search.setPlaceholderText("文件名包含…")
        self.search.textChanged.connect(self._apply_filter)
        filters.addWidget(self.search, 1)

        filters.addWidget(QLabel("类型"))
        self.ext_box = QComboBox()
        self.ext_box.addItem("全部", "")
        for ext, _count in self._ext_stats():
            self.ext_box.addItem(f".{ext}", ext)
        self.ext_box.currentIndexChanged.connect(self._apply_filter)
        filters.addWidget(self.ext_box)
        layout.addLayout(filters)

        # 表格
        self.table = QTableWidget(0, 5, self)
        self.table.setHorizontalHeaderLabels(["选", "#", "大小", "文件名", "所在目录"])
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(COL_CHECK, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(COL_INDEX, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(COL_SIZE, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(COL_NAME, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(COL_PATH, QHeaderView.ResizeMode.Interactive)
        self.table.setColumnWidth(COL_CHECK, 36)
        self.table.setColumnWidth(COL_INDEX, 60)
        self.table.setColumnWidth(COL_SIZE, 96)
        self.table.setColumnWidth(COL_PATH, 320)
        layout.addWidget(self.table, 1)

        # 批量操作
        actions = QHBoxLayout()
        for text, slot in (
            ("全选", lambda: self._set_all(True)),
            ("全不选", lambda: self._set_all(False)),
            ("反选", self._invert),
            ("只选当前筛选结果", lambda: self._set_all(True, filtered_only=True)),
        ):
            button = QPushButton(text)
            button.clicked.connect(slot)
            actions.addWidget(button)
        actions.addStretch(1)
        layout.addLayout(actions)

        # 输出目录
        folder_row = QHBoxLayout()
        folder_row.addWidget(QLabel("输出目录"))
        self.folder_label = QLabel(self.output_folder or "（下载器默认目录）")
        self.folder_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        folder_row.addWidget(self.folder_label, 1)
        browse = QPushButton("更改…")
        browse.clicked.connect(self._choose_folder)
        folder_row.addWidget(browse)
        layout.addLayout(folder_row)

        # 底部
        bottom = QHBoxLayout()
        self.picked = QLabel()
        bottom.addWidget(self.picked, 1)
        cancel = QPushButton("取消")
        cancel.clicked.connect(self.reject)
        bottom.addWidget(cancel)
        self.start_button = QPushButton("开始下载")
        self.start_button.setDefault(True)
        self.start_button.clicked.connect(self._accept)
        bottom.addWidget(self.start_button)
        layout.addLayout(bottom)

        self._update_summary()

    # ---------- 数据 ----------

    def _ext_stats(self) -> list[tuple[str, int]]:
        counts: dict[str, int] = {}
        for item in self.tree.files:
            ext = item.name.rsplit(".", 1)[-1].lower() if "." in item.name else "?"
            counts[ext] = counts.get(ext, 0) + 1
        return sorted(counts.items(), key=lambda pair: -pair[1])[:14]

    def _populate(self) -> None:
        self.table.setRowCount(len(self.tree.files))
        for row, item in enumerate(self.tree.files):
            check = QTableWidgetItem()
            check.setFlags(
                Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled
            )
            check.setCheckState(Qt.CheckState.Unchecked)
            self.table.setItem(row, COL_CHECK, check)

            index_item = QTableWidgetItem(str(row))
            index_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.table.setItem(row, COL_INDEX, index_item)

            size_item = QTableWidgetItem(item.size_text)
            size_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.table.setItem(row, COL_SIZE, size_item)

            self.table.setItem(row, COL_NAME, QTableWidgetItem(item.name))
            self.table.setItem(row, COL_PATH, QTableWidgetItem(item.parent_path))

        self.table.itemChanged.connect(self._on_item_changed)

    # ---------- 交互 ----------

    def _on_item_changed(self, item: QTableWidgetItem) -> None:
        if item.column() == COL_CHECK:
            self._update_summary()

    def _visible_rows(self) -> list[int]:
        return [
            row
            for row in range(self.table.rowCount())
            if not self.table.isRowHidden(row)
        ]

    def _set_all(self, checked: bool, *, filtered_only: bool = False) -> None:
        """设置勾选状态。

        filtered_only=True 时语义是「**只**选当前筛选结果」：
        可见行全部选中，被过滤掉的行全部取消。
        早期实现只做了「选中可见行」，隐藏项仍保持勾选，
        结果用户以为只下了筛选出的文件，实际连带下一堆没看见的 —— 已修正。
        """
        visible = set(self._visible_rows())
        state = Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked
        self.table.blockSignals(True)
        for row in range(self.table.rowCount()):
            if filtered_only and row not in visible:
                # 被过滤掉的一律取消
                cell = self.table.item(row, COL_CHECK)
                if cell:
                    cell.setCheckState(Qt.CheckState.Unchecked)
                continue
            cell = self.table.item(row, COL_CHECK)
            if cell:
                cell.setCheckState(state)
        self.table.blockSignals(False)
        self._update_summary()

    def _invert(self) -> None:
        self.table.blockSignals(True)
        for row in range(self.table.rowCount()):
            cell = self.table.item(row, COL_CHECK)
            if cell:
                cell.setCheckState(
                    Qt.CheckState.Unchecked
                    if cell.checkState() == Qt.CheckState.Checked
                    else Qt.CheckState.Checked
                )
        self.table.blockSignals(False)
        self._update_summary()

    def _apply_filter(self) -> None:
        keyword = self.search.text().strip().lower()
        ext = self.ext_box.currentData() or ""
        for row, item in enumerate(self.tree.files):
            match_text = not keyword or keyword in item.name.lower() or keyword in item.parent_path.lower()
            item_ext = item.name.rsplit(".", 1)[-1].lower() if "." in item.name else "?"
            match_ext = not ext or item_ext == ext
            self.table.setRowHidden(row, not (match_text and match_ext))
        self._update_summary()

    def _choose_folder(self) -> None:
        from PySide6.QtWidgets import QFileDialog

        start = self.output_folder or str(Path.home() / "Downloads")
        chosen = QFileDialog.getExistingDirectory(self, "选择输出目录", start)
        if chosen:
            self.output_folder = chosen
            self.folder_label.setText(chosen)
            save_last_folder(chosen)
            self._update_summary()

    def _update_summary(self) -> None:
        files = self.tree.files
        chosen = [
            files[row]
            for row in range(self.table.rowCount())
            if self.table.item(row, COL_CHECK)
            and self.table.item(row, COL_CHECK).checkState() == Qt.CheckState.Checked
        ]
        total = sum(f.size for f in chosen)
        self.summary.setText(
            f"共 {len(files)} 个文件，合计 {human_size(self.tree.total_size)}"
        )
        self.picked.setText(f"已选 {len(chosen)} 项，共 {human_size(total)}")
        self.start_button.setEnabled(bool(chosen))

    def _accept(self) -> None:
        files = self.tree.files
        self.selected = [
            files[row]
            for row in range(self.table.rowCount())
            if self.table.item(row, COL_CHECK)
            and self.table.item(row, COL_CHECK).checkState() == Qt.CheckState.Checked
        ]
        if not self.selected:
            # 不弹模态框：在窗口内提示即可。
            # 模态 QMessageBox 在无界面/自动化场景会永久阻塞（实测踩过）。
            self._flash("还没有选择任何文件", error=True)
            return
        self.accept()

    def _flash(self, message: str, *, error: bool = False) -> None:
        """在底部状态行给出就地提示，替代弹窗。"""
        color = "#c0392b" if error else "#2c7"
        self.picked.setText(f'<span style="color:{color}">{message}</span>')
        self.picked.setTextFormat(Qt.TextFormat.RichText)


def pick_files(
    tree: FileTree,
    *,
    default_folder: str = "",
) -> tuple[list[RemoteFile], str] | None:
    """便捷入口：返回 (选中文件, 输出目录)，用户取消则返回 None。"""
    app = QApplication.instance() or QApplication(sys.argv)
    dialog = FilePickerDialog(tree, default_folder=default_folder)
    if dialog.exec() == QDialog.DialogCode.Accepted:
        return dialog.selected, dialog.output_folder
    return None

# ---------- 输出目录记忆 ----------

def _config_file() -> Path:
    base = Path.home() / ".dlhelper"
    base.mkdir(parents=True, exist_ok=True)
    return base / "ui.json"


def load_last_folder() -> str:
    """读取上次使用的输出目录。"""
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
    """记住输出目录，下次开窗默认选中。"""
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
