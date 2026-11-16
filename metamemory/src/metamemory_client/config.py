"""客户端配置与运行数据独立于源代码；密钥通过文件或指定环境变量读取。"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit


@dataclass
class ClientConfig:
    url: str = "http://127.0.0.1:8000"
    api_key_file: str = ""
    api_key_env: str = "MM_API_KEY"
    data_dir: str = ""
    timeout_seconds: int = 10
    allow_insecure_http: bool = False
    capture_enabled: bool = True

    def validate(self):
        parsed = urlsplit(self.url)
        if (
            parsed.scheme not in ("http", "https")
            or not parsed.hostname
            or parsed.username
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError("客户端 URL 必须是不含凭证、query/fragment 的 HTTP(S) 服务地址")
        if (
            parsed.scheme == "http"
            and parsed.hostname not in ("localhost", "127.0.0.1", "::1")
            and not self.allow_insecure_http
        ):
            raise ValueError("非本机 HTTP 必须显式配置 allow_insecure_http；公网连接使用 HTTPS")
        if not 1 <= self.timeout_seconds <= 120:
            raise ValueError("timeout_seconds 必须在 1..120")
        return self

    def key(self):
        value = (
            Path(self.api_key_file).expanduser().read_text().strip()
            if self.api_key_file
            else os.environ.get(self.api_key_env, "")
        )
        if not value:
            raise ValueError("缺少客户端 API Key 文件或环境变量")
        return value

    def data_path(self):
        target = (
            Path(self.data_dir).expanduser()
            if self.data_dir
            else Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")) / "metamemory-client"
        ).resolve()
        code = Path(__file__).resolve().parent.parent
        if target == code or target.is_relative_to(code):
            raise ValueError("客户端运行数据不得写入代码目录")
        return target


def load_client_config(path=None):
    path = path or os.environ.get("MM_CLIENT_CONFIG")
    values = json.loads(Path(path).expanduser().read_text()) if path else {}
    if os.environ.get("MM_API_URL"):
        values["url"] = os.environ["MM_API_URL"]
    if os.environ.get("MM_API_KEY_FILE"):
        values["api_key_file"] = os.environ["MM_API_KEY_FILE"]
    return ClientConfig(**values).validate()
