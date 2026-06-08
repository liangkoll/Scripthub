from PyQt5.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QComboBox, 
    QPushButton, QGroupBox, QFormLayout, QSpinBox, QCheckBox
)
from PyQt5.QtCore import Qt

class SettingsDialog(QDialog):
    def __init__(self, config_manager, parent=None):
        super().__init__(parent)
        self.config_manager = config_manager
        self.setWindowTitle("设置")
        self.setModal(True)
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowContextHelpButtonHint)
        self.setup_ui()
        self.load_config()

    def setup_ui(self):
        layout = QVBoxLayout()

        # 日志设置组
        log_group = QGroupBox("日志设置")
        log_layout = QFormLayout()

        # 日志等级
        self.log_level_combo = QComboBox()
        self.log_level_combo.addItems(["DEBUG", "INFO", "WARNING", "ERROR"])
        log_layout.addRow("日志等级:", self.log_level_combo)

        # 最大日志行数
        self.max_log_lines_spin = QSpinBox()
        self.max_log_lines_spin.setRange(100, 10000)
        self.max_log_lines_spin.setSingleStep(100)
        log_layout.addRow("最大日志行数:", self.max_log_lines_spin)

        # 单行最大长度
        self.max_line_length_spin = QSpinBox()
        self.max_line_length_spin.setRange(100, 1000)
        self.max_line_length_spin.setSingleStep(50)
        log_layout.addRow("单行最大长度:", self.max_line_length_spin)

        log_group.setLayout(log_layout)
        layout.addWidget(log_group)

        # 执行设置组
        exec_group = QGroupBox("执行设置")
        exec_layout = QFormLayout()

        # 自动检测交互模式
        self.auto_detect_checkbox = QCheckBox("自动检测交互模式")
        exec_layout.addRow("", self.auto_detect_checkbox)

        # 脚本超时时间
        self.script_timeout_spin = QSpinBox()
        self.script_timeout_spin.setRange(30, 600)
        self.script_timeout_spin.setSingleStep(30)
        exec_layout.addRow("脚本超时时间(秒):", self.script_timeout_spin)

        exec_group.setLayout(exec_layout)
        layout.addWidget(exec_group)

        # 按钮
        button_layout = QHBoxLayout()
        self.save_btn = QPushButton("保存")
        self.save_btn.clicked.connect(self.save_config)
        self.cancel_btn = QPushButton("取消")
        self.cancel_btn.clicked.connect(self.reject)

        button_layout.addStretch()
        button_layout.addWidget(self.save_btn)
        button_layout.addWidget(self.cancel_btn)

        layout.addLayout(button_layout)
        self.setLayout(layout)

    def load_config(self):
        """加载配置到UI"""
        self.log_level_combo.setCurrentText(self.config_manager.get("log_level", "INFO"))
        self.max_log_lines_spin.setValue(self.config_manager.get("max_log_lines", 1000))
        self.max_line_length_spin.setValue(self.config_manager.get("max_line_length", 300))
        self.auto_detect_checkbox.setChecked(self.config_manager.get("auto_detect_interactive", True))
        self.script_timeout_spin.setValue(self.config_manager.get("script_timeout", 300))

    def save_config(self):
        """保存配置"""
        self.config_manager.set("log_level", self.log_level_combo.currentText())
        self.config_manager.set("max_log_lines", self.max_log_lines_spin.value())
        self.config_manager.set("max_line_length", self.max_line_length_spin.value())
        self.config_manager.set("auto_detect_interactive", self.auto_detect_checkbox.isChecked())
        self.config_manager.set("script_timeout", self.script_timeout_spin.value())

        if self.config_manager.save_config():
            self.accept()
        else:
            from PyQt5.QtWidgets import QMessageBox
            QMessageBox.warning(self, "保存失败", "配置文件保存失败")
