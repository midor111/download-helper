"""默认的「选文件」实现（Qt 对话框）。

抽出来的原因：`flow.py` 不该知道「谁来选文件」。
命令行用 `cli._choose_files`，托盘用这个，测试用假的。

这个函数做的事和 `cli._choose_files` 的 GUI 分支完全一样，
但**不依赖 `cli`**——方向反过来才对。
"""

from __future__ import annotations

import sys
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..core.models import FileTree, RemoteFile


def choose_files_default(tree: "FileTree", folder: str):
    """弹出勾选窗口，返回 (选中文件, 输出目录)。

    返回 `(None, folder)` 表示取消。

    **只能在主线程调用**——它会创建并 exec 一个 Qt 对话框。
    """
    from PySide6.QtWidgets import QApplication, QDialog

    from ..picker import FilePickerDialog

    app = QApplication.instance() or QApplication(sys.argv)
    dialog = FilePickerDialog(tree, default_folder=folder)
    if dialog.exec() == QDialog.DialogCode.Accepted:
        return dialog.selected, dialog.output_folder
    return None, folder
