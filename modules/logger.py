import os
import logging
import queue
import threading
from logging.handlers import RotatingFileHandler

# 确保日志目录存在
LOG_DIR = "log"
if not os.path.exists(LOG_DIR):
    os.makedirs(LOG_DIR)

# 读取配置文件中的日志等级
def get_log_level_from_config():
    """从配置文件读取日志等级"""
    try:
        config_file = "config/settings.json"
        if os.path.exists(config_file):
            import json
            with open(config_file, 'r', encoding='utf-8') as f:
                config = json.load(f)
            level_name = config.get("log_level", "INFO")
            return getattr(logging, level_name, logging.INFO), level_name
    except Exception as e:
        print(f"读取日志等级配置失败: {e}")
    return logging.INFO, "INFO"

# 获取初始日志等级
initial_log_level, initial_level_name = get_log_level_from_config()
_current_log_level = initial_log_level
print(f"[日志系统] 初始日志等级: {initial_level_name}")

# 配置应用日志
app_logger = logging.getLogger('app')
app_logger.setLevel(initial_log_level)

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
server_logger.setLevel(initial_log_level)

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
console_handler.setLevel(initial_log_level)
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


def update_log_level(level_name):
    """动态更新日志等级"""
    global _current_log_level
    level = getattr(logging, level_name, logging.INFO)
    _current_log_level = level
    # 更新 logger 等级
    app_logger.setLevel(level)
    server_logger.setLevel(level)
    # 更新所有 handler 等级
    for handler in app_logger.handlers:
        handler.setLevel(level)
    for handler in server_logger.handlers:
        handler.setLevel(level)
    # 确保 console_handler 也更新
    console_handler.setLevel(level)
    app_logger.log(level, f"日志等级已更新为: {level_name}")
    app_logger.log(level, f"app_logger handlers: {[h.level for h in app_logger.handlers]}")
    app_logger.log(level, f"server_logger handlers: {[h.level for h in server_logger.handlers]}")
    app_logger.log(level, f"console_handler level: {console_handler.level}")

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
    """记录应用日志（使用当前配置的日志等级）"""
    app_logger.log(_current_log_level, message)


def log_debug(message):
    """记录调试日志（使用当前配置的日志等级）"""
    app_logger.log(_current_log_level, message)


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