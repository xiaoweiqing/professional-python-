#!/bin/bash

# 直接定义收件箱的完整路径
INBOX_DIR="/home/quasimodo/.ai_assistant_ipc/inbox"

# 创建一个唯一的文件名
FILENAME="resume_$(date +%s)_$RANDOM.txt"

# 把剪贴板的文本内容存到收件箱里
xclip -o > "$INBOX_DIR/$FILENAME"
