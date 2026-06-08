#!/usr/bin/env python3
"""调试颜色显示问题"""

import sys
import os

# 添加项目根目录到Python路径
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from main import MainWindow
from PyQt5.QtWidgets import QApplication

# 测试颜色解析功能
if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = MainWindow()
    
    # 直接测试ANSI转义序列
    test_ansi = "\033[31m这是红色文本\033[0m"
    print(f"原始ANSI: {repr(test_ansi)}")
    
    # 测试日志添加
    window.append_log(test_ansi)
    
    # 测试带服务器前缀的ANSI
    server_ansi = "[192.168.1.100] \033[32m这是绿色文本\033[0m"
    window.append_log(server_ansi)
    
    # 测试其他颜色
    window.append_log("\033[33m这是黄色文本\033[0m")
    window.append_log("\033[34m这是蓝色文本\033[0m")
    window.append_log("\033[35m这是洋红色文本\033[0m")
    window.append_log("\033[36m这是青色文本\033[0m")
    
    window.show()
    sys.exit(app.exec_())