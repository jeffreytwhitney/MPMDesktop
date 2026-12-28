from unittest.mock import Mock

import MPMDesktop


def test_main_starts_with_maximized_window(monkeypatch):
    app = Mock()
    app.exec.return_value = 0
    window = Mock()
    monkeypatch.setattr(MPMDesktop, "QApplication", Mock(return_value=app))
    monkeypatch.setattr(MPMDesktop, "MainWindow", Mock(return_value=window))
    monkeypatch.setattr(MPMDesktop, "configure_logging", Mock())
    monkeypatch.setattr(MPMDesktop.sys, "excepthook", MPMDesktop.sys.excepthook)

    assert MPMDesktop.main() == 0
    window.showMaximized.assert_called_once_with()
    window.show.assert_not_called()
    app.exec.assert_called_once_with()
