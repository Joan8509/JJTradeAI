import unittest
from unittest.mock import Mock,patch
import ui_server
from types import SimpleNamespace


class UIServerTests(unittest.TestCase):
    def test_windows_sets_ui_socket_policy(self):
        factory=Mock(return_value=object())
        version=SimpleNamespace(major=10,platform_version=(10,0,20348))
        with patch.object(ui_server.sys,'platform','win32'),patch.object(ui_server.sys,'getwindowsversion',return_value=version,create=True),patch.object(ui_server.platform,'_syscmd_ver'),patch.object(ui_server.asyncio,'WindowsSelectorEventLoopPolicy',factory,create=True),patch.object(ui_server.asyncio,'set_event_loop_policy') as install:
            ui_server.configure_ui_event_loop()
            factory.assert_called_once_with();install.assert_called_once_with(factory.return_value)
            self.assertEqual(ui_server.platform._syscmd_ver(),('Windows','10','10.0.20348'))

    def test_other_platform_preserves_existing_policy(self):
        with patch.object(ui_server.sys,'platform','linux'),patch.object(ui_server.asyncio,'set_event_loop_policy') as install:
            ui_server.configure_ui_event_loop();install.assert_not_called()
