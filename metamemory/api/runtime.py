"""服务进程拥有信号生命周期，确保组合根在 HTTP 停止后关闭数据库/Worker。"""

import signal
from contextlib import contextmanager

import uvicorn


class ServiceServer(uvicorn.Server):
    @contextmanager
    def capture_signals(self):
        previous = {sig: signal.signal(sig, self.handle_exit) for sig in (signal.SIGINT, signal.SIGTERM)}
        try:
            yield
        finally:
            for sig, handler in previous.items():
                signal.signal(sig, handler)
        # 不重新发出信号：交还 bootstrap 的 finally 完成资源关闭。
