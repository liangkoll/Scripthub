import paramiko
import time
import threading
import re
from typing import Callable, Optional, Tuple
from modules.server_manager import ServerConfig
from modules.logger import log_debug


def check_script_needs_interaction(script_content: str) -> bool:
    """检测脚本是否需要交互模式
    
    通过搜索脚本中的交互式命令来判断：
    - read -p: bash 的 read 命令带 -p 参数，用于读取用户输入（带提示符）
    - read without pipe/heredoc: 独立的 read 命令，用于读取用户输入
    - select: bash 的 select 命令，用于创建菜单
    
    注意：while read 从管道/变量读取的情况不算交互
    
    Args:
        script_content: 脚本内容
        
    Returns:
        bool: 如果需要交互模式返回 True，否则返回 False
    """
    lines = script_content.split('\n')
    
    for i, line in enumerate(lines):
        # 跳过注释行
        stripped = line.strip()
        if stripped.startswith('#'):
            continue
        
        # 检查 select 命令（总是需要交互）
        if re.search(r'\bselect\b', line):
            return True
        
        # 检查 read 命令
        if re.search(r'\bread\b', line):
            # 情况1：read -p 参数（带提示符，肯定是用户输入）
            if re.search(r'\bread\s+-p\b', line):
                return True
            
            # 情况2：read 命令，但需要排除从管道/变量读取的情况
            # 排除 while read ... done <<< 或 while read ... done < 或 while read ... done |
            # 排除 cat ... | read
            # 排除 echo ... | read
            
            # 检查是否在 while 循环中从变量/管道读取
            is_while_read = False
            
            # 向上查找是否有 while ... read 的模式
            for j in range(max(0, i-5), i):
                prev_line = lines[j].strip()
                if re.search(r'\bwhile\b.*\bread\b', prev_line):
                    is_while_read = True
                    break
            
            # 检查当前行或下一行是否有 <<< 或 < 或 |
            has_heredoc_or_pipe = False
            if '<<<' in line or re.search(r'\bdone\s*[<|]', line):
                has_heredoc_or_pipe = True
            
            # 检查下一行是否有 <<< 或 < 或 |
            if i + 1 < len(lines):
                next_line = lines[i + 1]
                if '<<<' in next_line or re.search(r'\bdone\s*[<|]', next_line):
                    has_heredoc_or_pipe = True
            
            # 如果不是 while read 从变量读取，则是用户输入
            if not (is_while_read and has_heredoc_or_pipe):
                # 再检查是否有其他明确的非交互模式
                # 例如：read var <<< "$data" 或 read var < file
                if not re.search(r'\bread\b.*[<|]{2,}', line) and not re.search(r'\bread\b.*<\s+\w', line):
                    return True
    
    return False


class BufferedOutput:
    """输出缓冲器，减少回调频率"""
    def __init__(self, callback: Callable[[str], None], flush_interval: float = 0.05):
        self.callback = callback
        self.flush_interval = flush_interval
        self.buffer = []
        self.last_flush_time = 0
        self.buffer_size = 0
        self.max_buffer_size = 4096  # 最大缓冲 4KB
    
    def write(self, text: str):
        self.buffer.append(text)
        self.buffer_size += len(text)
        
        current_time = time.time()
        # 满足以下条件之一时刷新缓冲：
        # 1. 距离上次刷新超过时间间隔
        # 2. 缓冲区大小超过限制
        # 3. 文本包含换行符（确保行完整性）
        if (current_time - self.last_flush_time >= self.flush_interval or 
            self.buffer_size >= self.max_buffer_size or
            '\n' in text):
            self.flush()
    
    def flush(self):
        if self.buffer:
            combined = ''.join(self.buffer)
            self.callback(combined)
            self.buffer = []
            self.buffer_size = 0
            self.last_flush_time = time.time()


class SSHExecutor:
    def __init__(self, timeout: int = 30):
        self.timeout = timeout
        self._stop_flag = False
        self._input_queue = []
        self._input_lock = threading.Lock()
        self._input_event = threading.Event()

    def stop(self):
        self._stop_flag = True
        self._input_event.set()

    def reset_stop_flag(self):
        self._stop_flag = False
        self._input_queue = []
        self._input_event.clear()

    def submit_input(self, user_input: str):
        """提交用户输入到SSH会话"""
        with self._input_lock:
            self._input_queue.append(user_input)
        self._input_event.set()

    def _wait_for_input(self, timeout: float = 300.0) -> Optional[str]:
        """等待用户输入"""
        if self._input_event.wait(timeout=timeout):
            with self._input_lock:
                if self._input_queue:
                    return self._input_queue.pop(0)
        return None

    def execute_script(
        self,
        server: ServerConfig,
        script_content: str,
        output_callback: Callable[[str], None],
        is_shell_script: bool = True,
        interactive: bool = False
    ) -> Tuple[bool, str]:
        if self._stop_flag:
            return False, "用户取消执行"

        client = None
        try:
            client = paramiko.SSHClient()
            client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
            
            output_callback(f"[{server.ip}] 正在连接...\n")
            
            client.connect(
                hostname=server.ip,
                port=server.port,
                username=server.username,
                password=server.password,
                timeout=self.timeout,
                banner_timeout=self.timeout
            )

            output_callback(f"[{server.ip}] 连接成功\n")

            output_callback(f"[{server.ip}] 正在执行脚本...\n")

            if is_shell_script:
                script_content = f"set -e\n{script_content}"

            # 如果是非 root 用户，使用 sudo 执行脚本
            if server.username != "root":
                output_callback(f"[{server.ip}] 检测到非 root 用户 ({server.username})，使用 sudo 执行脚本...\n")
                return self._execute_with_sudo(
                    client, server, script_content, output_callback, interactive
                )
            else:
                if interactive:
                    return self._execute_interactive(
                        client, server, script_content, output_callback
                    )
                else:
                    return self._execute_non_interactive(
                        client, server, script_content, output_callback
                    )

        except paramiko.AuthenticationException:
            error_msg = f"\x1B[0m[{server.ip}] 认证失败：用户名或密码错误\n"
            output_callback(error_msg)
            return False, "认证失败"
        except paramiko.SSHException as e:
            error_msg = f"\x1B[0m[{server.ip}] SSH连接失败: {str(e)}\n"
            output_callback(error_msg)
            return False, f"SSH连接失败: {str(e)}"
        except Exception as e:
            error_msg = f"\x1B[0m[{server.ip}] 执行出错: {str(e)}\n"
            output_callback(error_msg)
            return False, str(e)
        finally:
            if client:
                client.close()

    def _execute_with_sudo(
        self, client, server, script_content, output_callback, interactive
    ) -> Tuple[bool, str]:
        """使用 sudo su 切换到 root 后执行脚本（非 root 用户）"""
        import uuid
        
        try:
            # 创建临时脚本文件
            temp_script = f"/tmp/sudo_script_{uuid.uuid4().hex[:8]}.sh"
            
            # 写入脚本到临时文件
            sftp = client.open_sftp()
            with sftp.file(temp_script, 'w') as f:
                f.write(script_content)
            sftp.chmod(temp_script, 0o755)
            sftp.close()
            
            # 使用 invoke_shell 创建交互式 shell 会话
            shell = client.invoke_shell(term='xterm', width=200, height=50)
            shell.settimeout(0.5)
            
            # 步骤1：执行 sudo su 切换到 root
            output_callback(f"[{server.ip}] 正在执行 sudo su 切换到 root...\n")
            shell.send('sudo su\n')
            
            # 等待密码提示
            buffer = ""
            password_entered = False
            timeout = 0
            max_timeout = 50  # 最多等待 10 秒
            
            while timeout < max_timeout and not password_entered:
                if shell.recv_ready():
                    data = shell.recv(4096).decode('utf-8', errors='ignore')
                    if data:
                        buffer += data
                        output_callback(f"[{server.ip}] {data}")
                        
                        # 检测密码提示
                        if "password" in buffer.lower() or "密码" in buffer:
                            # 发送密码
                            shell.send(server.password + "\n")
                            output_callback(f"[{server.ip}] 已自动输入密码，正在切换...\n")
                            password_entered = True
                            break
                else:
                    time.sleep(0.2)
                    timeout += 1
            
            if not password_entered:
                output_callback(f"[{server.ip}] 未检测到密码提示，切换到交互模式...\n")
                # 切换到交互模式，让用户手动输入密码
                return self._wait_for_manual_password(
                    shell, server, temp_script, output_callback
                )
            
            # 等待切换结果
            time.sleep(1.0)
            while shell.recv_ready():
                data = shell.recv(4096).decode('utf-8', errors='ignore')
                if data:
                    buffer += data
                    output_callback(f"[{server.ip}] {data}")
            
            # 检查是否切换成功
            if "# " in buffer[-50:] or buffer.strip().endswith("#"):
                # 切换成功，继续执行脚本
                output_callback(f"[{server.ip}] 已切换到 root 用户，开始执行脚本...\n")
                return self._execute_script_in_shell(
                    shell, server, temp_script, output_callback
                )
            else:
                # 密码错误，切换到交互模式
                output_callback(f"[{server.ip}] 自动输入的密码可能错误，切换到交互模式...\n")
                return self._wait_for_manual_password(
                    shell, server, temp_script, output_callback
                )
                
        except Exception as e:
            output_callback(f"[{server.ip}] 执行出错: {str(e)}\n")
            return False, str(e)

    def _wait_for_manual_password(
        self, shell, server, temp_script, output_callback
    ) -> Tuple[bool, str]:
        """等待用户手动输入密码（交互模式）"""
        buffer = ""
        password_entered = False
        timeout = 0
        max_timeout = 1500  # 最多等待 5 分钟
        
        output_callback(f"[{server.ip}] 请在交互界面输入 sudo 密码...\n")
        
        while timeout < max_timeout:
            # 检查是否有 shell 输出
            if shell.recv_ready():
                data = shell.recv(4096).decode('utf-8', errors='ignore')
                if data:
                    buffer += data
                    output_callback(f"[{server.ip}] {data}")
                    timeout = 0  # 重置超时计数器
            
            # 检查是否有用户输入
            user_input = self._check_input()
            if user_input is not None:
                shell.send(user_input + "\n")
                output_callback(f"[{server.ip}] 已输入密码，正在切换...\n")
                password_entered = True
                break
            
            time.sleep(0.2)
            timeout += 1
        
        if not password_entered:
            output_callback(f"[{server.ip}] 等待密码输入超时\n")
            return False, "等待密码输入超时"
        
        # 等待切换结果
        time.sleep(1.0)
        while shell.recv_ready():
            data = shell.recv(4096).decode('utf-8', errors='ignore')
            if data:
                buffer += data
                output_callback(f"[{server.ip}] {data}")
        
        # 检查是否切换成功
        if "# " in buffer[-50:] or buffer.strip().endswith("#"):
            output_callback(f"[{server.ip}] 已切换到 root 用户，关闭交互模式，开始执行脚本...\n")
            # 切换成功，执行脚本
            return self._execute_script_in_shell(
                shell, server, temp_script, output_callback
            )
        else:
            output_callback(f"[{server.ip}] 密码错误，请重新尝试...\n")
            return False, "密码错误"

    def _execute_script_in_shell(
        self, shell, server, temp_script, output_callback
    ) -> Tuple[bool, str]:
        """在 shell 中执行脚本"""
        # 执行脚本
        shell.send(f'bash {temp_script}\n')
        
        script_completed = False
        idle_count = 0
        max_idle = 600  # 120秒无输出则超时
        waiting_for_input = False
        buffer = ""
        shell_output = ""
        
        while not self._stop_flag:
            has_output = False
            
            # 检查是否有 shell 输出
            try:
                if shell.recv_ready():
                    data = shell.recv(4096).decode('utf-8', errors='ignore')
                    if data:
                        output_callback(f"[{server.ip}] {data}")
                        buffer += data
                        shell_output += data
                        has_output = True
                        idle_count = 0
                        
                        # 优先检测完成标记（在检测输入提示符之前）
                        if 'SCRIPT_EXECUTION_COMPLETED' in buffer:
                            log_debug(f"[{server.ip}] 检测到脚本完成标记，buffer长度: {len(buffer)}")
                            script_completed = True
                            break
                        
                        # 检测是否需要用户输入（检查常见的提示符）
                        if not waiting_for_input:
                            prompt_patterns = [
                                "(yes/no)",
                                "(y/n)",
                                "yes/no",
                                "y/n",
                                "请输入",
                                "请再次输入",
                                "确认",
                                "Continue",
                                "proceed",
                                "[Y/n]",
                                "[y/N]",
                                "按回车键继续",
                                "press enter",
                                "press return",
                                "password for user",
                                "enter password",
                                "please enter your password"
                            ]
                            for pattern in prompt_patterns:
                                if pattern.lower() in buffer.lower():
                                    waiting_for_input = True
                                    break
                        
                        # 清空缓冲区（保留最后2000字符）
                        if len(buffer) > 4000:
                            buffer = buffer[-2000:]
            except Exception as e:
                pass
            
            # 检查是否有用户输入
            if waiting_for_input:
                user_input = self._check_input()
                if user_input is not None:
                    # 发送输入到 shell（包含回车）
                    shell.send(user_input + "\n")
                    waiting_for_input = False
                    # 不清空 buffer，保留完成标记检测
                    idle_count = 0
            
            # 检查脚本是否执行完成（通过检测 shell 提示符）
            if not waiting_for_input and has_output:
                # 检查是否回到 shell 提示符
                if "# " in buffer[-100:] or buffer.strip().endswith("#"):
                    # 等待一小段时间确认没有更多输出
                    time.sleep(1.0)
                    if not shell.recv_ready():
                        script_completed = True
                        break
            
            # 检查空闲时间
            if not has_output:
                idle_count += 1
                time.sleep(0.2)
                
                if idle_count > max_idle and not script_completed:
                    output_callback(f"[{server.ip}] 脚本执行超时，强制退出\n")
                    break
        
        # 清理临时文件
        try:
            sftp = shell.get_transport().open_sftp_client()
            sftp.remove(temp_script)
            sftp.close()
        except:
            pass
        
        if script_completed:
            output_callback(f"\x1B[0m[{server.ip}] 执行成功\n")
            return True, "执行成功"
        else:
            output_callback(f"\x1B[0m[{server.ip}] 执行可能未完成\n")
            return False, "执行可能未完成"

    def _execute_non_interactive(
        self, client, server, script_content, output_callback
    ) -> Tuple[bool, str]:
        """非交互式执行"""
        # 如果有 root shell，使用它来执行脚本
        if hasattr(self, '_root_shell') and self._root_shell:
            return self._execute_in_root_shell(
                self._root_shell, server, script_content, output_callback
            )
        
        # 否则使用普通方式执行
        stdin, stdout, stderr = client.exec_command(script_content, get_pty=True)
        
        stdout_buffer = BufferedOutput(output_callback)
        stderr_buffer = BufferedOutput(output_callback)

        while not stdout.channel.exit_status_ready():
            if self._stop_flag:
                client.close()
                return False, "用户取消执行"

            if stdout.channel.recv_ready():
                output_line = stdout.channel.recv(4096).decode('utf-8', errors='ignore')
                if output_line:
                    stdout_buffer.write(f"[{server.ip}] {output_line}")

            if stderr.channel.recv_stderr_ready():
                error_line = stderr.channel.recv_stderr(4096).decode('utf-8', errors='ignore')
                if error_line:
                    stderr_buffer.write(f"[{server.ip}] ERROR: {error_line}")

            time.sleep(0.05)
        
        stdout_buffer.flush()
        stderr_buffer.flush()

        exit_status = stdout.channel.exit_status
        remaining_stdout = stdout.read().decode('utf-8', errors='ignore')
        remaining_stderr = stderr.read().decode('utf-8', errors='ignore')

        if remaining_stdout:
            output_callback(f"[{server.ip}] {remaining_stdout}")
        if remaining_stderr:
            output_callback(f"[{server.ip}] ERROR: {remaining_stderr}")

        if exit_status == 0:
            output_callback(f"\x1B[0m[{server.ip}] 执行成功\n")
            return True, "执行成功"
        else:
            output_callback(f"\x1B[0m[{server.ip}] 执行失败，退出码: {exit_status}\n")
            return False, f"执行失败，退出码: {exit_status}"

    def _execute_in_root_shell(
        self, shell, server, script_content, output_callback
    ) -> Tuple[bool, str]:
        """在 root shell 中执行脚本"""
        import uuid
        temp_script = f"/tmp/root_script_{uuid.uuid4().hex[:8]}.sh"
        
        try:
            # 写入脚本到临时文件
            sftp = shell.get_transport().open_sftp_client()
            with sftp.file(temp_script, 'w') as f:
                f.write(script_content)
            sftp.chmod(temp_script, 0o755)
            sftp.close()
            
            # 在 root shell 中执行脚本
            shell.send(f'bash {temp_script}\n')
            
            script_completed = False
            idle_count = 0
            max_idle = 600  # 120秒无输出则超时
            buffer = ""
            shell_output = ""
            
            while not self._stop_flag:
                has_output = False
                
                try:
                    if shell.recv_ready():
                        data = shell.recv(4096).decode('utf-8', errors='ignore')
                        if data:
                            output_callback(f"[{server.ip}] {data}")
                            buffer += data
                            shell_output += data
                            has_output = True
                            idle_count = 0
                    else:
                        idle_count += 1
                        time.sleep(0.2)
                        
                        if idle_count > max_idle and not script_completed:
                            output_callback(f"[{server.ip}] 脚本执行超时，强制退出\n")
                            break
                        
                        if not has_output and idle_count > 5:
                            # 检查是否执行完成（等待提示符出现）
                            if "# " in buffer[-20:] or buffer.strip().endswith("#"):
                                if not script_completed:
                                    script_completed = True
                                    idle_count = 0
                                    # 等待一下确保所有输出都已接收
                                    time.sleep(0.5)
                                    break
                
                except Exception as e:
                    output_callback(f"[{server.ip}] 读取输出时出错: {str(e)}\n")
                    break
            
            # 清理临时文件
            try:
                sftp = shell.get_transport().open_sftp_client()
                sftp.remove(temp_script)
                sftp.close()
            except:
                pass
            
            if script_completed:
                output_callback(f"\x1B[0m[{server.ip}] 执行成功\n")
                return True, "执行成功"
            else:
                output_callback(f"\x1B[0m[{server.ip}] 执行可能未完成\n")
                return False, "执行可能未完成"
                
        except Exception as e:
            output_callback(f"[{server.ip}] 执行出错: {str(e)}\n")
            return False, str(e)

    def _execute_interactive(
        self, client, server, script_content, output_callback
    ) -> Tuple[bool, str]:
        """交互式执行 - 使用 invoke_shell 创建真正的交互式终端"""
        import uuid
        # 创建临时脚本文件
        temp_script = f"/tmp/interactive_script_{uuid.uuid4().hex[:8]}.sh"
        
        try:
            # 写入脚本到临时文件
            sftp = client.open_sftp()
            with sftp.file(temp_script, 'w') as f:
                f.write(script_content)
            sftp.chmod(temp_script, 0o755)
            sftp.close()
            
            output_callback(f"[{server.ip}] 已进入交互模式\n")
            
            # 使用 invoke_shell 创建交互式 shell 会话
            shell = client.invoke_shell(term='xterm', width=200, height=50)
            shell.settimeout(0.5)
            
            #output_callback(f"[{server.ip}] [DEBUG] Shell 会话已创建\n")
            
            # 发送执行脚本的命令
            shell.send(f'bash {temp_script}\n')
            #output_callback(f"[{server.ip}] [DEBUG] 已发送执行命令: bash {temp_script}\n")
            
            script_completed = False
            idle_count = 0
            max_idle = 600  # 120秒无输出则超时
            waiting_for_input = False
            buffer = ""
            shell_output = ""
            
            while not self._stop_flag:
                has_output = False
                
                # 检查是否有 shell 输出
                try:
                    if shell.recv_ready():
                        data = shell.recv(4096).decode('utf-8', errors='ignore')
                        if data:
                            output_callback(f"[{server.ip}] {data}")
                            buffer += data
                            shell_output += data
                            has_output = True
                            idle_count = 0
                            
                            # 优先检测完成标记
                            if 'SCRIPT_EXECUTION_COMPLETED' in buffer:
                                log_debug(f"[{server.ip}] 检测到脚本完成标记")
                                script_completed = True
                                break
                            
                            # 检测是否需要用户输入
                            if not waiting_for_input:
                                prompt_patterns = [
                                    "(yes/no)",
                                    "(y/n)",
                                    "yes/no",
                                    "y/n",
                                    "请输入",
                                    "请再次输入",
                                    "确认",
                                    "Continue",
                                    "proceed",
                                    "[Y/n]",
                                    "[y/N]",
                                    "按回车键继续",
                                    "press enter",
                                    "press return",
                                    "password for user",
                                    "enter password",
                                    "please enter your password"
                                ]
                                for pattern in prompt_patterns:
                                    if pattern.lower() in buffer.lower():
                                        waiting_for_input = True
                                        break
                            
                            # 保留最后4000字符，包含完成标记时不截断
                            if len(buffer) > 8000 and 'SCRIPT_EXECUTION_COMPLETED' not in buffer:
                                buffer = buffer[-4000:]
                except Exception as e:
                    pass
                
                # 检查是否有用户输入
                if waiting_for_input:
                    user_input = self._check_input()
                    if user_input is not None:
                        shell.send(user_input + "\n")
                        waiting_for_input = False
                        idle_count = 0
                
                # 检查是否回到 shell 提示符（脚本执行完成）
                if not waiting_for_input and has_output:
                    if "# " in buffer[-200:] or buffer.strip().endswith("#") or \
                       "$ " in buffer[-200:] or buffer.strip().endswith("$"):
                        time.sleep(1.0)
                        if not shell.recv_ready():
                            time.sleep(0.5)
                            if not shell.recv_ready():
                                script_completed = True
                                break
                
                # 如果没有输出，检查是否长时间无响应
                if not has_output:
                    idle_count += 1
                    if idle_count > max_idle:
                        output_callback(f"[{server.ip}] 脚本执行超时，自动退出\n")
                        break
                    time.sleep(0.2)
                else:
                    time.sleep(0.05)
            
            # 读取剩余输出
            try:
                while shell.recv_ready():
                    data = shell.recv(4096).decode('utf-8', errors='ignore')
                    if data:
                        output_callback(f"[{server.ip}] {data}")
            except:
                pass
            
            shell.close()
            
            # 清理临时文件
            try:
                sftp = client.open_sftp()
                sftp.remove(temp_script)
                sftp.close()
            except:
                pass
            
            # 检查退出状态
            if script_completed:
                # 通过执行 echo $? 获取退出状态
                try:
                    stdin, stdout, stderr = client.exec_command("echo $?")
                    exit_status = int(stdout.read().decode().strip())
                    if exit_status == 0:
                        output_callback(f"\x1B[0m[{server.ip}] 执行成功\n")
                        return True, "执行成功"
                    else:
                        output_callback(f"\x1B[0m[{server.ip}] 执行失败，退出码: {exit_status}\n")
                        return False, f"执行失败，退出码: {exit_status}"
                except:
                    output_callback(f"\x1B[0m[{server.ip}] 执行完成\n")
                    return True, "执行完成"
            else:
                return False, "用户取消执行"
        except Exception as e:
            # 清理临时文件
            try:
                sftp = client.open_sftp()
                sftp.remove(temp_script)
                sftp.close()
            except:
                pass
            output_callback(f"\x1B[0m[{server.ip}] 执行出错: {str(e)}\n")
            return False, str(e)
    
    def _check_input(self) -> Optional[str]:
        """非阻塞检查用户输入"""
        with self._input_lock:
            if self._input_queue:
                return self._input_queue.pop(0)
        return None

    def execute_command(
        self,
        server: ServerConfig,
        command: str,
        output_callback: Callable[[str], None]
    ) -> Tuple[bool, str]:
        if self._stop_flag:
            return False, "用户取消执行"

        client = None
        try:
            client = paramiko.SSHClient()
            client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
            
            output_callback(f"[{server.ip}] 正在连接...")
            
            client.connect(
                hostname=server.ip,
                port=server.port,
                username=server.username,
                password=server.password,
                timeout=self.timeout,
                banner_timeout=self.timeout
            )

            output_callback(f"[{server.ip}] 连接成功，正在执行命令: {command}")

            stdin, stdout, stderr = client.exec_command(command, get_pty=True)

            while not stdout.channel.exit_status_ready():
                if self._stop_flag:
                    client.close()
                    return False, "用户取消执行"

                if stdout.channel.recv_ready():
                    output_line = stdout.channel.recv(1024).decode('utf-8', errors='ignore')
                    if output_line:
                        # 保留原始输出，包括ANSI转义序列
                        lines = output_line.split('\n')
                        for line in lines:
                            if line:
                                output_callback(f"[{server.ip}] {line}\n")

                if stderr.channel.recv_stderr_ready():
                    error_line = stderr.channel.recv_stderr(1024).decode('utf-8', errors='ignore')
                    if error_line:
                        # 保留原始错误输出，包括ANSI转义序列
                        lines = error_line.split('\n')
                        for line in lines:
                            if line:
                                output_callback(f"[{server.ip}] ERROR: {line}\n")

                time.sleep(0.1)

            exit_status = stdout.channel.exit_status
            remaining_stdout = stdout.read().decode('utf-8', errors='ignore')
            remaining_stderr = stderr.read().decode('utf-8', errors='ignore')

            if remaining_stdout:
                # 保留原始剩余输出，包括ANSI转义序列
                lines = remaining_stdout.split('\n')
                for line in lines:
                    if line:
                        output_callback(f"[{server.ip}] {line}\n")
            if remaining_stderr:
                # 保留原始剩余错误输出，包括ANSI转义序列
                lines = remaining_stderr.split('\n')
                for line in lines:
                    if line:
                        output_callback(f"[{server.ip}] ERROR: {line}\n")

            if exit_status == 0:
                output_callback(f"[{server.ip}] 命令执行成功")
                return True, "执行成功"
            else:
                output_callback(f"[{server.ip}] 命令执行失败，退出码: {exit_status}")
                return False, f"执行失败，退出码: {exit_status}"

        except paramiko.AuthenticationException:
            error_msg = f"[{server.ip}] 认证失败：用户名或密码错误"
            output_callback(error_msg)
            return False, "认证失败"
        except paramiko.SSHException as e:
            error_msg = f"[{server.ip}] SSH连接失败: {str(e)}"
            output_callback(error_msg)
            return False, f"SSH连接失败: {str(e)}"
        except Exception as e:
            error_msg = f"[{server.ip}] 执行出错: {str(e)}"
            output_callback(error_msg)
            return False, str(e)
        finally:
            if client:
                client.close()

    def test_connection(self, server: ServerConfig) -> Tuple[bool, str]:
        client = None
        try:
            client = paramiko.SSHClient()
            client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
            
            client.connect(
                hostname=server.ip,
                port=server.port,
                username=server.username,
                password=server.password,
                timeout=10,
                banner_timeout=10
            )
            
            stdin, stdout, stderr = client.exec_command('echo "connection test"')
            output = stdout.read().decode('utf-8').strip()
            
            if "connection test" in output:
                return True, "连接成功"
            else:
                return False, "连接测试失败"
                
        except paramiko.AuthenticationException:
            return False, "认证失败：用户名或密码错误"
        except paramiko.SSHException as e:
            return False, f"SSH连接失败: {str(e)}"
        except Exception as e:
            return False, str(e)
        finally:
            if client:
                client.close()