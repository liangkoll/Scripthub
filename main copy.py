import sys
import os
from PyQt5.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QLineEdit, QPushButton, QListWidget, QListWidgetItem,
    QComboBox, QTextEdit, QCheckBox, QGroupBox, QFileDialog,
    QMessageBox, QSplitter, QTableWidget, QTableWidgetItem,
    QHeaderView, QDialog, QFormLayout, QDialogButtonBox
)
from PyQt5.QtCore import Qt, QThread, pyqtSignal
from PyQt5.QtGui import QColor, QFont

from modules.server_manager import ServerManager, ServerConfig
from modules.script_manager import ScriptManager
from modules.ssh_executor import SSHExecutor
from modules.logger import log_app, log_server, log_error, log_warning


class AddServerDialog(QDialog):
    def __init__(self, parent=None, server=None):
        super().__init__(parent)
        self.server = server
        if server:
            self.setWindowTitle("修改服务器")
        else:
            self.setWindowTitle("添加服务器")
        self.setModal(True)
        self.setup_ui()
        if server:
            self.fill_server_data()

    def setup_ui(self):
        layout = QFormLayout()

        self.ip_edit = QLineEdit()
        self.ip_edit.setPlaceholderText("192.168.1.100")
        
        self.port_edit = QLineEdit("55555")
        self.port_edit.setPlaceholderText("55555")
        
        self.username_edit = QLineEdit("root")
        self.username_edit.setPlaceholderText("root")
        
        self.password_edit = QLineEdit()
        self.password_edit.setEchoMode(QLineEdit.Password)
        self.password_edit.setPlaceholderText("密码")

        layout.addRow("IP地址:", self.ip_edit)
        layout.addRow("SSH端口:", self.port_edit)
        layout.addRow("用户名:", self.username_edit)
        layout.addRow("密码:", self.password_edit)

        buttons = QDialogButtonBox(
            QDialogButtonBox.Ok | QDialogButtonBox.Cancel
        )
        buttons.accepted.connect(self.validate_and_accept)
        buttons.rejected.connect(self.reject)

        main_layout = QVBoxLayout()
        main_layout.addLayout(layout)
        main_layout.addWidget(buttons)

        self.setLayout(main_layout)

    def fill_server_data(self):
        """填充服务器数据"""
        if self.server:
            self.ip_edit.setText(self.server.ip)
            self.port_edit.setText(str(self.server.port))
            self.username_edit.setText(self.server.username)
            self.password_edit.setText(self.server.password)

    def validate_and_accept(self):
        ip = self.ip_edit.text().strip()
        port = self.port_edit.text().strip()
        username = self.username_edit.text().strip()
        password = self.password_edit.text().strip()

        if not all([ip, port, username, password]):
            QMessageBox.warning(self, "验证失败", "请填写所有字段")
            return

        try:
            port_num = int(port)
            if port_num < 1 or port_num > 65535:
                raise ValueError()
        except ValueError:
            QMessageBox.warning(self, "验证失败", "端口号必须是1-65535之间的整数")
            return

        self.accept()

    def get_server_config(self):
        return ServerConfig(
            ip=self.ip_edit.text().strip(),
            port=int(self.port_edit.text().strip()),
            username=self.username_edit.text().strip(),
            password=self.password_edit.text().strip()
        )


class ExecutionThread(QThread):
    output_signal = pyqtSignal(str)
    finished_signal = pyqtSignal(dict)

    def __init__(self, servers, script_content, executor):
        super().__init__()
        self.servers = servers
        self.script_content = script_content
        self.executor = executor
        self.results = {}

    def run(self):
        def callback_func(message):
            self.output_signal.emit(message)
            
        for server in self.servers:
            if self.executor._stop_flag:
                break

            success, message = self.executor.execute_script(
                server,
                self.script_content,
                callback_func
            )
            self.results[server.ip] = {
                'success': success,
                'message': message
            }

        self.finished_signal.emit(self.results)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.server_manager = ServerManager()
        self.script_manager = ScriptManager()
        self.executor = SSHExecutor()
        self.execution_thread = None
        self.is_executing = False

        # 记录应用启动
        log_app("程序启动")

        self.setup_ui()
        self.load_servers_to_list()
        self.load_scripts_to_combo()
        
        # 记录初始化完成
        server_count = len(self.server_manager.get_all_servers())
        script_count = len(self.script_manager.get_script_names())
        log_app(f"初始化完成 - 加载 {server_count} 台服务器, {script_count} 个脚本")

    def setup_ui(self):
        self.setWindowTitle("服务器脚本执行工具")
        self.setGeometry(100, 100, 1200, 800)

        central_widget = QWidget()
        self.setCentralWidget(central_widget)

        main_layout = QVBoxLayout(central_widget)



        splitter = QSplitter(Qt.Horizontal)

        left_widget = QWidget()
        left_layout = QVBoxLayout(left_widget)

        script_group = QGroupBox("脚本选择")
        script_layout = QHBoxLayout()
        
        self.script_combo = QComboBox()
        self.script_combo.setMinimumWidth(200)
        self.script_combo.setMaximumWidth(300)
        
        self.refresh_btn = QPushButton("刷新脚本")
        self.refresh_btn.setMinimumWidth(100)
        self.refresh_btn.clicked.connect(self.refresh_scripts)
        
        script_layout.addWidget(QLabel("选择脚本:"))
        script_layout.addWidget(self.script_combo)
        script_layout.addWidget(self.refresh_btn)
        script_layout.addStretch()
        
        script_group.setLayout(script_layout)
        left_layout.addWidget(script_group)

        server_group = QGroupBox("服务器列表")
        server_layout = QVBoxLayout()

        button_layout = QHBoxLayout()
        self.select_all_btn = QPushButton("全选")
        self.select_all_btn.clicked.connect(self.select_all_servers)

        self.add_btn = QPushButton("添加服务器")
        self.add_btn.clicked.connect(self.add_server)
        
        self.import_btn = QPushButton("导入列表")
        self.import_btn.clicked.connect(self.import_servers)
        
        self.export_btn = QPushButton("导出列表")
        self.export_btn.clicked.connect(self.export_servers)

        self.remove_btn = QPushButton("删除选中")
        self.remove_btn.clicked.connect(self.remove_server)
        
        self.clear_btn = QPushButton("清空列表")
        self.clear_btn.clicked.connect(self.clear_servers)
        
        self.test_btn = QPushButton("测试连接")
        self.test_btn.clicked.connect(self.test_connection)

        button_layout.addWidget(self.select_all_btn)
        button_layout.addWidget(self.add_btn)
        button_layout.addWidget(self.import_btn)
        button_layout.addWidget(self.export_btn)
        button_layout.addWidget(self.remove_btn)
        button_layout.addWidget(self.clear_btn)
        button_layout.addWidget(self.test_btn)

        self.server_table = QTableWidget()
        self.server_table.setColumnCount(5)
        self.server_table.setHorizontalHeaderLabels(["选择", "IP地址", "端口", "用户名", "状态"])
        self.server_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.server_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.server_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.server_table.cellDoubleClicked.connect(self.on_server_double_clicked)

        server_layout.addLayout(button_layout)
        server_layout.addWidget(self.server_table, 1)  # 让服务器表格占据剩余空间
        server_group.setLayout(server_layout)
        
        left_layout.addWidget(server_group, 1)  # 让服务器组占据左侧的主要空间

        right_widget = QWidget()
        right_layout = QVBoxLayout(right_widget)

        output_group = QGroupBox("执行日志")
        output_layout = QVBoxLayout()

        self.output_text = QTextEdit()
        self.output_text.setReadOnly(True)
        self.output_text.setFont(QFont("Consolas", 9))
        self.output_text.setStyleSheet("background-color: #1e1e1e; color: #d4d4d4; font-family: Consolas, monospace;")
        self.output_text.setAcceptRichText(True)

        self.clear_log_btn = QPushButton("清空日志")
        self.clear_log_btn.clicked.connect(self.clear_log)

        output_layout.addWidget(self.output_text)
        output_layout.addWidget(self.clear_log_btn)
        output_group.setLayout(output_layout)

        action_layout = QHBoxLayout()
        
        self.execute_btn = QPushButton("执行脚本")
        self.execute_btn.setStyleSheet("""
            QPushButton {
                background-color: #4CAF50;
                color: white;
                font-weight: bold;
                padding: 10px;
                border-radius: 5px;
            }
            QPushButton:hover {
                background-color: #45a049;
            }
            QPushButton:disabled {
                background-color: #cccccc;
            }
        """)
        self.execute_btn.clicked.connect(self.execute_script)
        
        self.stop_btn = QPushButton("停止执行")
        self.stop_btn.setStyleSheet("""
            QPushButton {
                background-color: #f44336;
                color: white;
                font-weight: bold;
                padding: 10px;
                border-radius: 5px;
            }
            QPushButton:hover {
                background-color: #da190b;
            }
            QPushButton:disabled {
                background-color: #cccccc;
            }
        """)
        self.stop_btn.clicked.connect(self.stop_execution)
        self.stop_btn.setEnabled(False)

        action_layout.addWidget(self.execute_btn)
        action_layout.addWidget(self.stop_btn)

        right_layout.addWidget(output_group)
        right_layout.addLayout(action_layout)

        splitter.addWidget(left_widget)
        splitter.addWidget(right_widget)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 3)

        main_layout.addWidget(splitter)

        self.statusBar().showMessage("就绪")

    def load_servers_to_list(self):
        self.server_table.setRowCount(0)
        servers = self.server_manager.get_all_servers()
        
        for i, server in enumerate(servers):
            self.server_table.insertRow(i)
            
            checkbox = QCheckBox()
            checkbox.setChecked(True)
            checkbox.stateChanged.connect(self.on_checkbox_changed)
            self.server_table.setCellWidget(i, 0, checkbox)
            
            self.server_table.setItem(i, 1, QTableWidgetItem(server.ip))
            self.server_table.setItem(i, 2, QTableWidgetItem(str(server.port)))
            self.server_table.setItem(i, 3, QTableWidgetItem(server.username))
            
            status_item = QTableWidgetItem("未测试")
            status_item.setForeground(QColor("gray"))
            self.server_table.setItem(i, 4, status_item)

    def on_checkbox_changed(self, state):
        pass

    def load_scripts_to_combo(self):
        self.script_combo.clear()
        scripts = self.script_manager.get_script_names()
        self.script_combo.addItems(scripts)
        
        if scripts:
            self.statusBar().showMessage(f"已加载 {len(scripts)} 个脚本")
        else:
            self.statusBar().showMessage("未找到脚本文件")

    def refresh_scripts(self):
        self.script_manager.refresh()
        self.load_scripts_to_combo()
        self.append_log("脚本列表已刷新")

    def add_server(self):
        dialog = AddServerDialog(self)
        if dialog.exec_() == QDialog.Accepted:
            server = dialog.get_server_config()
            if self.server_manager.add_server(server):
                self.load_servers_to_list()
                log_app(f"添加服务器: {server.ip}:{server.port} ({server.username})")
                self.append_log(f"已添加服务器: {server.ip}:{server.port}")
                QMessageBox.information(self, "成功", "服务器添加成功")
            else:
                log_warning(f"服务器已存在: {server.ip}:{server.port}")
                QMessageBox.warning(self, "失败", "该服务器已存在")

    def remove_server(self):
        selected_rows = set()
        for row in range(self.server_table.rowCount()):
            checkbox = self.server_table.cellWidget(row, 0)
            if checkbox.isChecked():
                selected_rows.add(row)
        
        if not selected_rows:
            QMessageBox.warning(self, "提示", "请先选择要删除的服务器")
            return
        
        reply = QMessageBox.question(
            self, "确认删除",
            f"确定要删除选中的 {len(selected_rows)} 台服务器吗？",
            QMessageBox.Yes | QMessageBox.No
        )
        
        if reply == QMessageBox.Yes:
            for row in sorted(selected_rows, reverse=True):
                server = self.server_manager.get_server(row)
                if server:
                    log_app(f"删除服务器: {server.ip}:{server.port} ({server.username})")
                self.server_manager.remove_server(row)
            self.load_servers_to_list()
            log_app(f"已删除 {len(selected_rows)} 台服务器")
            self.append_log(f"已删除 {len(selected_rows)} 台服务器")

    def clear_servers(self):
        reply = QMessageBox.question(
            self, "确认清空",
            "确定要清空所有服务器吗？",
            QMessageBox.Yes | QMessageBox.No
        )
        
        if reply == QMessageBox.Yes:
            self.server_manager.clear_servers()
            self.load_servers_to_list()
            self.append_log("已清空所有服务器")
            log_app("已清空所有服务器")

    def select_all_servers(self):
        """切换选中状态：未全选时全选，已全选时全不选"""
        # 检查当前有多少服务器被选中
        checked_count = 0
        total_count = self.server_table.rowCount()
        
        for row in range(total_count):
            checkbox = self.server_table.cellWidget(row, 0)
            if checkbox and checkbox.isChecked():
                checked_count += 1
        
        # 如果已全选，则全不选；否则全选
        if checked_count == total_count and total_count > 0:
            # 全不选
            for row in range(total_count):
                checkbox = self.server_table.cellWidget(row, 0)
                if checkbox:
                    checkbox.setChecked(False)
            self.append_log("已取消选择所有服务器")
            self.append_log("\n")
            log_app("已取消选择所有服务器")
        else:
            # 全选
            for row in range(total_count):
                checkbox = self.server_table.cellWidget(row, 0)
                if checkbox:
                    checkbox.setChecked(True)
            self.append_log("已选中所有服务器")
            self.append_log("\n")
            log_app("已选中所有服务器")
            
    
    def on_server_double_clicked(self, row, column):
        """双击服务器行修改配置"""
        server = self.server_manager.get_server(row)
        if server:
            # 打开修改服务器对话框
            dialog = AddServerDialog(self, server)
            if dialog.exec_() == QDialog.Accepted:
                updated_server = dialog.get_server_config()
                if self.server_manager.update_server(row, updated_server):
                    self.load_servers_to_list()
                    self.append_log(f"已更新服务器: {updated_server.ip}:{updated_server.port}")
                    log_app(f"更新服务器: {updated_server.ip}:{updated_server.port}")
                else:
                    QMessageBox.warning(self, "失败", "更新服务器失败")

    def import_servers(self):
        file_path, _ = QFileDialog.getOpenFileName(
            self, "导入服务器列表",
            "", "文本文件 (*.txt);;CSV文件 (*.csv);;所有文件 (*.*)"
        )
        
        if file_path:
            count = self.server_manager.import_from_file(file_path)
            self.load_servers_to_list()
            self.append_log(f"已导入 {count} 台服务器")
            QMessageBox.information(self, "导入完成", f"成功导入 {count} 台服务器")

    def export_servers(self):
        file_path, _ = QFileDialog.getSaveFileName(
            self, "导出服务器列表",
            "", "文本文件 (*.txt);;CSV文件 (*.csv)"
        )
        
        if file_path:
            if self.server_manager.export_to_file(file_path):
                self.append_log(f"已导出服务器列表到: {file_path}")
                QMessageBox.information(self, "导出完成", "服务器列表导出成功")
            else:
                QMessageBox.warning(self, "导出失败", "导出服务器列表失败")

    def test_connection(self):
        selected_rows = []
        for row in range(self.server_table.rowCount()):
            checkbox = self.server_table.cellWidget(row, 0)
            if checkbox.isChecked():
                selected_rows.append(row)
        
        if not selected_rows:
            QMessageBox.warning(self, "提示", "请先选择要测试的服务器")
            return
        
        self.append_log("=" * 60)
        self.append_log("\n")
        self.append_log("开始测试服务器连接...")
        self.append_log("\n")
        for row in selected_rows:
            server = self.server_manager.get_server(row)
            if server:
                success, message = self.executor.test_connection(server)
                status_item = self.server_table.item(row, 4)
                
                if success:
                    status_item.setText("连接成功")
                    status_item.setForeground(QColor("green"))
                    self.append_log(f"[{server.ip}] {message}")
                    self.append_log("\n")
                else:
                    status_item.setText("连接失败")
                    status_item.setForeground(QColor("red"))
                    self.append_log(f"[{server.ip}] {message}")
                    self.append_log("\n")

        self.append_log("=" * 60)
        self.append_log("\n")
        self.append_log("连接测试完成")
        self.append_log("=" * 60)
        

    def execute_script(self):
        if self.is_executing:
            return
        
        script_name = self.script_combo.currentText()
        if not script_name:
            QMessageBox.warning(self, "提示", "请先选择要执行的脚本")
            return
        
        script = self.script_manager.get_script_by_name(script_name)
        if not script:
            QMessageBox.warning(self, "错误", "未找到选中的脚本")
            return
        
        selected_servers = []
        for row in range(self.server_table.rowCount()):
            checkbox = self.server_table.cellWidget(row, 0)
            if checkbox.isChecked():
                server = self.server_manager.get_server(row)
                if server:
                    selected_servers.append(server)
        
        if not selected_servers:
            QMessageBox.warning(self, "提示", "请先选择要执行的服务器")
            return
        
        # 记录执行开始
        log_app(f"开始执行脚本 '{script_name}' 到 {len(selected_servers)} 台服务器")
        
        self.is_executing = True
        self.executor.reset_stop_flag()
        
        self.execute_btn.setEnabled(False)
        self.stop_btn.setEnabled(True)
        
        self.append_log("=" * 60)
        self.append_log("\n")
        self.append_log(f"开始执行脚本: {script_name}")
        self.append_log("\n")
        self.append_log(f"执行服务器数量: {len(selected_servers)}")
        self.append_log("\n")
        self.append_log("=" * 60)
        self.append_log("\n")
        
        self.execution_thread = ExecutionThread(
            selected_servers,
            script.content,
            self.executor
        )
        self.execution_thread.output_signal.connect(self.append_log)
        self.execution_thread.finished_signal.connect(self.on_execution_finished)
        self.execution_thread.start()

    def stop_execution(self):
        if self.execution_thread and self.execution_thread.isRunning():
            self.executor.stop()
            self.append_log("正在停止执行...")
            self.stop_btn.setEnabled(False)

    def on_execution_finished(self, results):
        self.is_executing = False
        self.execute_btn.setEnabled(True)
        self.stop_btn.setEnabled(False)
        
        success_count = sum(1 for r in results.values() if r['success'])
        fail_count = len(results) - success_count
        
        # 记录执行完成
        log_app(f"执行完成 - 成功: {success_count} 台, 失败: {fail_count} 台")
        self.append_log("\n")
        self.append_log("=" * 60)
        self.append_log("\n")
        self.append_log(f"批量执行结束")
        self.append_log(f"成功: {success_count} 台, 失败: {fail_count} 台")
        self.append_log("\n")
        self.append_log("=" * 60)
        
        # 在执行完成后插入颜色重置标记，确保后续文本使用默认颜色
        cursor = self.output_text.textCursor()
        cursor.movePosition(cursor.End)
        cursor.insertHtml('<span style="color: #ffffff; background-color: #000000;"></span>')
        
        self.statusBar().showMessage(f"执行完成 - 成功: {success_count}, 失败: {fail_count}")

    def append_log(self, message):
        # 解析ANSI转义序列并应用颜色
        self._append_colored_text(message)
        self.output_text.verticalScrollBar().setValue(
            self.output_text.verticalScrollBar().maximum()
        )
        # 同时记录到服务器脚本执行日志
        log_server(message)

    def _append_colored_text(self, text):
        """解析ANSI转义序列并在QTextEdit中显示颜色"""
        # 颜色映射 - 使用更具体的颜色值以适应深色背景
        color_map = {
            '30': '#000000',      # 黑色
            '31': '#ff4757',      # 红色
            '32': '#26de81',      # 绿色
            '33': '#fed330',      # 黄色
            '34': '#48dbfb',      # 蓝色
            '35': '#a55eea',      # 洋红色
            '36': '#1dd1a1',      # 青色
            '37': '#ffffff',      # 白色
            '40': '#000000',      # 背景黑色
            '41': '#ff4757',      # 背景红色
            '42': '#26de81',      # 背景绿色
            '43': '#fed330',      # 背景黄色
            '44': '#48dbfb',      # 背景蓝色
            '45': '#a55eea',      # 背景洋红色
            '46': '#1dd1a1',      # 背景青色
            '47': '#ffffff'       # 背景白色
        }
        
        import re
        # 匹配ANSI转义序列
        ansi_escape = re.compile(r'\x1B\[(\d+(?:;\d+)*)m')
        
        parts = []
        current_color = None
        current_bg_color = None
        last_end = 0
        
        for match in ansi_escape.finditer(text):
            # 提取普通文本并应用当前颜色
            if match.start() > last_end:
                text_part = text[last_end:match.start()]
                parts.append((text_part, (current_color, current_bg_color)))
            
            # 提取颜色代码
            codes = match.group(1).split(';')
            for code in codes:
                if code in color_map:
                    if code.startswith('4'):
                        current_bg_color = color_map[code]
                    else:
                        current_color = color_map[code]
                elif code == '0':  # 重置
                    current_color = None
                    current_bg_color = None
            
            last_end = match.end()
        
        # 处理剩余文本并应用当前颜色
        if last_end < len(text):
            text_part = text[last_end:]
            parts.append((text_part, (current_color, current_bg_color)))
        
        # 应用颜色到QTextEdit
        cursor = self.output_text.textCursor()
        cursor.movePosition(cursor.End)
        
        for part in parts:
            text_part, color_info = part
            if text_part:
                # 转义HTML特殊字符并处理换行符
                text_part = text_part.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
                text_part = text_part.replace('\n', '<br>')
                
                if color_info:
                    color, bg_color = color_info
                    # 设置文本颜色和背景颜色
                    style = []
                    if color:
                        style.append(f'color: {color};')
                    if bg_color:
                        style.append(f'background-color: {bg_color};')
                    
                    if style:
                        style_str = ' '.join(style)
                        cursor.insertHtml(f'<span style="{style_str}">{text_part}</span>')
                    else:
                        # 使用默认颜色，不继承QTextEdit的当前颜色状态
                        cursor.insertHtml('<span style="color: #ffffff; background-color: #000000;">' + text_part + '</span>')
                else:
                    # 使用默认颜色，不继承QTextEdit的当前颜色状态
                    cursor.insertHtml('<span style="color: #ffffff; background-color: #000000;">' + text_part + '</span>')
            elif color_info:
                # 这里只是颜色重置，不需要插入文本
                pass

    def clear_log(self):
        self.output_text.clear()

    def closeEvent(self, event):
        if self.is_executing:
            reply = QMessageBox.question(
                self, "确认退出",
                "脚本正在执行中，确定要退出吗？",
                QMessageBox.Yes | QMessageBox.No
            )
            if reply == QMessageBox.Yes:
                self.stop_execution()
                event.accept()
            else:
                event.ignore()
        else:
            event.accept()


def main():
    app = QApplication(sys.argv)
    app.setStyle('Fusion')
    
    window = MainWindow()
    window.show()
    
    sys.exit(app.exec_())


if __name__ == '__main__':
    main()