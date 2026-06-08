from PyQt5.QtWidgets import QWidget, QVBoxLayout, QPlainTextEdit, QLineEdit, QHBoxLayout, QLabel, QPushButton
from PyQt5.QtCore import pyqtSignal, Qt, QEvent
from PyQt5.QtGui import QFont, QTextCharFormat, QColor, QTextCursor
import re


class InteractiveConsole(QWidget):
    """交互式控制台组件 - 支持输出显示和用户输入"""
    input_submitted = pyqtSignal(str)
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self.interactive_mode = False
        self._ansi_escape = re.compile(r'\x1B\[(\d+(?:;\d+)*)m')
        self._default_format = QTextCharFormat()
        self._default_format.setForeground(QColor(255, 255, 255))
        
        # ANSI颜色代码映射
        self._ansi_color_map = {
            '30': QColor(0, 0, 0),          # 黑色
            '31': QColor(255, 0, 0),        # 红色
            '32': QColor(0, 255, 0),        # 绿色
            '33': QColor(255, 255, 0),      # 黄色
            '34': QColor(0, 0, 255),        # 蓝色
            '35': QColor(255, 0, 255),      # 紫色
            '36': QColor(0, 255, 255),      # 青色
            '37': QColor(255, 255, 255),    # 白色
            '90': QColor(128, 128, 128),    # 灰色
            '91': QColor(255, 85, 85),      # 亮红色
            '92': QColor(85, 255, 85),      # 亮绿色
            '93': QColor(255, 255, 85),     # 亮黄色
            '94': QColor(85, 85, 255),      # 亮蓝色
            '95': QColor(255, 85, 255),     # 亮紫色
            '96': QColor(85, 255, 255),     # 亮青色
            '97': QColor(255, 255, 255),    # 亮白色
        }
        self.setup_ui()
    
    def setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        
        # 输出显示区域
        self.output_area = QPlainTextEdit()
        self.output_area.setReadOnly(True)
        self.output_area.setFont(QFont("Consolas", 9))
        self.output_area.setStyleSheet("background-color: #1e1e1e; color: #d4d4d4; border: none;")
        self.output_area.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        
        # 输入区域
        input_widget = QWidget()
        input_widget.setStyleSheet("background-color: #1e1e1e; border-top: 1px solid #333;")
        input_layout = QHBoxLayout(input_widget)
        input_layout.setContentsMargins(5, 5, 5, 5)
        input_layout.setSpacing(5)
        
        self.input_label = QLabel("输入:")
        self.input_label.setStyleSheet("color: #4CAF50; font-weight: bold;")
        self.input_label.setVisible(False)
        
        self.input_field = QLineEdit()
        self.input_field.setFont(QFont("Consolas", 9))
        self.input_field.setStyleSheet(
            "background-color: #2d2d2d; color: #d4d4d4; border: 1px solid #555; "
            "padding: 5px; border-radius: 3px;"
        )
        self.input_field.setVisible(False)
        self.input_field.returnPressed.connect(self.submit_input)
        self.input_field.setPlaceholderText("输入后按回车或点击发送按钮...")
        
        self.send_btn = QPushButton("发送")
        self.send_btn.setStyleSheet(
            "background-color: #4CAF50; color: white; font-weight: bold; "
            "padding: 5px 15px; border-radius: 3px;"
        )
        self.send_btn.setVisible(False)
        self.send_btn.clicked.connect(self.submit_input)
        
        input_layout.addWidget(self.input_label)
        input_layout.addWidget(self.input_field, 1)
        input_layout.addWidget(self.send_btn)
        input_layout.addStretch()
        
        layout.addWidget(self.output_area)
        layout.addWidget(input_widget)
    
    def set_interactive_mode(self, enabled: bool):
        """设置交互模式"""
        self.interactive_mode = enabled
        self.input_label.setVisible(enabled)
        self.input_field.setVisible(enabled)
        self.send_btn.setVisible(enabled)
        self.input_field.clear()
        if enabled:
            self.input_field.setFocus()
    
    def submit_input(self):
        """提交用户输入"""
        user_input = self.input_field.text()
        if not user_input and not self.interactive_mode:
            return
        
        self.input_field.clear()
        
        # 在控制台显示用户输入
        if user_input:
            self.append_text(f"> {user_input}\n", is_user_input=True)
        
        # 发送输入信号
        self.input_submitted.emit(user_input)
    
    def append_text(self, text, is_user_input=False):
        """追加文本到输出区域"""
        cursor = self.output_area.textCursor()
        cursor.movePosition(QTextCursor.End)
        
        if is_user_input:
            # 用户输入用绿色显示
            fmt = QTextCharFormat()
            fmt.setForeground(QColor(76, 175, 80))
            cursor.insertText(text, fmt)
        else:
            # 处理ANSI转义序列
            self._insert_colored_text(cursor, text)
        
        self.output_area.setTextCursor(cursor)
        self.output_area.ensureCursorVisible()
    
    def _insert_colored_text(self, cursor, text):
        """插入带颜色的文本 - 优先使用ANSI颜色，否则使用关键词着色"""
        # 检查是否包含ANSI颜色代码
        if self._ansi_escape.search(text):
            self._insert_ansi_colored_text(cursor, text)
        else:
            self._insert_keyword_colored_text(cursor, text)
    
    def _insert_ansi_colored_text(self, cursor, text):
        """解析并插入带ANSI颜色的文本"""
        # 查找所有ANSI转义序列及其位置
        pattern = re.compile(r'(\x1B\[(\d+(?:;\d+)*)m)')
        parts = []
        last_end = 0
        current_color = None
        
        for match in pattern.finditer(text):
            # 添加ANSI代码之前的文本
            if match.start() > last_end:
                text_segment = text[last_end:match.start()]
                parts.append((text_segment, current_color))
            
            # 解析颜色代码
            color_code = match.group(2)
            if color_code == '0':
                # 重置颜色
                current_color = None
            elif color_code in self._ansi_color_map:
                current_color = self._ansi_color_map[color_code]
            
            last_end = match.end()
        
        # 添加最后的文本
        if last_end < len(text):
            text_segment = text[last_end:]
            parts.append((text_segment, current_color))
        
        # 插入文本
        for text_segment, color in parts:
            if color:
                fmt = QTextCharFormat()
                fmt.setForeground(color)
                cursor.insertText(text_segment, fmt)
            else:
                cursor.insertText(text_segment, self._default_format)
    
    def _insert_keyword_colored_text(self, cursor, text):
        """基于关键词的文本着色（仅当没有ANSI颜色时使用）"""
        # 定义颜色规则：(关键词, 颜色)
        color_rules = [
            ('ERROR', QColor(255, 71, 87)),
            ('失败', QColor(255, 71, 87)),
            ('不存在', QColor(255, 71, 87)),
            ('SUCCESS', QColor(38, 222, 129)),
            ('成功', QColor(38, 222, 129)),
            ('正在运行', QColor(38, 222, 129)),
            ('通过', QColor(38, 222, 129)),
            ('WARNING', QColor(254, 211, 48)),
            ('警告', QColor(254, 211, 48)),
            ('未发现', QColor(254, 211, 48)),
        ]
        
        # 分隔符规则
        separator_rules = [
            ('===', QColor(72, 219, 251)),
            ('---', QColor(72, 219, 251)),
        ]
        
        # 查找所有需要着色的位置
        segments = []  # (start, end, color)
        
        for keyword, color in color_rules + separator_rules:
            start = 0
            while True:
                pos = text.find(keyword, start)
                if pos == -1:
                    break
                segments.append((pos, pos + len(keyword), color))
                start = pos + len(keyword)
        
        # 如果没有找到任何关键词，使用默认颜色
        if not segments:
            cursor.insertText(text, self._default_format)
            return
        
        # 按位置排序
        segments.sort(key=lambda x: x[0])
        
        # 合并重叠的段（如果有）
        merged = [segments[0]]
        for start, end, color in segments[1:]:
            last_start, last_end, last_color = merged[-1]
            if start < last_end:
                # 重叠，保留第一个的颜色
                continue
            else:
                merged.append((start, end, color))
        
        # 插入文本
        current_pos = 0
        for start, end, color in merged:
            # 插入前面的普通文本
            if start > current_pos:
                cursor.insertText(text[current_pos:start], self._default_format)
            
            # 插入带颜色的文本
            fmt = QTextCharFormat()
            fmt.setForeground(color)
            cursor.insertText(text[start:end], fmt)
            
            current_pos = end
        
        # 插入剩余的文本
        if current_pos < len(text):
            cursor.insertText(text[current_pos:], self._default_format)
    
    def clear(self):
        """清空控制台"""
        self.output_area.clear()
