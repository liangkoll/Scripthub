import json
import os
import logging

CONFIG_FILE = "config/settings.json"

DEFAULT_CONFIG = {
    "log_level": "INFO",  # DEBUG, INFO, WARNING, ERROR
    "max_log_lines": 1000,
    "max_line_length": 300,
    "auto_detect_interactive": True,
    "script_timeout": 300
}

class ConfigManager:
    def __init__(self):
        self.config = self.load_config()
    
    def load_config(self):
        """加载配置文件"""
        if os.path.exists(CONFIG_FILE):
            try:
                with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
                    config = json.load(f)
                # 合并默认配置，确保所有字段都存在
                for key, value in DEFAULT_CONFIG.items():
                    if key not in config:
                        config[key] = value
                return config
            except Exception as e:
                print(f"加载配置文件失败: {e}")
                return DEFAULT_CONFIG.copy()
        return DEFAULT_CONFIG.copy()
    
    def save_config(self):
        """保存配置文件"""
        try:
            os.makedirs(os.path.dirname(CONFIG_FILE), exist_ok=True)
            with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
                json.dump(self.config, f, indent=2, ensure_ascii=False)
            return True
        except Exception as e:
            print(f"保存配置文件失败: {e}")
            return False
    
    def get(self, key, default=None):
        """获取配置项"""
        return self.config.get(key, default)
    
    def set(self, key, value):
        """设置配置项"""
        self.config[key] = value
    
    def get_log_level(self):
        """获取日志等级"""
        level_name = self.config.get("log_level", "INFO")
        return getattr(logging, level_name, logging.INFO)
    
    def set_log_level(self, level_name):
        """设置日志等级"""
        if level_name in ["DEBUG", "INFO", "WARNING", "ERROR"]:
            self.config["log_level"] = level_name
            return True
        return False
