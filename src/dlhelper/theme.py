"""界面主题：Fluent Design 视觉，配色采样自 Ghost Downloader 真实界面。

采样值（tools/probes/sample_colors.py）：
    页面背景 #F0F0F0 主色 #0078D7 卡片 #FFFFFF/#FAFAFA 正文 #1A1A1A
深色模式按 Fluent 官方深色值换算。

本模块只管「长什么样」，不含业务逻辑。
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Palette:
    name: str
    window_bg: str
    surface: str
    surface_alt: str
    surface_hover: str
    surface_pressed: str
    border: str
    border_soft: str
    border_strong: str
    accent: str
    accent_hover: str
    accent_pressed: str
    accent_soft: str
    text: str
    text_secondary: str
    text_disabled: str
    danger: str
    success: str
    thumb: str
    check_mark: str


LIGHT = Palette(
    name="light",
    window_bg="#F0F0F0",
    surface="#FFFFFF",
    surface_alt="#FAFAFA",
    surface_hover="#F5F5F5",
    surface_pressed="#EBEBEB",
    border="#E1E1E1",
    border_soft="#EBEBEB",
    border_strong="#CFCFCF",
    accent="#0078D7",
    accent_hover="#106EBE",
    accent_pressed="#005A9E",
    accent_soft="#E5F1FB",
    text="#1A1A1A",
    text_secondary="#5F5F5F",
    text_disabled="#A6A6A6",
    danger="#C42B1C",
    success="#0F7B0F",
    thumb="#C4C4C4",
    check_mark="#FFFFFF",
)

DARK = Palette(
    name="dark",
    window_bg="#1F1F1F",
    surface="#2C2C2C",
    surface_alt="#272727",
    surface_hover="#333333",
    surface_pressed="#242424",
    border="#3D3D3D",
    border_soft="#303030",
    border_strong="#4E4E4E",
    accent="#4CC2FF",
    accent_hover="#6ECFFF",
    accent_pressed="#3AA9E0",
    accent_soft="#1B3A4D",
    text="#F2F2F2",
    text_secondary="#A8A8A8",
    text_disabled="#6E6E6E",
    danger="#FF99A4",
    success="#6CCB5F",
    thumb="#575757",
    check_mark="#10222E",
)


def detect_system_dark() -> bool:
    """读注册表判断系统是否深色；失败按浅色。"""
    try:
        import winreg

        key = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
        )
        value, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
        winreg.CloseKey(key)
        return int(value) == 0
    except (OSError, ImportError, ValueError):
        return False


def get_palette(dark: bool | None = None) -> Palette:
    if dark is None:
        dark = detect_system_dark()
    return DARK if dark else LIGHT


def build_stylesheet(p: Palette) -> str:
    """全局样式表。"""
    return f"""
QWidget {{
    font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
    font-size: 13px;
    color: {p.text};
}}
QDialog, QMainWindow, QWidget#PageRoot {{
    background: {p.window_bg};
}}

QLabel#TitleLabel {{
    font-size: 20px;
    font-weight: 600;
    color: {p.text};
}}
QLabel#SubtitleLabel, QLabel#HintLabel {{
    font-size: 12px;
    color: {p.text_secondary};
}}
QLabel#StatLabel {{
    font-size: 13px;
    font-weight: 600;
    color: {p.text};
}}
QLabel#CaptionLabel {{
    font-size: 11px;
    color: {p.text_secondary};
}}

/* 输入框：Fluent 的下划线强调 */
QLineEdit {{
    background: {p.surface};
    border: 1px solid {p.border};
    border-bottom: 2px solid {p.border};
    border-radius: 5px;
    padding: 7px 11px;
    selection-background-color: {p.accent};
    selection-color: #FFFFFF;
}}
QLineEdit:hover {{ background: {p.surface_hover}; }}
QLineEdit:focus {{
    background: {p.surface};
    border: 1px solid {p.border};
    border-bottom: 2px solid {p.accent};
}}

QComboBox {{
    background: {p.surface};
    border: 1px solid {p.border};
    border-bottom: 2px solid {p.border};
    border-radius: 5px;
    padding: 6px 10px;
    min-width: 92px;
}}
QComboBox:hover {{ background: {p.surface_hover}; }}
QComboBox:focus {{ border-bottom: 2px solid {p.accent}; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox QAbstractItemView {{
    background: {p.surface};
    border: 1px solid {p.border};
    border-radius: 6px;
    padding: 4px;
    selection-background-color: {p.accent_soft};
    selection-color: {p.text};
    outline: none;
}}

/* 按钮：常态为浅色卡片按钮 */
QPushButton {{
    background: {p.surface};
    border: 1px solid {p.border};
    border-radius: 5px;
    padding: 7px 15px;
    color: {p.text};
}}
QPushButton:hover {{
    background: {p.surface_hover};
    border-color: {p.border};
}}
QPushButton:pressed {{ background: {p.surface_pressed}; }}
QPushButton:disabled {{
    background: {p.surface_alt};
    color: {p.text_disabled};
    border-color: {p.border_soft};
}}

/* 侧栏按钮：贴边、无边框、靠背景色区分 */
QPushButton#SideButton {{
    background: transparent;
    border: none;
    border-radius: 5px;
    padding: 9px 12px;
    text-align: left;
    color: {p.text};
}}
QPushButton#SideButton:hover {{ background: {p.surface_hover}; }}
QPushButton#SideButton:pressed {{ background: {p.surface_pressed}; }}

/* 主按钮：Fluent 蓝 */
QPushButton#AccentButton {{
    background: {p.accent};
    border: 1px solid {p.accent};
    color: #FFFFFF;
    font-weight: 600;
    padding: 8px 28px;
    border-radius: 5px;
}}
QPushButton#AccentButton:hover {{
    background: {p.accent_hover};
    border-color: {p.accent_hover};
}}
QPushButton#AccentButton:pressed {{
    background: {p.accent_pressed};
    border-color: {p.accent_pressed};
}}
QPushButton#AccentButton:disabled {{
    background: {p.border};
    border-color: {p.border};
    color: {p.text_disabled};
}}

/* 表格：去掉网格，靠行间距营造卡片感 */
QTableWidget {{
    background: {p.window_bg};
    border: none;
    gridline-color: transparent;
    outline: none;
    selection-background-color: {p.accent_soft};
}}
QTableWidget::item {{
    border: none;
    padding: 0 8px;
}}
QTableWidget::item:selected {{
    background: {p.accent_soft};
    color: {p.text};
}}
QHeaderView {{ background: {p.window_bg}; }}
QHeaderView::section {{
    background: {p.window_bg};
    border: none;
    border-bottom: 1px solid {p.border};
    padding: 6px 8px;
    color: {p.text_secondary};
    font-size: 12px;
    font-weight: 600;
}}
QTableCornerButton::section {{ background: {p.window_bg}; border: none; }}

/* 复选框：自绘圆形勾选，避免默认方框缺口 */
QCheckBox::indicator {{
    width: 18px;
    height: 18px;
    border: 1px solid {p.text_secondary};
    border-radius: 4px;
    background: {p.surface};
}}
QCheckBox::indicator:hover {{ border-color: {p.accent}; }}
QCheckBox::indicator:checked {{
    background: {p.accent};
    border-color: {p.accent};
    image: none;
}}

/* 滚动条：细窄 */
QScrollBar:vertical {{
    background: transparent;
    width: 11px;
    margin: 0;
}}
QScrollBar::handle:vertical {{
    background: {p.thumb};
    border-radius: 5px;
    min-height: 32px;
}}
QScrollBar::handle:vertical:hover {{ background: {p.text_disabled}; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: none; }}
QScrollBar:horizontal {{ background: transparent; height: 11px; }}
QScrollBar::handle:horizontal {{
    background: {p.thumb};
    border-radius: 5px;
    min-width: 32px;
}}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0; }}

QFrame#Separator {{
    background: {p.border_soft};
    border: none;
    max-height: 1px;
}}

QToolTip {{
    background: {p.surface};
    color: {p.text};
    border: 1px solid {p.border};
    border-radius: 4px;
    padding: 5px 9px;
}}
"""