import json
import os
from typing import List, Dict, Optional


class ServerConfig:
    def __init__(self, ip: str, port: int, username: str, password: str):
        self.ip = ip
        self.port = port
        self.username = username
        self.password = password

    def to_dict(self) -> Dict:
        return {
            'ip': self.ip,
            'port': self.port,
            'username': self.username,
            'password': self.password
        }

    @staticmethod
    def from_dict(data: Dict) -> 'ServerConfig':
        return ServerConfig(
            ip=data['ip'],
            port=data['port'],
            username=data['username'],
            password=data['password']
        )

    def __str__(self):
        return f"{self.ip}:{self.port} ({self.username})"

    def __repr__(self):
        return f"ServerConfig(ip={self.ip}, port={self.port}, username={self.username})"


class ServerManager:
    def __init__(self, config_file: str = "config/servers.json"):
        self.config_file = config_file
        self.servers: List[ServerConfig] = []
        self._ensure_config_dir()
        self.load_servers()

    def _ensure_config_dir(self):
        config_dir = os.path.dirname(self.config_file)
        if config_dir and not os.path.exists(config_dir):
            os.makedirs(config_dir)

    def add_server(self, server: ServerConfig) -> bool:
        if self._server_exists(server):
            return False
        self.servers.append(server)
        self.save_servers()
        return True

    def _server_exists(self, server: ServerConfig) -> bool:
        return any(s.ip == server.ip and s.port == server.port for s in self.servers)

    def remove_server(self, index: int) -> bool:
        if 0 <= index < len(self.servers):
            self.servers.pop(index)
            self.save_servers()
            return True
        return False

    def update_server(self, index: int, server: ServerConfig) -> bool:
        if 0 <= index < len(self.servers):
            self.servers[index] = server
            self.save_servers()
            return True
        return False

    def get_server(self, index: int) -> Optional[ServerConfig]:
        if 0 <= index < len(self.servers):
            return self.servers[index]
        return None

    def get_all_servers(self) -> List[ServerConfig]:
        return self.servers.copy()

    def clear_servers(self):
        self.servers.clear()
        self.save_servers()

    def save_servers(self):
        data = [server.to_dict() for server in self.servers]
        with open(self.config_file, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2, ensure_ascii=False)

    def load_servers(self):
        if os.path.exists(self.config_file):
            try:
                with open(self.config_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    self.servers = [ServerConfig.from_dict(item) for item in data]
            except Exception as e:
                print(f"加载服务器配置失败: {e}")
                self.servers = []

    def import_from_file(self, file_path: str) -> int:
        imported_count = 0
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                for line in f:
                    line = line.strip()
                    if not line or line.startswith('#'):
                        continue
                    
                    parts = line.split(':')
                    if len(parts) >= 4:
                        ip = parts[0].strip()
                        port = int(parts[1].strip())
                        username = parts[2].strip()
                        password = parts[3].strip()
                        
                        server = ServerConfig(ip, port, username, password)
                        if self.add_server(server):
                            imported_count += 1
        except Exception as e:
            print(f"导入服务器列表失败: {e}")
        
        return imported_count

    def export_to_file(self, file_path: str) -> bool:
        try:
            with open(file_path, 'w', encoding='utf-8') as f:
                for server in self.servers:
                    f.write(f"{server.ip}:{server.port}:{server.username}:{server.password}\n")
            return True
        except Exception as e:
            print(f"导出服务器列表失败: {e}")
            return False