import os
from typing import List, Dict, Optional
from dataclasses import dataclass


@dataclass
class ScriptInfo:
    name: str
    display_name: str
    path: str
    content: str
    file_type: str

    def __str__(self):
        return self.display_name


class ScriptManager:
    SUPPORTED_EXTENSIONS = {'.sh', '.py', '.bash', '.pl', '.rb'}

    def __init__(self, script_dir: str = "scripts", config_file: str = "script_function.conf"):
        self.script_dir = script_dir
        self.config_file = config_file
        self.scripts: List[ScriptInfo] = []
        self._ensure_script_dir()
        self.script_display_names = self._load_script_config()
        self.load_scripts()

    def _load_script_config(self) -> Dict[str, str]:
        """加载脚本配置文件，获取脚本的显示名称"""
        display_names = {}
        if os.path.exists(self.config_file):
            try:
                with open(self.config_file, 'r', encoding='utf-8') as f:
                    for line in f:
                        line = line.strip()
                        if line and not line.startswith('#'):
                            parts = line.split('=')
                            if len(parts) >= 2:
                                script_name = parts[0].strip()
                                display_name = '='.join(parts[1:]).strip()
                                display_names[script_name] = display_name
            except Exception as e:
                print(f"加载脚本配置文件失败: {e}")
        return display_names

    def _ensure_script_dir(self):
        if not os.path.exists(self.script_dir):
            os.makedirs(self.script_dir)

    def load_scripts(self):
        self.scripts.clear()
        try:
            for filename in os.listdir(self.script_dir):
                file_path = os.path.join(self.script_dir, filename)
                
                if os.path.isfile(file_path):
                    _, ext = os.path.splitext(filename)
                    
                    if ext.lower() in self.SUPPORTED_EXTENSIONS:
                        try:
                            with open(file_path, 'r', encoding='utf-8') as f:
                                content = f.read()
                            
                            # 获取显示名称，如果配置文件中有则使用，否则使用原文件名
                            display_name = self.script_display_names.get(filename, filename)
                            
                            script_info = ScriptInfo(
                                name=filename,
                                display_name=display_name,
                                path=file_path,
                                content=content,
                                file_type=ext[1:]
                            )
                            self.scripts.append(script_info)
                        except Exception as e:
                            print(f"读取脚本 {filename} 失败: {e}")
        except Exception as e:
            print(f"加载脚本目录失败: {e}")

    def get_script_names(self) -> List[str]:
        return [script.display_name for script in self.scripts]

    def get_script_by_name(self, name: str) -> Optional[ScriptInfo]:
        for script in self.scripts:
            if script.name == name or script.display_name == name:
                return script
        return None

    def get_script_by_index(self, index: int) -> Optional[ScriptInfo]:
        if 0 <= index < len(self.scripts):
            return self.scripts[index]
        return None

    def get_all_scripts(self) -> List[ScriptInfo]:
        return self.scripts.copy()

    def create_script(self, name: str, content: str = "") -> bool:
        try:
            file_path = os.path.join(self.script_dir, name)
            
            if not os.path.splitext(name)[1].lower() in self.SUPPORTED_EXTENSIONS:
                name += '.sh'
                file_path = os.path.join(self.script_dir, name)
            
            with open(file_path, 'w', encoding='utf-8') as f:
                f.write(content)
            
            self.load_scripts()
            return True
        except Exception as e:
            print(f"创建脚本失败: {e}")
            return False

    def update_script(self, name: str, content: str) -> bool:
        script = self.get_script_by_name(name)
        if not script:
            return False
        
        try:
            with open(script.path, 'w', encoding='utf-8') as f:
                f.write(content)
            
            script.content = content
            return True
        except Exception as e:
            print(f"更新脚本失败: {e}")
            return False

    def delete_script(self, name: str) -> bool:
        script = self.get_script_by_name(name)
        if not script:
            return False
        
        try:
            os.remove(script.path)
            self.load_scripts()
            return True
        except Exception as e:
            print(f"删除脚本失败: {e}")
            return False

    def import_script(self, source_path: str) -> bool:
        try:
            if not os.path.exists(source_path):
                return False
            
            filename = os.path.basename(source_path)
            dest_path = os.path.join(self.script_dir, filename)
            
            with open(source_path, 'r', encoding='utf-8') as src:
                content = src.read()
            
            with open(dest_path, 'w', encoding='utf-8') as dst:
                dst.write(content)
            
            self.load_scripts()
            return True
        except Exception as e:
            print(f"导入脚本失败: {e}")
            return False

    def export_script(self, name: str, dest_path: str) -> bool:
        script = self.get_script_by_name(name)
        if not script:
            return False
        
        try:
            with open(dest_path, 'w', encoding='utf-8') as f:
                f.write(script.content)
            return True
        except Exception as e:
            print(f"导出脚本失败: {e}")
            return False

    def refresh(self):
        self.script_display_names = self._load_script_config()
        self.load_scripts()