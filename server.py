from __future__ import annotations

import argparse
import json
import mimetypes
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from copy_agent import CopyAgentError, api_config_from_payload, generate_copy, options_from_payload


ROOT = Path(__file__).resolve().parent
STATIC_DIR = ROOT / "static"


def load_env_file(path: Path = ROOT / ".env") -> None:
    if not path.is_file():
        return

    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export ") :].strip()
        if "=" not in line:
            continue

        key, value = line.split("=", 1)
        key = key.strip()
        value = _clean_env_value(value.strip())
        if key and not os.environ.get(key):
            os.environ[key] = value


def _clean_env_value(value: str) -> str:
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
        return value[1:-1]
    return value


class CopyAgentHandler(BaseHTTPRequestHandler):
    server_version = "ClipCopyAgent/1.0"

    def do_GET(self) -> None:
        if self.path in ("/", "/index.html"):
            self._serve_file(STATIC_DIR / "index.html")
            return
        if self.path.startswith("/static/"):
            relative = self.path.removeprefix("/static/").split("?", 1)[0]
            self._serve_file(STATIC_DIR / relative)
            return
        self._json_response({"error": "Not found"}, status=404)

    def do_POST(self) -> None:
        if self.path.split("?", 1)[0] != "/api/generate":
            self._json_response({"error": "Not found"}, status=404)
            return

        try:
            payload = self._read_json()
            source_text = str(payload.get("source_text") or "")
            options = options_from_payload(payload)
            api_config = api_config_from_payload(payload)
            use_ai = bool(payload.get("use_ai", True))

            # 打印调试信息
            print(f"[DEBUG] use_ai: {use_ai}")
            print(f"[DEBUG] api_config: {api_config is not None}")
            if api_config:
                print(f"[DEBUG] API URL: {api_config.base_url}")
                print(f"[DEBUG] Model: {api_config.model}")

            result = generate_copy(source_text, options, api_config, use_ai=use_ai)
            self._json_response(result)
        except CopyAgentError as exc:
            print(f"[ERROR] CopyAgentError: {exc}")
            self._json_response({"error": str(exc)}, status=400)
        except json.JSONDecodeError:
            self._json_response({"error": "请求 JSON 格式不正确。"}, status=400)
        except Exception as exc:
            print(f"[ERROR] Exception: {type(exc).__name__}: {exc}")
            import traceback
            traceback.print_exc()
            self._json_response({"error": f"服务内部错误：{exc}"}, status=500)

    def log_message(self, format: str, *args: Any) -> None:
        print(f"{self.address_string()} - {format % args}")

    def _read_json(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length)
        if not raw:
            return {}
        return json.loads(raw.decode("utf-8"))

    def _serve_file(self, path: Path) -> None:
        resolved = path.resolve()
        if not str(resolved).startswith(str(STATIC_DIR.resolve())) or not resolved.is_file():
            self._json_response({"error": "Not found"}, status=404)
            return

        content_type, _ = mimetypes.guess_type(str(resolved))
        body = resolved.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", content_type or "application/octet-stream")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _json_response(self, data: dict[str, Any], status: int = 200) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run the local clip copywriting agent.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", default=8765, type=int)
    return parser.parse_args()


def main() -> None:
    load_env_file()
    args = parse_args()
    server = ThreadingHTTPServer((args.host, args.port), CopyAgentHandler)
    print(f"剪辑文案生成 agent 已启动: http://{args.host}:{args.port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n正在关闭服务...")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
