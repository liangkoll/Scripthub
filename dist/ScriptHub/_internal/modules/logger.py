import os
import logging
import queue
import threading
from logging.handlers import RotatingFileHandler

# 确保日志目录存在
LOG_DIR = "log"
if not os.path.exists(LOG_DIR):
    os.makedirs(LOG_DIR)

# 配置应用日志
app_logger = logging.getLogger('app')
app_logger.setLevel(logging.INFO)

app_handler = RotatingFileHandler(
    os.path.join(LOG_DIR, 'app.log'),
    maxBytes=10*1024*1024,  # 10MB
    backupCount=5,
    encoding='utf-8'
)
app_handler.setFormatter(logging.Formatter(
    '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
))
app_logger.addHandler(app_handler)

# 配置服务器脚本执行日志
server_logger = logging.getLogger('server')
server_logger.setLevel(logging.INFO)

server_handler = RotatingFileHandler(
    os.path.join(LOG_DIR, 'server_script.log'),
    maxBytes=10*1024*1024,  # 10MB
    backupCount=5,
    encoding='utf-8'
)
server_handler.setFormatter(logging.Formatter(
    '%(asctime)s - %(message)s'
))
server_logger.addHandler(server_handler)

# 同时输出到控制台
console_handler = logging.StreamHandler()
console_handler.setLevel(logging.INFO)
console_handler.setFormatter(logging.Formatter(
    '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
))
# 确保控制台输出使用 UTF-8 编码
import sys
import io
if sys.stdout is not None and sys.stdout.encoding != 'utf-8':
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', line_buffering=True)
    console_handler.stream = sys.stdout

app_logger.addHandler(console_handler)

# 添加一个 UTF-8 编码的日志查看器说明
# 注意：app.log 和 server_script.log 文件使用 UTF-8 编码
# 请使用支持 UTF-8 的文本编辑器查看（如 VS Code、Notepad++ 等）
# 如果使用记事本查看出现乱码，请在记事本中选择"另存为"并选择 UTF-8 编码


# 异步日志队列
_log_queue = queue.Queue()
_log_worker_thread = None
_log_worker_running = False


def _log_worker():
    """后台日志写入线程"""
    global _log_worker_running
    while _log_worker_running:
        try:
            message = _log_queue.get(timeout=0.1)
            if message is None:  # 退出信号
                break
            server_logger.info(message)
            _log_queue.task_done()
        except queue.Empty:
            continue


def _ensure_log_worker():
    """确保日志工作线程运行"""
    global _log_worker_thread, _log_worker_running
    if _log_worker_thread is None or not _log_worker_thread.is_alive():
        _log_worker_running = True
        _log_worker_thread = threading.Thread(target=_log_worker, daemon=True)
        _log_worker_thread.start()


def log_app(message):
    """记录应用日志"""
    app_logger.info(message)


def log_server(message):
    """异步记录服务器脚本执行日志"""
    _ensure_log_worker()
    try:
        _log_queue.put_nowait(message)
    except queue.Full:
        # 队列满时丢弃旧日志，避免阻塞
        try:
            _log_queue.get_nowait()
            _log_queue.task_done()
            _log_queue.put_nowait(message)
        except queue.Empty:
            pass


def log_error(message):
    """记录错误日志"""
    app_logger.error(message)


def log_warning(message):
    """记录警告日志"""
    app_logger.warning(message)