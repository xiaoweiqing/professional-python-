#!/bin/bash

# 同样，直接定义收件箱的完整路径
INBOX_DIR="/home/quasimodo/.ai_assistant_ipc/inbox"

# 创建一个唯一的文件名
FILENAME="resume_$(date +%s)_$RANDOM.png"

# 把剪贴板的图片内容存到收件箱里
xclip -selection clipboard -t image/png -o > "$INBOX_DIR/$FILENAME"
