@echo off

echo 正在安装必要的依赖...
pip install pyinstaller

echo 开始打包程序...
pyinstaller main.spec

echo 打包完成！
echo 可执行文件位于 dist\通用服务器脚本执行工具 目录中

pause