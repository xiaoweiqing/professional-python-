#!/bin/bash

# ==========================================================
#      AI 超级助理 - 自动化启动器 (V5.1 修复增强版)
# ==========================================================

# --- 用户配置 ---
# 使用 $HOME 变量代替 ~, 这是在脚本中最稳妥的写法
CHROMA_DB_PATH="$HOME/桌面/chroma_db"
# 如果您的“桌面”是英文，请用下面这行
# CHROMA_DB_PATH="$HOME/Desktop/chroma_db"

# Python主程序的文件名
PYTHON_SCRIPT_NAME="66.py"


# --- 脚本主体 (请勿修改以下内容) ---
clear
echo "========================================================"
echo "         AI 超级助理 (本地模型版) - 自动化启动..."
echo "========================================================"
echo ""

# --- 步骤 0: 设置一个“安全网”，确保脚本退出时总能清理后台进程 ---
# trap 命令会在脚本接收到退出信号(EXIT)时，自动执行引号内的命令
trap "echo '[自动清理] 脚本退出，正在关闭后台ChromaDB服务器...' && kill \${CHROMA_PID} > /dev/null 2>&1" EXIT

# --- 步骤 1: 自动启动 ChromaDB 服务器 ---
echo "[1/3] 正在后台启动 ChromaDB 服务器..."
echo "      > 数据库路径: ${CHROMA_DB_PATH}"

# 确保数据库目录存在
mkdir -p ${CHROMA_DB_PATH}

# 启动服务器，并将日志输出到文件
nohup chroma run --path ${CHROMA_DB_PATH} > chroma_server.log 2>&1 &
CHROMA_PID=$! # 获取后台进程的ID

# 等待几秒，并检查服务器是否真的启动成功
sleep 4
if ! kill -0 ${CHROMA_PID} > /dev/null 2>&1; then
    echo "      > ❌ 严重错误：ChromaDB 服务器启动失败！"
    echo "      > 请检查日志文件: chroma_server.log"
    read -p "按任意键退出..."
    exit 1
fi
echo "      > ✅ ChromaDB 服务器已在后台成功启动 (进程ID: ${CHROMA_PID})"
echo ""

# --- 步骤 2: 设置网络代理 ---
echo "[2/3] 正在设置网络代理 (仅对本次运行有效)..."
export http_proxy="http://127.0.0.1:2080"
export https_proxy="http://127.0.0.1:2080"
export all_proxy="socks5://127.0.0.1:2080"
echo "      > ✅ 网络代理已设置。"
echo ""

# --- 步骤 3: 启动 Python 主程序 ---
echo "[3/3] 正在启动 Python 主程序 (${PYTHON_SCRIPT_NAME})..."
echo "-------------------------- [ 程序日志开始 ] --------------------------"
echo ""

python3 ${PYTHON_SCRIPT_NAME}

# --- 脚本结束后的清理工作 ---
# 当Python程序结束后，脚本会继续往下走
# trap机制会在这里自动触发，关闭ChromaDB服务器

echo ""
echo "-------------------------- [ 程序日志结束 ] --------------------------"
echo ""
echo "========================================================"
echo "            主程序已关闭，正在进行自动清理..."
echo "========================================================"
sleep 2

# 手动移除 trap，因为我们已经走到了脚本的末尾
trap - EXIT

read -p "所有任务已完成，按任意键退出此启动器窗口..."