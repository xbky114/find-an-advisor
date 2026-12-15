"""Run the advisor CLI from any directory, or open the panel without arguments."""
import sys

from advisor.__main__ import main


def open_panel():
    from advisor.server import make_server

    sys.stdout.reconfigure(encoding="utf-8")
    with make_server(0) as server:
        url = f"http://127.0.0.1:{server.server_port}/"
        print(url, "  保持窗口打开，按 Ctrl+C 停止。", flush=True)
        if sys.stdout.isatty():
            import webbrowser
            webbrowser.open(url)
        server.serve_forever()


if __name__ == "__main__":
    if len(sys.argv) > 1:
        raise SystemExit(main())
    try:
        open_panel()
    except KeyboardInterrupt:
        pass
