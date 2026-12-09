"""UI-only Streamlit entry point with a stable Windows socket event loop."""
import asyncio
import platform
import sys


def configure_ui_event_loop():
    if sys.platform == 'win32':
        # platform.system() can spawn an unbounded `cmd /c ver` during
        # Streamlit imports under a scheduled logon. Read the same version
        # directly from Windows instead, scoped to this UI process.
        version=sys.getwindowsversion()
        native_version='.'.join(str(v) for v in version.platform_version)
        platform._syscmd_ver=lambda *args,**kwargs:('Windows',str(version.major),native_version)
        # Proactor accept loops on this VPS have stopped accepting connections
        # after WinError 64. This process hosts HTTP/WebSockets, not the broker.
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())


def main():
    configure_ui_event_loop()
    from streamlit.web.cli import main as streamlit_main
    streamlit_main()


if __name__ == '__main__':
    main()
