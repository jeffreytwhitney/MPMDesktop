"""Application-wide light and dark themes."""

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPalette, QPen, QPixmap
from PyQt6.QtWidgets import QApplication, QComboBox, QProxyStyle, QStyle, QStyleOption, QWidget


def _palette(
    colors: dict[QPalette.ColorRole, str], disabled_text: str, disabled_background: str,
) -> QPalette:
    palette = QPalette()
    for role, color in colors.items():
        palette.setColor(role, QColor(color))
    for role in (
        QPalette.ColorRole.Text, QPalette.ColorRole.WindowText,
        QPalette.ColorRole.ButtonText, QPalette.ColorRole.PlaceholderText,
    ):
        palette.setColor(QPalette.ColorGroup.Disabled, role, QColor(disabled_text))
    for role in (QPalette.ColorRole.Base, QPalette.ColorRole.Button):
        palette.setColor(QPalette.ColorGroup.Disabled, role, QColor(disabled_background))
    return palette


def _read_only_style(palette: QPalette) -> str:
    """Give read-only text fields the disabled look; a palette alone can't target them."""
    disabled = QPalette.ColorGroup.Disabled
    background = palette.color(disabled, QPalette.ColorRole.Base).name()
    text = palette.color(disabled, QPalette.ColorRole.Text).name()
    border = palette.color(QPalette.ColorRole.Mid).name()
    return (
        "QLineEdit:read-only, QPlainTextEdit:read-only, QTextEdit:read-only {"
        f" background-color: {background}; color: {text};"
        f" border: 1px solid {border}; border-radius: 2px; padding: 1px; }}"
    )


_LIGHT_COLORS = {
    QPalette.ColorRole.Window: "#f6f7f9",
    QPalette.ColorRole.WindowText: "#1a1d21",
    QPalette.ColorRole.Base: "#ffffff",
    QPalette.ColorRole.AlternateBase: "#eef1f4",
    QPalette.ColorRole.ToolTipBase: "#fffbe6",
    QPalette.ColorRole.ToolTipText: "#202020",
    QPalette.ColorRole.Text: "#1a1d21",
    QPalette.ColorRole.Button: "#e5e9ee",
    QPalette.ColorRole.ButtonText: "#1a1d21",
    QPalette.ColorRole.BrightText: "#9b1c1c",
    QPalette.ColorRole.Highlight: "#1e5e9e",
    QPalette.ColorRole.HighlightedText: "#ffffff",
    QPalette.ColorRole.Link: "#075aac",
    QPalette.ColorRole.LinkVisited: "#613e9b",
    QPalette.ColorRole.Light: "#ffffff",
    QPalette.ColorRole.Midlight: "#f5f6f8",
    QPalette.ColorRole.Dark: "#8b939d",
    QPalette.ColorRole.Mid: "#b8bfc7",
    QPalette.ColorRole.Shadow: "#525c66",
    QPalette.ColorRole.PlaceholderText: "#606c77",
    QPalette.ColorRole.Accent: "#1e5e9e",
}

_DARK_COLORS = {
    QPalette.ColorRole.Window: "#252525",
    QPalette.ColorRole.WindowText: "#f0f0f0",
    QPalette.ColorRole.Base: "#1c1c1c",
    QPalette.ColorRole.AlternateBase: "#303030",
    QPalette.ColorRole.ToolTipBase: "#383838",
    QPalette.ColorRole.ToolTipText: "#ffffff",
    QPalette.ColorRole.Text: "#f0f0f0",
    QPalette.ColorRole.Button: "#353535",
    QPalette.ColorRole.ButtonText: "#f0f0f0",
    QPalette.ColorRole.BrightText: "#ff7777",
    QPalette.ColorRole.Highlight: "#3b78b4",
    QPalette.ColorRole.HighlightedText: "#ffffff",
    QPalette.ColorRole.Link: "#80bfff",
    QPalette.ColorRole.LinkVisited: "#ccaaff",
    QPalette.ColorRole.Light: "#5b5b5b",
    QPalette.ColorRole.Midlight: "#484848",
    QPalette.ColorRole.Dark: "#151515",
    QPalette.ColorRole.Mid: "#303030",
    QPalette.ColorRole.Shadow: "#0c0c0c",
    QPalette.ColorRole.PlaceholderText: "#b5b5b5",
    QPalette.ColorRole.Accent: "#3b78b4",
}


def theme_icon() -> QIcon:
    pixmap = QPixmap(32, 32)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    circle = QRectF(2, 2, 28, 28)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#ffffff"))
    painter.drawEllipse(circle)
    painter.setBrush(QColor("#252525"))
    painter.drawPie(circle, 90 * 16, 180 * 16)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(QPen(QColor("#777777"), 1.5))
    painter.drawEllipse(circle)
    painter.end()
    return QIcon(pixmap)


def wrench_icon() -> QIcon:
    """Outline of an open-ended wrench, angled with the jaw at the top right."""
    pixmap = QPixmap(32, 32)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.translate(16, 16)
    painter.rotate(45)
    head = QPainterPath()
    head.addEllipse(QPointF(0, -8), 8, 8)
    handle = QPainterPath()
    handle.addRoundedRect(QRectF(-3.5, -4, 7, 21), 3.5, 3.5)
    jaw = QPainterPath()
    jaw.addRect(QRectF(-3, -18, 6, 10))
    painter.setPen(QPen(QColor("#808080"), 2))
    painter.drawPath(head.united(handle).subtracted(jaw).simplified())
    painter.end()
    return QIcon(pixmap)


def refresh_icon() -> QIcon:
    """Two arrows chasing each other around a circle."""
    pixmap = QPixmap(32, 32)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    color = QColor("#3b78b4")
    for _ in range(2):
        painter.setPen(QPen(color, 3.5))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawArc(QRectF(6, 6, 20, 20), 35 * 16, 125 * 16)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        painter.drawPolygon(QPointF(20, 12), QPointF(30, 8), QPointF(29, 18))
        # Rotate half a turn to draw the opposite arrow.
        painter.translate(32, 32)
        painter.rotate(180)
    painter.end()
    return QIcon(pixmap)


class _CheckboxOutlineStyle(QProxyStyle):
    def __init__(self) -> None:
        super().__init__("Fusion")

    def drawPrimitive(
        self, element: QStyle.PrimitiveElement, option: QStyleOption | None,
        painter: QPainter | None, widget: QWidget | None = None,
    ) -> None:
        super().drawPrimitive(element, option, painter, widget)
        if (element != QStyle.PrimitiveElement.PE_IndicatorCheckBox or option is None
                or painter is None or option.palette.color(QPalette.ColorRole.Window).lightness() < 128):
            return
        enabled = bool(option.state & QStyle.StateFlag.State_Enabled)
        painter.save()
        painter.setPen(QPen(QColor("#5c626a" if enabled else "#9da2a9"), 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(option.rect.adjusted(0, 0, -1, -1))
        painter.restore()


class ThemeController:
    def __init__(self, app: QApplication, *, is_dark: bool = False):
        self.app = app
        self.app.setStyle(_CheckboxOutlineStyle())
        self.light_palette = _palette(_LIGHT_COLORS, "#696e74", "#dde0e4")
        self.dark_palette = _palette(_DARK_COLORS, "#a3a3a3", "#404040")
        self.set_dark(is_dark)

    def toggle(self) -> None:
        self.set_dark(not self.is_dark)

    def set_dark(self, is_dark: bool) -> None:
        self.is_dark = is_dark
        palette = self.dark_palette if self.is_dark else self.light_palette
        self.app.setPalette(palette)
        self.app.setPalette(palette, "QCheckBox")
        self.app.setStyleSheet(_read_only_style(palette))
        for widget in self.app.allWidgets():
            if isinstance(widget, QComboBox):
                widget.setPalette(palette)
                widget.view().setPalette(palette)
