import sys
import os
import re
import time
import threading
import queue
from PyQt5.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QLineEdit, QPushButton, QComboBox, QPlainTextEdit, QCheckBox, QGroupBox,
    QFileDialog, QMessageBox, QSplitter, QTableWidget, QTableWidgetItem,
    QHeaderView, QDialog, QFormLayout, QDialogButtonBox, QStyle, QToolBar, QAction
)
from PyQt5.QtCore import Qt, QThread, pyqtSignal, QTimer
from PyQt5.QtGui import QColor, QFont

from modules.server_manager import ServerManager, ServerConfig
from modules.script_manager import ScriptManager
from modules.ssh_executor import SSHExecutor
from modules.logger import log_app, log_server, log_warning
from modules.interactive_console import InteractiveConsole
from modules.config_manager import ConfigManager
from modules.settings_dialog import SettingsDialog


class AddServerDialog(QDialog):
    def __init__(self, parent=None, server=None):
        super().__init__(parent)
        self.server = server
        if server:
            self.setWindowTitle("修改服务器")
        else:
            self.setWindowTitle("添加服务器")
        self.setModal(True)
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowContextHelpButtonHint)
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
            self.password_edit.setText(getattr(self.server, 'password', ''))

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

    def __init__(self, servers, script_content, executor, interactive=False):
        super().__init__()
        self.servers = servers
        self.script_content = script_content
        self.executor = executor
        self.interactive = interactive
        self.results = {}

    def run(self):
        def callback_func(message):
            self.output_signal.emit(message)
            
        for server in self.servers:
            if getattr(self.executor, '_stop_flag', False):
                break

            success, message = self.executor.execute_script(
                server,
                self.script_content,
                callback_func,
                interactive=self.interactive
            )
            self.results[server.ip] = {
                'success': success,
                'message': message
            }

        self.finished_signal.emit(self.results)


class LogProcessThread(QThread):
    """后台日志处理线程 - 避免阻塞主线程"""
    log_ready_signal = pyqtSignal(str)
    
    def __init__(self):
        super().__init__()
        self.queue = queue.Queue()
        self.running = True
        self._ansi_escape = re.compile(r'\x1B\[(\d+(?:;\d+)*)m')
        self.max_line_length = 300
    
    def add_text(self, text):
        try:
            self.queue.put_nowait(text)
        except queue.Full:
            pass
    
    def run(self):
        batch = []
        while self.running:
            try:
                # 批量获取队列中的文本，减少处理次数
                item = self.queue.get(timeout=0.1)
                if item is None:  # 退出信号
                    break
                batch.append(item)
                
                # 继续获取队列中已有的其他项（非阻塞）
                while True:
                    try:
                        item = self.queue.get_nowait()
                        if item is None:  # 退出信号
                            break
                        batch.append(item)
                    except queue.Empty:
                        break
            except queue.Empty:
                continue
            
            if not batch:
                continue
            
            combined = ''.join(batch)
            batch = []
            
            # 在后台线程处理文本
            if len(combined) > 10000:
                # 大量输出：直接清理ANSI并截断
                clean_text = self._ansi_escape.sub('', combined)
                lines = clean_text.split('\n')
                truncated = []
                for line in lines:
                    if len(line) > self.max_line_length:
                        truncated.append(line[:self.max_line_length] + '...[已截断]')
                    else:
                        truncated.append(line)
                self.log_ready_signal.emit('\n'.join(truncated))
            else:
                # 少量输出：保留颜色处理
                self.log_ready_signal.emit(combined)
    
    def stop(self):
        self.running = False
        self.queue.put(None)  # 唤醒阻塞的get


class MainWindow(QMainWindow):
    MAX_LOG_LINES = 1000  # 限制日志最大行数，防止内存溢出
    MAX_LINE_LENGTH = 300  # 单行最大长度，超过则截断（磁盘检查脚本输出行极长）
    
    def __init__(self):
        super().__init__()
        self.server_manager = ServerManager()
        self.script_manager = ScriptManager()
        self.executor = SSHExecutor()
        self.execution_thread = None
        self.is_executing = False
        
        # 配置管理器
        self.config_manager = ConfigManager()
        
        # 应用配置文件中的日志等级
        from modules.logger import update_log_level
        log_level_name = self.config_manager.get("log_level", "INFO")
        update_log_level(log_level_name)
        
        # 后台日志处理线程
        self.log_thread = LogProcessThread()
        self.log_thread.log_ready_signal.connect(self._append_log_to_ui)
        self.log_thread.start()

        # 记录应用启动
        log_app("程序启动")

        self.setup_ui()
        self.load_data()
        
        
        # # 记录初始化完成
        # server_count = len(self.server_manager.get_all_servers())
        # script_count = len(self.script_manager.get_script_names())
        # log_app(f"初始化完成 - 加载 {server_count} 台服务器, {script_count} 个脚本")

    def setup_ui(self):
        self.setWindowTitle("运维脚本执行工具")
        self.setGeometry(100, 100, 1200, 800)

        central_widget = QWidget()
        self.setCentralWidget(central_widget)

        main_layout = QVBoxLayout(central_widget)


        self.create_toolbar()
        splitter = QSplitter(Qt.Horizontal)

        left_widget = QWidget()
        left_layout = QVBoxLayout(left_widget)

        top_controls = QHBoxLayout()
        self.script_combo = QComboBox()
        self.script_combo.setMinimumWidth(150)
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("搜索IP或用户名...")
        self.search_input.textChanged.connect(self.filter_servers) # 绑定搜索事件
        
        top_controls.addWidget(QLabel("脚本:"))
        top_controls.addWidget(self.script_combo)
        top_controls.addWidget(QLabel("搜索:"))
        top_controls.addWidget(self.search_input)
        left_layout.addLayout(top_controls)

        self.server_table = QTableWidget()
        self.server_table.setColumnCount(5)
        self.server_table.setHorizontalHeaderLabels(["选择", "IP地址", "端口", "用户名", "状态"])
        header = self.server_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.Fixed) # 选择框
        header.resizeSection(0, 50)
        header.setSectionResizeMode(1, QHeaderView.Stretch) # IP拉伸
        header.setSectionResizeMode(2, QHeaderView.ResizeToContents) # 端口
        header.setSectionResizeMode(3, QHeaderView.ResizeToContents) # 用户
        header.setSectionResizeMode(4, QHeaderView.ResizeToContents) # 状态

        self.server_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.server_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.server_table.cellDoubleClicked.connect(self.on_server_double_clicked)
        
        left_layout.addWidget(QLabel("服务器列表:"))
        left_layout.addWidget(self.server_table)

        # 3. 左侧按钮
        btn_layout = QHBoxLayout()
        self.select_all_btn = QPushButton("全选/反选")
        self.select_all_btn.clicked.connect(self.toggle_select_all)
        self.add_btn = QPushButton("添加")
        self.add_btn.clicked.connect(self.add_server)
        self.remove_btn = QPushButton("删除")
        self.remove_btn.clicked.connect(self.remove_server)
        
        btn_layout.addWidget(self.select_all_btn)
        btn_layout.addWidget(self.add_btn)
        btn_layout.addWidget(self.remove_btn)
        btn_layout.addStretch()
        left_layout.addLayout(btn_layout)

        # --- 右侧区域 ---
        right_widget = QWidget()
        right_layout = QVBoxLayout(right_widget)
        
        # 使用交互式控制台替代普通文本框
        self.console = InteractiveConsole()
        self.console.input_submitted.connect(self.on_user_input)
        
        action_layout = QHBoxLayout()
        self.execute_btn = QPushButton("执行脚本")
        self.execute_btn.setStyleSheet("background-color: #4CAF50; color: white; font-weight: bold; padding: 8px;")
        self.execute_btn.clicked.connect(self.execute_script)
        
        self.stop_btn = QPushButton("停止执行")
        self.stop_btn.setStyleSheet("background-color: #f44336; color: white; font-weight: bold; padding: 8px;")
        self.stop_btn.clicked.connect(self.stop_execution)
        self.stop_btn.setEnabled(False)
        
        self.interactive_mode_btn = QPushButton("交互模式")
        self.interactive_mode_btn.setStyleSheet("background-color: #2196F3; color: white; font-weight: bold; padding: 8px;")
        self.interactive_mode_btn.setCheckable(True)
        self.interactive_mode_btn.setChecked(False)
        self.interactive_mode_btn.toggled.connect(self.console.set_interactive_mode)
        
        action_layout.addWidget(self.execute_btn)
        action_layout.addWidget(self.stop_btn)
        action_layout.addWidget(self.interactive_mode_btn)
        action_layout.addStretch()

        right_layout.addWidget(QLabel("执行日志:"))
        right_layout.addWidget(self.console)
        right_layout.addLayout(action_layout)

        splitter.addWidget(left_widget)
        splitter.addWidget(right_widget)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 2) # 右侧日志区域更宽

        main_layout.addWidget(splitter)
        self.statusBar().showMessage("就绪")

    def create_toolbar(self):
        toolbar = QToolBar("主工具栏")
        self.addToolBar(toolbar)
        
        refresh_act = QAction("刷新脚本", self)
        refresh_act.triggered.connect(self.refresh_scripts)
        toolbar.addAction(refresh_act)
        
        toolbar.addSeparator()
        
        import_act = QAction("导入列表", self)
        import_act.triggered.connect(self.import_servers)
        toolbar.addAction(import_act)
        
        export_act = QAction("导出列表", self)
        export_act.triggered.connect(self.export_servers)
        toolbar.addAction(export_act)

        toolbar.addSeparator()
        
        test_act = QAction("测试连接", self)
        test_act.triggered.connect(self.test_connection)
        toolbar.addAction(test_act)

        clear_log_act = QAction("清空日志", self)
        clear_log_act.triggered.connect(self.clear_log)
        toolbar.addAction(clear_log_act)

        toolbar.addSeparator()
        
        settings_act = QAction("设置", self)
        settings_act.triggered.connect(self.open_settings)
        toolbar.addAction(settings_act)

    def load_data(self):
        """统一加载数据入口"""
        self.load_scripts_to_combo()
        self.refresh_server_table()
        
        server_count = len(self.server_manager.get_all_servers())
        script_count = len(self.script_manager.get_script_names())
        log_app(f"初始化完成 - 加载 {server_count} 台服务器, {script_count} 个脚本")

    def load_scripts_to_combo(self):
        current = self.script_combo.currentText()
        self.script_combo.clear()
        scripts = self.script_manager.get_script_names()
        self.script_combo.addItems(scripts)
        idx = self.script_combo.findText(current)
        if idx >= 0:
            self.script_combo.setCurrentIndex(idx)

    def refresh_server_table(self, filter_text=""):
        """优化：批量更新表格，支持过滤"""
        self.server_table.setUpdatesEnabled(False) # 暂停UI刷新，提升性能
        self.server_table.setRowCount(0)
        
        servers = self.server_manager.get_all_servers()
        
        for i, server in enumerate(servers):
            # 简单的搜索过滤逻辑
            if filter_text:
                if filter_text not in server.ip and filter_text not in server.username:
                    continue
            
            row_pos = self.server_table.rowCount()
            self.server_table.insertRow(row_pos)
            
            checkbox = QCheckBox()
            checkbox.setChecked(True)
            # 注意：在实际复杂场景中，checkbox状态改变应更新数据模型，这里简化处理
            self.server_table.setCellWidget(row_pos, 0, checkbox)
            
            self.server_table.setItem(row_pos, 1, QTableWidgetItem(server.ip))
            self.server_table.setItem(row_pos, 2, QTableWidgetItem(str(server.port)))
            self.server_table.setItem(row_pos, 3, QTableWidgetItem(server.username))
            
            status_item = QTableWidgetItem("未测试")
            status_item.setForeground(QColor("gray"))
            self.server_table.setItem(row_pos, 4, status_item)
            
        self.server_table.setUpdatesEnabled(True) # 恢复UI刷新

    def filter_servers(self):
        text = self.search_input.text()
        self.refresh_server_table(text)

    def toggle_select_all(self):
        # 简单的全选/反选逻辑
        is_all_checked = True
        for row in range(self.server_table.rowCount()):
            cb = self.server_table.cellWidget(row, 0)
            if cb and not cb.isChecked():
                is_all_checked = False
                break
        
        # 如果当前是全选，则反选；否则全选
        target_state = not is_all_checked
        for row in range(self.server_table.rowCount()):
            cb = self.server_table.cellWidget(row, 0)
            if cb:
                cb.setChecked(target_state)

    def add_server(self):
        dialog = AddServerDialog(self)
        if dialog.exec_() == QDialog.Accepted:
            server = dialog.get_server_config()
            if self.server_manager.add_server(server):
                row_pos = self.server_table.rowCount()
                self.server_table.insertRow(row_pos)
                self.refresh_server_table(self.search_input.text()) 
                log_app(f"添加服务器: {server.ip}")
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
            self.refresh_server_table(self.search_input.text())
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
            self.refresh_server_table(self.search_input.text())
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
            
    
    def on_server_double_clicked(self, row):
        """双击服务器行修改配置"""
        server = self.server_manager.get_server(row)
        if server:
            # 打开修改服务器对话框
            dialog = AddServerDialog(self, server)
            if dialog.exec_() == QDialog.Accepted:
                updated_server = dialog.get_server_config()
                if self.server_manager.update_server(row, updated_server):
                    self.refresh_server_table(self.search_input.text())
                    self.append_log(f"已更新服务器: {updated_server.ip}:{updated_server.port}")
                    log_app(f"更新服务器: {updated_server.ip}:{updated_server.port}")
                else:
                    QMessageBox.warning(self, "失败", "更新服务器失败")
    def refresh_scripts(self):
        self.script_manager.refresh()
        self.load_scripts_to_combo()
        self.append_log("脚本列表已刷新\n")


    def import_servers(self):
        file_path, _ = QFileDialog.getOpenFileName(
            self, "导入服务器列表",
            "", "文本文件 (*.txt);;CSV文件 (*.csv);;所有文件 (*.*)"
        )
        
        if file_path:
            count = self.server_manager.import_from_file(file_path)
            self.refresh_server_table(self.search_input.text())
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
        self.append_log("\n")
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
        self.append_log("\n")
        self.append_log("=" * 60)
        self.append_log("\n")
        self.append_log(f"开始执行脚本: {script_name}")
        self.append_log("\n")
        self.append_log(f"执行服务器数量: {len(selected_servers)}")
        self.append_log("\n")
        self.append_log("=" * 60)
        self.append_log("\n")
        
        # 自动检测脚本是否需要交互模式
        from modules.ssh_executor import check_script_needs_interaction
        needs_interaction = check_script_needs_interaction(script.content)
        
        # 如果脚本需要交互模式，自动启用
        if needs_interaction:
            self.interactive_mode_btn.setChecked(True)
            self.append_log("[自动检测] 脚本包含交互式命令，已自动启用交互模式\n")
            log_app(f"脚本 '{script_name}' 检测到交互式命令，自动启用交互模式")
        
        # 获取交互模式状态
        interactive = self.interactive_mode_btn.isChecked()
        
        self.execution_thread = ExecutionThread(
            selected_servers,
            script.content,
            self.executor,
            interactive=interactive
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
        self.append_log("\n")
        self.append_log(f"成功: {success_count} 台, 失败: {fail_count} 台")
        self.append_log("\n")
        self.append_log("=" * 60)
        
        # 如果交互模式是开启的，自动关闭
        if self.interactive_mode_btn.isChecked():
            self.interactive_mode_btn.setChecked(False)
            self.append_log("\n[系统] 脚本执行完成，已自动关闭交互模式\n")
        
        self.statusBar().showMessage(f"执行完成 - 成功: {success_count}, 失败: {fail_count}")

    def append_log(self, message):
        # 将日志发送到后台处理线程，完全不阻塞主线程
        self.log_thread.add_text(message)
    
    def _append_log_to_ui(self, text):
        """从后台线程接收处理好的文本并更新UI"""
        # 使用交互式控制台显示日志
        self.console.append_text(text)
        
        # 异步写入日志文件
        log_server(text)
    
    def on_user_input(self, user_input):
        """处理用户输入"""
        if self.execution_thread and self.execution_thread.isRunning():
            # 将用户输入提交给SSH执行器
            self.executor.submit_input(user_input)
    
    def clear_log(self):
        self.console.clear()

    def open_settings(self):
        """打开设置对话框"""
        dialog = SettingsDialog(self.config_manager, self)
        if dialog.exec_() == QDialog.Accepted:
            # 配置已保存，应用新的日志等级
            from modules.logger import update_log_level
            log_level_name = self.config_manager.get("log_level", "INFO")
            update_log_level(log_level_name)
            self.append_log(f"[系统] 日志等级已更新为: {log_level_name}\n")

    def closeEvent(self, event):
        if self.is_executing:
            reply = QMessageBox.question(
                self, "确认退出",
                "脚本正在执行中，确定要退出吗？",
                QMessageBox.Yes | QMessageBox.No
            )
            if reply == QMessageBox.Yes:
                self.stop_execution()
                self.log_thread.stop()
                self.log_thread.wait(2000)
                event.accept()
            else:
                event.ignore()
        else:
            self.log_thread.stop()
            self.log_thread.wait(2000)
            event.accept()


def main():
    try:
        app = QApplication(sys.argv)
        app.setStyle('Fusion')
        
        window = MainWindow()
        window.show()
        
        sys.exit(app.exec_())
    except KeyboardInterrupt:
        # 优雅处理 Ctrl+C 中断
        sys.exit(0)
    except Exception as e:
        # 记录其他异常
        log_error(f"程序异常退出: {str(e)}")
        sys.exit(1)


if __name__ == '__main__':
    main()