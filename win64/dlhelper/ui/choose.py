from __future__ import annotations
import sys
from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from dlhelper.core.models import FileTree, RemoteFile
def choose_files_default(tree: "FileTree", folder: str):
    from PySide6.QtWidgets import QApplication, QDialog
    from dlhelper.ui.picker import FilePickerDialog
    app = QApplication.instance() or QApplication(sys.argv)
    dialog = FilePickerDialog(tree, default_folder=folder)
    if dialog.exec() == QDialog.DialogCode.Accepted:
        return dialog.selected, dialog.output_folder
    return None, folder
