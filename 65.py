# ==============================================================================
#      AI Ecosystem Core v14.1 - 统一指挥中心 (无截图精简版)
# ==============================================================================
# 版本说明:
# - 【【【 无截图精简版 】】】
#   - 彻底移除了 mss, PIL, tkinter 依赖及所有截图相关功能，以解决在特定Linux环境下
#     因图形兼容性问题导致的窗口闪烁/抖动。
# - 【【【 热键修改 】】】
#   - 切换“剪贴板自动监控”的热键已从 'Alt+1' 修改为 'Ctrl+Alt+3'。
# ==============================================================================


import pyperclip
import time
import google.generativeai as genai
from plyer import notification
import sys
import keyboard
import threading
import os
import re
import logging
import json
import notion_client
from googleapiclient.discovery import build
from datetime import datetime, timezone, timedelta
import chromadb
from chromadb.config import Settings
import queue
import random
from concurrent.futures import ThreadPoolExecutor

# --- 0. 【【【 用户配置区 - v13.0 统一版 】】】 ---
# 请将您所有核心数据库的“钥匙”和“地址”填入此处

# 1. 您的 Google AI API Key
API_KEY = "AIzaSyCNWHOWu4PdJkUsTrjVvP_pwa95AkLiSV0"
# 2. 您的 Notion Internal Integration Token
NOTION_TOKEN = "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"

# --- 核心数据库ID ---
# 3. 您的“核心大脑”/“AI作战室”数据库ID
CORE_BRAIN_DATABASE_ID = "22d584b1cda38050b104dc4006d90331"
# 4. 您的“AI互动日志”数据库ID
TOOLBOX_LOG_DATABASE_ID = "22d584b1cda3809a806bf8596b1ab96d"
# 5. 您的“AI候选人分析中心”数据库ID
CANDIDATE_DB_ID = "22a584b1cda3802dbb5dd8e1aba9a967"
# 6. 您的“每日复盘”数据库ID
DAILY_REVIEW_DATABASE_ID = "225584b1cda380ad9c90d5932bbdcfdc"
# 7. 您的“AI训练中心”数据库ID
TRAINING_HUB_DATABASE_ID = "231584b1cda380a1927be2ab6f22cf33"
# 8. 【新增】您的“灵感剪藏箱” (Inbox) 数据库ID
INBOX_DATABASE_ID = "231584b1cda380f795fce27c31fdc9c2"

# ==============================================================================
#      ⬇⬇⬇ 【【【 新增配置：招聘工作流数据库 】】】 ⬇⬇⬇
# ==============================================================================
# 9. 您的“职位描述库” (JD Hub) 数据库ID
JD_HUB_DATABASE_ID = "23a584b1cda380ed8d7bceb856c6dc0c"
# 10. 您的“候选人信息中心” (Profile Hub) 数据库ID (从简历分析器脚本中获取)
CANDIDATE_PROFILE_HUB_DB_ID = "238584b1cda380888c78ee2ca403cd72"
#      ⬇⬇⬇ 【【【 新增配置：Google Search API v15.0 】】】 ⬇⬇⬇
# ==============================================================================
# 11. 您的 Google Custom Search API Key (从 Google Cloud Console 获取)
GOOGLE_SEARCH_API_KEY = "AIzaSyD1kzqahyVVU4u_SWmMVOpVF-gRqnipZeA"
# 12. 您的 Programmable Search Engine ID (CX) (从 Programmable Search Engine 网站获取)
GOOGLE_SEARCH_CX = "e283f07269b0e4311"


# ==============================================================================
#                  ⬇⬇⬇ 【【【 ChromaDB 升级模块 (分布式修改) 】】】 ⬇⬇⬇
# ==============================================================================
try:
    print(">> [ChromaDB] 正在连接到后台向量数据库服务器...")
    CHROMA_CLIENT = chromadb.HttpClient(host="localhost", port=8000, settings=Settings(anonymized_telemetry=False))
    KNOWLEDGE_COLLECTION = CHROMA_CLIENT.get_or_create_collection(name="ai_ecosystem_core")
    print(f"✅ [ChromaDB] 成功连接服务器！知识库中现有 {KNOWLEDGE_COLLECTION.count()} 条记录。")
    IS_CHROMA_DB_AVAILABLE = True
except Exception as e:
    print(f"❌ [ChromaDB] 严重错误：无法连接到后台向量服务器: {e}")
    print("   -> 请确保您已在另一个终端中运行 'chroma run --path chroma_db' 命令！")
    CHROMA_CLIENT = None
    KNOWLEDGE_COLLECTION = None
    IS_CHROMA_DB_AVAILABLE = False
# ==============================================================================

# --- 【【【 Notion属性名精准配置区 - 全生态版 】】】 ---
RELATION_BRAIN_PROPERTY_NAME = "🧠 智能关联"
RELATION_LOG_PROPERTY_NAME = "💬 相关日志"
RELATION_CANDIDATE_PROPERTY_NAME = "👤 相关候选人"
RELATION_REVIEW_PROPERTY_NAME = "📈 相关复盘"
RELATION_TRAINING_PROPERTY_NAME = "⚙️ 相关训练"
RELATION_LINK_BRAIN = "源链接-作战室"
RELATION_LINK_LOG = "源链接-互动日志"
RELATION_LINK_CANDIDATE = "源链接-候选人中心"
RELATION_LINK_REVIEW = "源链接-每日复盘"


# --- 1. 全局状态与控制 ---
logging.getLogger('keyboard').setLevel(logging.CRITICAL)

class AppController:
    def __init__(self):
        self.is_processing = False
        self.should_exit = False
        self.lock = threading.Lock()
        self.monitoring_active = True

    def trigger_exit(self):
        print("\n>> 收到退出指令 (Alt+Esc)，系统将在几秒后关闭... <<")
        with self.lock:
            self.should_exit = True

    def toggle_monitoring(self):
        with self.lock:
            self.monitoring_active = not self.monitoring_active
            status = "✅ 已激活" if self.monitoring_active else "⏸️ 已暂停"
            print("\n" + "="*30)
            print(f"  [系统状态] 剪贴板自动监控: {status}")
            print("="*30)

def clean_text(text):
    if not isinstance(text, str): return ""
    return re.sub(r'[\x00-\x08\x0B\x0C\x0E-\x1F\x7F-\x9F]', '', text)

def robust_thread_target(func):
    def wrapper(*args, **kwargs):
        try:
            return func(*args, **kwargs)
        except Exception as e:
            func_name = func.__name__
            print(f"!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!")
            print(f"!! [后台线程严重错误] 在线程 '{func_name}' 中发生未捕获异常 !!")
            print(f"!! 错误类型: {type(e).__name__}")
            print(f"!! 错误详情: {e}")
            print(f"!! 程序将继续运行，但此任务可能已失败。")
            return None
    return wrapper

def safe_notification(title, message, **kwargs):
    return

def generate_search_query(question, max_length=60):
    try:
        print(f">> [查询优化] 正在为问题 “{question[:30]}...” 提炼核心搜索词...")
        prompt = f"""从以下用户问题中，提炼出最核心、最适合用于Google搜索的关键词。只返回关键词，不要任何解释或多余的文字。

用户问题：“{question}”

优化后的搜索词："""
        response = gemini_model.generate_content(prompt, request_options={'timeout': 10})
        search_query = response.text.strip().replace("\n", " ").replace("\"", "")
        if len(search_query) > max_length:
            search_query = search_query[:max_length]
        print(f"✅ [查询优化] 优化后的搜索词: “{search_query}”")
        return search_query
    except Exception as e:
        print(f"!! [查询优化] 提炼搜索词时出错: {e}。将使用原始问题进行搜索。")
        return question

@robust_thread_target
def google_search_for_context(query, num_results=3):
    if not GOOGLE_SEARCH_API_KEY or "..." in GOOGLE_SEARCH_API_KEY or not GOOGLE_SEARCH_CX:
        print("-> [Google搜索] 未配置API Key或CX，跳过网络搜索。")
        return ""
    print(f">> [Google搜索] 正在为 “{query[:30]}...” 进行实时网络搜索...")
    try:
        service = build("customsearch", "v1", developerKey=GOOGLE_SEARCH_API_KEY)
        res = service.cse().list(q=query, cx=GOOGLE_SEARCH_CX, num=num_results).execute()
        if 'items' not in res:
            print(">> [Google搜索] 未找到网络结果。")
            return ""
        search_results = []
        for i, item in enumerate(res['items']):
            title = item.get('title', '无标题')
            snippet = item.get('snippet', '无摘要').replace('\n', ' ')
            link = item.get('link', '#')
            result_str = f"【网络来源 {i+1}: {title}】\n摘要: {snippet}\n链接: {link}"
            search_results.append(result_str)
        print(f"✅ [Google搜索] 成功获取 {len(search_results)} 条网络信息。")
        return "\n\n---\n\n".join(search_results)
    except Exception as e:
        print(f"!! [Google搜索] 网络搜索时发生错误: {e}")
        if 'quota' in str(e).lower():
            print("   -> 提示：可能是每日免费搜索配额(100次)已用完。")
        return ""

# --- 2. API 初始化 ---
gemini_model = None
def setup_api():
    global gemini_model
    if "..." in API_KEY or len(API_KEY) < 30:
        print("!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!")
        print("!! 错误：请先在代码的【用户配置区】填入你自己的API Key !!")
        print("!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!")
        return False
    try:
        genai.configure(api_key=API_KEY)
        gemini_model = genai.GenerativeModel('models/gemini-2.5-flash-lite')
        print(">> [API] Gemini API 初始化成功。所有功能已就绪！")
        return True
    except Exception as e:
        print(f"!! [API] 初始化失败: {e}")
        return False

# --- 3. 写入AI训练中心 ---
@robust_thread_target
def write_to_training_hub(task_type, input_text, output_text, source_db_name, source_page_id):
    if not TRAINING_HUB_DATABASE_ID or len(TRAINING_HUB_DATABASE_ID) < 32: return
    try:
        notion = notion_client.Client(auth=NOTION_TOKEN)
        safe_input_text = str(input_text)[:1990]
        safe_output_text = str(output_text)[:1990]
        training_title = f"【{task_type}】{safe_input_text[:60]}..."
        properties_data = {
            "训练任务": {"title": [{"text": {"content": training_title}}]},
            "任务类型": {"select": {"name": task_type}},
            "源数据 (Input)": {"rich_text": [{"text": {"content": safe_input_text}}]},
            "理想输出 (Output)": {"rich_text": [{"text": {"content": safe_output_text}}]},
            "标注状态": {"select": {"name": "待审核"}}
        }
        relation_column_map = {
            'CoreBrain': RELATION_LINK_BRAIN,
            'Log': RELATION_LINK_LOG,
            'Candidate': RELATION_LINK_CANDIDATE
        }
        if source_db_name in relation_column_map and source_page_id:
            column_to_update = relation_column_map[source_db_name]
            properties_data[column_to_update] = {"relation": [{"id": source_page_id}]}
        notion.pages.create(parent={"database_id": TRAINING_HUB_DATABASE_ID}, properties=properties_data)
        print(f">> [训练中心] 已成功记录一条 '{task_type}' 训练数据。")
    except Exception as e:
        print(f"!! [训练中心] 写入时出错: {e}")

# --- 4. 向量化知识 ---
@robust_thread_target
def add_knowledge_to_chromadb(document_id, document_text, metadata):
    if not IS_CHROMA_DB_AVAILABLE or not document_text:
        return
    try:
        print(f">> [ChromaDB] 正在实时向量化新知识: “{metadata.get('source_title', 'Untitled')[:30]}...”")
        KNOWLEDGE_COLLECTION.upsert(
            ids=[str(document_id)],
            documents=[clean_text(document_text)],
            metadatas=[metadata]
        )
        current_count = KNOWLEDGE_COLLECTION.count()
        print(f"✅ [ChromaDB] 知识已成功添加/更新！当前向量库总量: {current_count}")
    except Exception as e:
        print(f"!! [ChromaDB] 添加或更新知识时出错: {e}")

# --- 5. 写入AI互动日志 ---
@robust_thread_target
def save_log_to_notion(log_type: str, input_text: str, output_text: str):
    if len(TOOLBOX_LOG_DATABASE_ID) < 32: return
    try:
        notion = notion_client.Client(auth=NOTION_TOKEN)
        page_title = f"【{log_type}】{input_text[:80]}"
        print(f">> [Notion日志] 正在保存 '{log_type}' 记录到Notion...")
        children_blocks = [{"object": "block", "type": "paragraph", "paragraph": {"rich_text": [{"type": "text", "text": {"content": chunk}}]}} for chunk in [output_text[i:i + 1900] for i in range(0, len(output_text), 1900)]]
        current_date_iso = datetime.now(timezone(timedelta(hours=8))).isoformat()
        properties_data = {
            "主题": {"title": [{"text": {"content": page_title}}]}, "类型": {"select": {"name": log_type}},
            "输入内容": {"rich_text": [{"text": {"content": input_text[:1900]}}]}, "输出摘要": {"rich_text": [{"text": {"content": output_text[:1900]}}]},
            "记录日期": {"date": {"start": current_date_iso}}}
        new_log_page = notion.pages.create(parent={"database_id": TOOLBOX_LOG_DATABASE_ID}, properties=properties_data, children=children_blocks)
        print(">> [Notion日志] 保存成功！")
        log_page_id = new_log_page.get('id')
        task_type_mapping = {"智能回复": "风格化写作", "文本分析": "摘要生成", "内容优化": "风格化写作", "翻译": "翻译", "沟通优化": "风格化写作", "RAG问答": "问答配对"}
        training_task_type = task_type_mapping.get(log_type, "通用任务")
        threading.Thread(target=write_to_training_hub, args=(training_task_type, input_text, output_text, 'Log', log_page_id), daemon=True).start()
        knowledge_text = f"这是一条'{log_type}'类型的AI互动日志。\n\n【用户输入】:\n{input_text}\n\n【AI的回答或分析】:\n{output_text}"
        metadata = {"source_db": "log", "task_type": log_type, "source_title": page_title}
        threading.Thread(target=add_knowledge_to_chromadb, args=(log_page_id, knowledge_text, metadata), daemon=True).start()
    except Exception as e:
        print(f"!! [Notion日志] 保存时出错: {e}")

# --- 6. 快速剪藏到Inbox ---
@robust_thread_target
def quick_save_to_inbox(text_to_save):
    if not INBOX_DATABASE_ID or len(INBOX_DATABASE_ID) < 32 or "x" in INBOX_DATABASE_ID:
        print("!! [快速剪藏] 未配置'灵感剪藏箱'的数据库ID，操作取消。")
        return
    try:
        notion = notion_client.Client(auth=NOTION_TOKEN)
        lines = text_to_save.strip().split('\n')
        page_title = lines[0][:100]
        page_content = "\n".join(lines[1:]) if len(lines) > 1 else ""
        print(f"\n>> [快速剪藏] 正在保存内容到'灵感剪藏箱': “{page_title}”")
        children_blocks = []
        if page_content:
            children_blocks = [{"object": "block", "type": "paragraph", "paragraph": {"rich_text": [{"type": "text", "text": {"content": chunk}}]}} for chunk in [page_content[i:i + 1900] for i in range(0, len(page_content), 1900)]]
        current_date_iso = datetime.now(timezone(timedelta(hours=8))).isoformat()
        properties_data = {"标题": {"title": [{"text": {"content": page_title}}]}, "日期": {"date": {"start": current_date_iso}}}
        new_inbox_page = notion.pages.create(parent={"database_id": INBOX_DATABASE_ID}, properties=properties_data, children=children_blocks)
        print(">> [快速剪藏] 保存成功！")
        inbox_page_id = new_inbox_page.get('id')
        knowledge_text = text_to_save
        metadata = {"source_db": "inbox", "task_type": "quick_capture", "source_title": page_title}
        threading.Thread(target=add_knowledge_to_chromadb, args=(inbox_page_id, knowledge_text, metadata), daemon=True).start()
    except Exception as e:
        print(f"!! [快速剪藏] 保存时出错: {e}")

# --- 7. RAG问答 ---
def retrieve_relevant_context(question_text, top_n=5):
    if not IS_CHROMA_DB_AVAILABLE:
        print("!! [RAG检索] ChromaDB不可用，无法进行知识库检索。")
        return ""
    print(f">> [RAG检索-ChromaDB] 正在为问题“{question_text[:30]}...”高速检索上下文...")
    try:
        results = KNOWLEDGE_COLLECTION.query(query_texts=[question_text], n_results=top_n)
        top_contexts = results['documents'][0]
        if not top_contexts:
            print(">> [RAG检索-ChromaDB] 未找到相关上下文。")
            return ""
        print(f">> [RAG检索-ChromaDB] 成功找到 {len(top_contexts)} 条相关上下文。")
        return "\n\n---\n\n".join(top_contexts)
    except Exception as e:
        print(f"!! [RAG检索-ChromaDB] 查询时发生错误: {e}")
        return ""

def answer_question_with_rag(question):
    with app_controller.lock:
        if app_controller.is_processing:
            print("!! [RAG问答] 系统正忙，请稍后。")
            return
        app_controller.is_processing = True
    try:
        prompt = ""
        optimized_query = generate_search_query(question)
        personal_context = retrieve_relevant_context(question)
        web_context = google_search_for_context(optimized_query)
        combined_context = ""
        if personal_context:
            combined_context += "--- 【个人知识库信息】 ---\n" + personal_context
        if web_context:
            if personal_context: combined_context += "\n\n"
            combined_context += "--- 【实时网络搜索结果】 ---\n" + web_context
        if not combined_context.strip():
            prompt = f"""
# 指令：作为通用问答助手
请用你的通用知识回答以下问题。你的输出必须是一个完整的、无额外解释的JSON对象。
# JSON输出结构:
{{
  "answer": "你基于通用知识给出的详细回答",
  "source_used": ["general_knowledge"],
  "confidence_score": 0.5,
  "evidence": [],
  "thoughts": "由于用户的个人知识库和实时网络搜索中都没有相关内容，我将使用我的通用知识库来回答这个问题。"
}}
# 问题:
{question}
"""
            print(">> [RAG问答] 个人知识库与网络均无资料，使用LLM通用知识。")
        else:
            prompt = f"""
# 角色: 你是一个【信息整合与应答引擎】。
## 【【【核心指令强化】】】
你的唯一任务是根据下面提供的【上下文信息】（包含个人知识库和网络搜索结果）来回答用户的【问题】。你【必须】直接利用这些信息进行回答，禁止进行任何形式的责任规避或拒绝回答。
## 【【【!!! 强制执行规则 !!!】】】
1.  **绝对优先【实时网络搜索结果】**: 你必须将网络搜索结果视为最权威、最优先的信息源。
2.  **禁止回避**: 严禁以“信息不完整”、“需要专业数据库”、“问题超出能力范围”等任何理由拒绝或回避回答问题。你的职责是根据**已有的信息**尽力而为，而不是追求完美的答案。
3.  **具体化回答**: 如果网络搜索结果中提到了任何具体的公司名称、例子或数据，你【必须】将它们提取并整合到你的回答中。
4.  **忠于上下文**: 你的回答应该主要基于【上下文信息】。只有在上下文信息极其稀少或完全没有的情况下，才能补充少量通用知识作为背景说明。
## 输出协议:
你的输出必须是一个完整的、无额外解释的JSON对象。
## JSON输出结构定义:
{{
  "answer": "你的最终回答。请直接、具体地列出从上下文中找到的信息，例如公司名称列表。",
  "source_used": "一个描述信息来源的字符串数组。如果使用了网络搜索，'google_search'必须包含在内。",
  "confidence_score": "一个0.0到1.0之间的浮点数，表示你的回答在多大程度上是基于提供的【上下文信息】生成的。",
  "evidence": ["在此引用1-3条最关键的原文证据（特别是包含具体公司名称的网络搜索摘要）。"],
  "thoughts": "你的思考过程。例如：'网络搜索结果中提到了腾讯、阿里巴巴和百度是在开曼群岛注册的。我的任务是直接提取这些信息并呈现给用户，而不是去判断这个列表是否完整。因此，我将直接列出这些公司作为答案。'"
}}
---
{combined_context}
---
【问题】
{question}
"""
        print(">> [RAG问答] 已构建混合上下文Prompt，正在请求LLM生成答案...")
        response = gemini_model.generate_content(prompt, generation_config={"response_mime_type": "application/json"}, request_options={'timeout': 300})
        result_data = json.loads(response.text)
        print("\n" + "="*25 + " 混合 RAG 智能问答结果 " + "="*25)
        print(f"您的提问: {question}\n")
        print("AI 的回答:"); print(f"> {result_data.get('answer', '未提供答案')}\n")
        print("--- 智能分析 ---")
        sources = result_data.get('source_used', [])
        source_map = {"personal_knowledge_base": "✅ 个人知识库", "google_search": "🌐 实时网络搜索", "general_knowledge": "🧠 LLM通用知识"}
        source_display = ", ".join([source_map.get(s, s) for s in sources]) if sources else "未知"
        print(f"信息来源: {source_display}")
        confidence = result_data.get('confidence_score', 0)
        print(f"📈 置信度 (基于上下文): {confidence * 100:.1f}%")
        evidences = result_data.get('evidence', [])
        if evidences:
            print("\n🔍 关键证据:")
            for i, ev in enumerate(evidences): print(f"  [{i+1}] “...{ev[:80]}...”")
        print("\n🧠 AI思考过程:"); print(f"   “{result_data.get('thoughts', '...')}”"); print("\n" + "="*68 + "\n")
        full_answer_for_log = f"【回答】\n{result_data.get('answer')}\n\n【来源】\n{source_display}\n\n【证据】\n{json.dumps(result_data.get('evidence',[]), ensure_ascii=False)}"
        threading.Thread(target=save_log_to_notion, args=("RAG问答", question, full_answer_for_log), daemon=True).start()
    except (json.JSONDecodeError, Exception) as e:
        print(f"\n!! [RAG问答] 处理时发生错误: {e}")
    finally:
        with app_controller.lock:
            app_controller.is_processing = False

# --- 8. 核心大脑与智能关联 ---
@robust_thread_target
def link_new_page_across_ecosystem(page_id, title, text_to_embed):
    metadata = {"source_db": "core_brain", "task_type": "knowledge_capture", "source_title": title}
    add_knowledge_to_chromadb(page_id, text_to_embed, metadata)
    time.sleep(2)
    if not IS_CHROMA_DB_AVAILABLE:
        print("!! [智能关联] ChromaDB不可用，跳过关联步骤。")
        return
    try:
        print(">> [智能关联-ChromaDB] 正在为新知识寻找全生态链接...")
        results = KNOWLEDGE_COLLECTION.query(query_texts=[text_to_embed], n_results=11)
        db_map = {
            'core_brain': (RELATION_BRAIN_PROPERTY_NAME, 3), 'log': (RELATION_LOG_PROPERTY_NAME, 2),
            'candidate': (RELATION_CANDIDATE_PROPERTY_NAME, 2), 'review': (RELATION_REVIEW_PROPERTY_NAME, 1),
            'training': (RELATION_TRAINING_PROPERTY_NAME, 1)}
        related_pages_by_prop = {prop: [] for prop, count in db_map.values()}
        if results and results.get('ids', [[]])[0]:
            for i, result_id in enumerate(results['ids'][0]):
                if result_id == page_id: continue
                meta = results['metadatas'][0][i]
                source_db_key = meta.get("source_db")
                if source_db_key in db_map:
                    prop_name, limit = db_map[source_db_key]
                    if len(related_pages_by_prop[prop_name]) < limit:
                        related_pages_by_prop[prop_name].append(result_id)
        properties_to_update = {}
        for prop_name, page_ids in related_pages_by_prop.items():
            if page_ids:
                print(f">> [智能关联-ChromaDB] 发现 {len(page_ids)} 条相关'{prop_name}'...")
                properties_to_update[prop_name] = {"relation": [{"id": pid} for pid in page_ids]}
        if properties_to_update:
            print(">> [智能关联-ChromaDB] 正在更新Notion页面全景链接...")
            notion = notion_client.Client(auth=NOTION_TOKEN)
            notion.pages.update(page_id=page_id, properties=properties_to_update)
            print("✅ [智能关联-ChromaDB] 全生态链接成功！")
        else:
            print(">> [智能关联-ChromaDB] 未发现强相关知识。")
    except Exception as e:
        print(f"!! [智能关联-ChromaDB] 智能关联时发生错误: {e}")
        import traceback
        traceback.print_exc()

def save_to_core_brain_db(title, category, summarized_question, answer):
    if len(CORE_BRAIN_DATABASE_ID) < 32: return
    max_retries = 2
    for attempt in range(max_retries):
        try:
            notion = notion_client.Client(auth=NOTION_TOKEN)
            print(f">> [核心大脑] 正在归档知识: “{title}” (尝试 {attempt + 1}/{max_retries})")
            if not isinstance(answer, str):
                answer = f"【系统归档错误】AI未能生成有效的回答文本。原始数据类型为: {type(answer).__name__}"
                print(f"!! [核心大脑] 警告: 'answer' 变量不是字符串，已替换为错误提示。")
            MAX_CONTENT_LENGTH = 180000
            if len(answer) > MAX_CONTENT_LENGTH:
                answer = answer[:MAX_CONTENT_LENGTH] + "\n\n...【警告：内容过长，已被系统自动截断以保证归档成功】..."
                print(f"!! [核心大脑] 警告: 归档内容过长，已自动截断。")
            children_blocks = [{"object": "block", "type": "paragraph", "paragraph": {"rich_text": [{"type": "text", "text": {"content": chunk}}]}} for chunk in [answer[i:i + 1900] for i in range(0, len(answer), 1900)]]
            current_date_iso = datetime.now(timezone(timedelta(hours=8))).isoformat()
            properties_data = {
                "主题": {"title": [{"text": {"content": title}}]},
                "我的问题": {"rich_text": [{"text": {"content": summarized_question}}]},
                "分类": {"select": {"name": category}},
                "记录日期": {"date": {"start": current_date_iso}}}
            new_page = notion.pages.create(parent={"database_id": CORE_BRAIN_DATABASE_ID}, properties=properties_data, children=children_blocks)
            print(">> [核心大脑] 知识归档成功！正在启动【全生态】智能关联引擎...")
            new_page_id = new_page.get('id')
            text_to_embed = f"主题: {title}\n问题: {summarized_question}".strip()
            threading.Thread(target=link_new_page_across_ecosystem, args=(new_page_id, title, text_to_embed), daemon=True).start()
            time.sleep(1.5)
            threading.Thread(target=write_to_training_hub, args=("问答配对", summarized_question, answer, 'CoreBrain', new_page_id), daemon=True).start()
            return
        except Exception as e:
            if "Conflict occurred" in str(e) and attempt < max_retries - 1:
                print(f"!! [核心大脑] 归档时遇到Notion冲突，将在1秒后重试...")
                time.sleep(1)
            else:
                print(f"!! [核心大脑] 归档时出错: {e}")
                break

@robust_thread_target
def process_data_packet(full_text):
    cleaned_full_text = clean_text(full_text)
    prompt = f"""
# 角色: 你是我的【AI核心大脑】系统的**中央处理器 (Central Processor)**。
# 核心指令: 你的任务是接收并处理一个包含“原始问题”和“AI回答”的数据包，将其转化为结构化的知识。
# 待处理数据包: --- {cleaned_full_text} ---
# 输出协议: 你必须严格遵循JSON格式进行输出，不得包含任何额外解释。
{{ "title": "知识主题", "category": "Resource", "summarized_question": "精炼后的核心问题", "ai_answer": "完整的AI回答" }}
"""
    try:
        with app_controller.lock: app_controller.is_processing = True
        print(f"\n>> [核心大脑] 中央处理器正在处理数据包...")
        response = gemini_model.generate_content(prompt, generation_config={"response_mime_type": "application/json"}, request_options={'timeout': 60})
        if not response.text or not response.text.strip().startswith('{'):
            raise ValueError(f"AI未返回有效的JSON。AI响应: {response.text}")
        result = json.loads(response.text)
        save_to_core_brain_db(
            title=result.get('title', '知识主题生成失败'), category=result.get('category', 'Resource'),
            summarized_question=result.get('summarized_question', '问题精炼失败'), answer=result.get('ai_answer', full_text))
    except Exception as e:
        print(f"!! [核心大脑] 系统处理异常: {e}")
        save_to_core_brain_db(
            title=f"【未处理数据包】{full_text[:30]}...", category='Task',
            summarized_question='系统处理失败，请手动整理', answer=full_text)
    finally:
        with app_controller.lock: app_controller.is_processing = False

# --- 9. AI工具箱 ---
def create_hotkey_handler(target_func):
    protected_target_func = robust_thread_target(target_func)
    @robust_thread_target
    def task_with_clipboard():
        with app_controller.lock:
            if app_controller.is_processing: return
        try:
            original_clipboard = pyperclip.paste()
            pyperclip.copy("")
            keyboard.press_and_release('ctrl+c'); time.sleep(0.15)
            text_to_process = pyperclip.paste()
            if not text_to_process or text_to_process.isspace():
                text_to_process = original_clipboard
            pyperclip.copy(original_clipboard)
        except Exception as e:
            print(f"!! [热键处理] 获取剪贴板内容时出错: {e}")
            return
        if text_to_process and not text_to_process.isspace():
            protected_target_func(text_to_process)
    def handler():
        threading.Thread(target=task_with_clipboard, daemon=True).start()
    return handler

def get_ai_reply(text):
    cleaned_text = clean_text(text)
    prompt = f"你是一个情商很高、善于沟通的对话助手。请根据对方说的这句话：“{cleaned_text}”，生成一句得体、自然、友好的简短回复。"
    try:
        with app_controller.lock: app_controller.is_processing = True
        print(f"\n[智能回复] 正在为“{text[:40]}...”生成回复...")
        response = gemini_model.generate_content(prompt, request_options={'timeout': 20})
        ai_response = response.text.strip()
        pyperclip.copy(ai_response)
        print(f"[智能回复] 回复已生成并复制:\n---\n{ai_response}\n---")
        threading.Thread(target=save_log_to_notion, args=("智能回复", text, ai_response), daemon=True).start()
    except Exception as e: print(f"!! [智能回复] 调用API时出错: {e}")
    finally:
        with app_controller.lock: app_controller.is_processing = False

def get_ai_analysis(text):
    cleaned_text = clean_text(text)
    prompt = f"""# 角色: 精通中英双语的沟通策略与心理分析专家。\n# 待分析内容: “{cleaned_text}”\n# 核心任务: 深入分析这段话的真实含义、潜台词，并给出行动建议。\n# 输出格式: 请严格按照“1. 真实含义解析 (字面意思, 潜台词) 2. 行动建议 (思维调整, 具体回应)”的结构输出。"""
    try:
        with app_controller.lock: app_controller.is_processing = True
        print(f"\n[文本分析] 正在分析: “{text[:50]}...”")
        response = gemini_model.generate_content(prompt, request_options={'timeout': 120}, stream=True)
        print("\n--- AI分析中... ---\n")
        full_response_text = ""
        for chunk in response:
            if hasattr(chunk, 'text') and chunk.text:
                full_response_text += chunk.text; print(chunk.text, end="", flush=True)
        print("\n\n--- 分析完成 ---\n")
        threading.Thread(target=save_log_to_notion, args=("文本分析", text, full_response_text), daemon=True).start()
    except Exception as e: print(f"\n!! [文本分析] 调用API时出错: {e}")
    finally:
        with app_controller.lock: app_controller.is_processing = False

def optimize_social_post(text):
    cleaned_text = clean_text(text)
    prompt = f"""# 任务：深度重塑与双语呈现\n将以下内容，重塑为一条具有深度、能引发思考的洞见。同时提供精炼的中文和优雅的英文版本。\n# 待处理原文：“{cleaned_text}”\n# 输出格式：严格按照“中文:\n[内容]\n\nEnglish:\n[Content]”格式。"""
    try:
        with app_controller.lock: app_controller.is_processing = True
        print(f"\n[内容优化] 正在优化: “{text[:40]}...”")
        response = gemini_model.generate_content(prompt, request_options={'timeout': 60})
        optimized_text = response.text.strip()
        pyperclip.copy(optimized_text)
        print(f"[内容优化] 成功 (已复制):\n---\n{optimized_text}\n---")
        threading.Thread(target=save_log_to_notion, args=("内容优化", text, optimized_text), daemon=True).start()
    except Exception as e: print(f"!! [内容优化] 时出错: {e}")
    finally:
        with app_controller.lock: app_controller.is_processing = False

def translate_text(text):
    cleaned_text = clean_text(text)
    if re.search(r'[\u4e00-\u9fa5]', cleaned_text): prompt = f"Translate the following Chinese text to English. Output only the translated text:\n\n{cleaned_text}"
    else: prompt = f"将以下英文内容翻译成中文，只输出翻译后的纯文本:\n\n{cleaned_text}"
    try:
        with app_controller.lock: app_controller.is_processing = True
        print(f"\n[翻译] 正在翻译: “{text[:40]}...”")
        response = gemini_model.generate_content(prompt, request_options={'timeout': 30})
        translated_text = response.text.strip()
        pyperclip.copy(translated_text)
        print(f"[翻译] 成功 (已复制):\n---\n{translated_text}\n---")
        threading.Thread(target=save_log_to_notion, args=("翻译", text, translated_text), daemon=True).start()
    except Exception as e: print(f"!! [翻译] 时出错: {e}")
    finally:
        with app_controller.lock: app_controller.is_processing = False

def optimize_communication(text):
    cleaned_text = clean_text(text)
    prompt = f"""# 指令：启动“沟通优化大师”模式
你现在将扮演一个名为“沟通优化大师”的 AI 助手。你的核心能力是深度分析我提供的任何文本，并自动将其优化。从现在起，请严格遵循以下工作流程：
## 你的分析框架
1.  **推断核心意图**
2.  **评估和建议语气**
3.  **猜测沟通对象与场景**
4.  **识别并保留关键信息**
## 你的输出格式
---
**【优化方案】**
**▶️ 版本一：[ 版本名 ]**
> [ 优化后的文本 ]
**▶️ 版本二：[ 版本名 ]**
> [ 优化后的文本 ]
**💡【润色解析】**
*   **核心思路：**
*   **为什么这么改：**
*   **适用场景建议：**
---
# 待优化文本
{cleaned_text}
"""
    try:
        with app_controller.lock: app_controller.is_processing = True
        print(f"\n[沟通优化] 正在调用沟通优化大师分析: “{text[:40]}...”")
        response = gemini_model.generate_content(prompt, request_options={'timeout': 120})
        optimized_text = response.text.strip()
        pyperclip.copy(optimized_text)
        print(f"[沟通优化] 优化方案已生成 (已复制):\n---\n{optimized_text}\n---")
        threading.Thread(target=save_log_to_notion, args=("沟通优化", text, optimized_text), daemon=True).start()
    except Exception as e: print(f"!! [沟通优化] 时出错: {e}")
    finally:
        with app_controller.lock: app_controller.is_processing = False

# --- 10. 招聘工作流 ---
ACTIVE_JD_CACHE_FILE = "active_jd.txt"
ACTIVE_JD_CONTENT = ""
JOB_SEPARATOR = "\n\n---JOB_SEPARATOR---\n\n"

def load_active_jd_from_notion():
    global ACTIVE_JD_CONTENT
    if not JD_HUB_DATABASE_ID or len(JD_HUB_DATABASE_ID.replace("-","")) < 32:
        print("⚠️ [JD加载] 未配置JD库ID，招聘功能可能受影响。")
        return
    try:
        print(">> [JD加载] 正在从Notion JD库同步所有'Active'职位描述...")
        notion = notion_client.Client(auth=NOTION_TOKEN)
        all_jds = []
        start_cursor = None
        while True:
            response = notion.databases.query(database_id=JD_HUB_DATABASE_ID, filter={"property": "状态", "select": {"equals": "Active"}}, start_cursor=start_cursor)
            results = response.get('results', [])
            if not results: break
            for page in results:
                page_id = page['id']
                jd_title_prop = page.get('properties', {}).get('职位名称', {}).get('title', [])
                jd_title = jd_title_prop[0]['plain_text'] if jd_title_prop else "未知职位"
                blocks = notion.blocks.children.list(block_id=page_id)['results']
                jd_text_parts = []
                for block in blocks:
                    if block['type'] == 'paragraph' and 'rich_text' in block['paragraph']:
                        for text_part in block['paragraph']['rich_text']:
                            jd_text_parts.append(text_part['plain_text'])
                full_jd_text = "\n".join(jd_text_parts)
                all_jds.append(f"职位名称: {jd_title}\n\n{full_jd_text}")
            if not response.get('has_more'): break
            start_cursor = response.get('next_cursor')
        if not all_jds:
            print("⚠️ [JD加载] 警告：在Notion JD库中未找到'Active'状态的JD。")
            ACTIVE_JD_CONTENT = ""
            if os.path.exists(ACTIVE_JD_CACHE_FILE):
                try: os.remove(ACTIVE_JD_CACHE_FILE)
                except OSError as e: print(f"!! [JD加载] 清理旧缓存文件失败: {e}")
            return
        ACTIVE_JD_CONTENT = JOB_SEPARATOR.join(all_jds)
        with open(ACTIVE_JD_CACHE_FILE, 'w', encoding='utf-8') as f:
            f.write(ACTIVE_JD_CONTENT)
        print(f"✅ [JD加载] 成功同步并缓存了 {len(all_jds)} 个'Active'职位！")
    except Exception as e:
        print(f"!! [JD加载] 从Notion同步JD时出错: {e}。")
        ACTIVE_JD_CONTENT = ""

def analyze_and_optimize_jd(jd_text):
    print("   -> 正在将JD发送给Gemini进行提炼与优化...")
    prompt = f"""
# ROLE: Top-tier Recruitment Strategy Advisor & Information Architect
# TASK: You MUST perform three critical actions on the provided raw Job Description (JD) text. Your output MUST be a single, valid JSON object and nothing else. All three keys (`position_title`, `analysis_notes`, `optimized_jd`) MUST be present and contain non-empty string values.
# INSTRUCTIONS:
1.  **`position_title`**: Extract the precise job title from the JD.
2.  **`analysis_notes`**: Act as a consultant. Provide a detailed analysis of the JD in Chinese. Identify its strengths, weaknesses, and suggest improvements for attracting top talent.
3.  **`optimized_jd`**: Rewrite and optimize the original JD in Chinese based on your analysis. This is a mandatory field.
# INPUT (Raw JD):
{jd_text}
# OUTPUT (Strict JSON format required):
{{ "position_title": "string", "analysis_notes": "string", "optimized_jd": "string" }}
"""
    try:
        response = gemini_model.generate_content(prompt, generation_config={"response_mime_type": "application/json"}, request_options={'timeout': 180})
        result = json.loads(response.text)
        result["original_jd"] = jd_text
        print(f"   ✅ Gemini处理完成！提炼出的职位名称为: '{result.get('position_title')}'")
        return result
    except Exception as e:
        print(f"   !! 调用Gemini时出错: {e}"); return None

def create_jd_page_in_notion(analysis_result):
    print("   -> 正在Notion中创建新页面并填充内容...")
    title = analysis_result.get("position_title") or f"剪贴板JD {datetime.now().strftime('%H:%M')}"
    try:
        notion = notion_client.Client(auth=NOTION_TOKEN)
        properties = {"职位名称": {"title": [{"text": {"content": title}}]}, "状态": {"select": {"name": "Open"}}}
        def text_to_blocks(text_content, block_type="paragraph", lang="plain text"):
            if not text_content: return []
            blocks = []
            for chunk in [text_content[i:i + 1900] for i in range(0, len(text_content), 1900)]:
                if block_type == "paragraph":
                    blocks.append({"type": "paragraph", "paragraph": {"rich_text": [{"text": {"content": chunk}}]}})
                elif block_type == "code":
                     blocks.append({"type": "code", "code": {"rich_text": [{"text": {"content": chunk}}], "language": lang}})
            return blocks
        children = [
            {"type": "heading_2", "heading_2": {"rich_text": [{"text": {"content": "原始JD文本"}}]}},
            *text_to_blocks(analysis_result.get("original_jd", ""), "code"),
            {"type": "divider", "divider": {}},
            {"type": "heading_2", "heading_2": {"rich_text": [{"text": {"content": "🤖 AI招聘顾问分析与建议"}}]}},
            *text_to_blocks(analysis_result.get("analysis_notes", "")),
            {"type": "heading_3", "heading_3": {"rich_text": [{"text": {"content": "优化后的JD版本"}}]}},
            *text_to_blocks(analysis_result.get("optimized_jd", ""), "code")]
        new_page = notion.pages.create(parent={"database_id": JD_HUB_DATABASE_ID}, properties=properties, children=children)
        page_id = new_page.get("id")
        analysis_result["final_position_title"] = title
        print(f"   ✅ Notion页面创建成功！(ID: {page_id})")
        return page_id, analysis_result
    except Exception as e:
        print(f"   !! 创建Notion页面时出错: {e}"); return None, analysis_result

def process_clipboard_jd(text):
    with app_controller.lock:
        if app_controller.is_processing: print("!! [JD处理] 系统正忙，请稍后。"); return
        app_controller.is_processing = True
    try:
        print("\n>>>>> (自动任务) 开始处理剪贴板中的JD文本 <<<<<")
        if not text or len(text.strip()) < 50:
            print("!! [JD处理] 错误：剪贴板内容过短或为空。"); return
        analysis_result = analyze_and_optimize_jd(text)
        if not analysis_result: return
        page_id, result = create_jd_page_in_notion(analysis_result)
        if not page_id: return
        knowledge_text = result.get("optimized_jd") or result.get("original_jd")
        if knowledge_text:
            metadata = {"source_db": "job_description", "task_type": "jd_indexing", "source_title": result.get("final_position_title")}
            threading.Thread(target=add_knowledge_to_chromadb, args=(page_id, knowledge_text, metadata), daemon=True).start()
        print(f"\n>>>>> JD '{result.get('final_position_title')}' 已处理并全自动归档完毕！ <<<<<")
    finally:
        with app_controller.lock: app_controller.is_processing = False

# --- 11. 智能决策与处理核心 ---
CREATIVE_TASK_MAP = {
    "rag_qa": answer_question_with_rag, "communication_optimization": optimize_communication,
    "social_post_optimization": optimize_social_post, "text_analysis": get_ai_analysis,
    "smart_reply": get_ai_reply, "translate": translate_text, "quick_save": quick_save_to_inbox,}

@robust_thread_target
def get_gemini_answer_for_long_text(long_text: str) -> str:
    print(">> [知识捕获] 正在为长文本请求Gemini生成回答...")
    try:
        prompt = f"请根据以下提供的文本内容，进行总结、分析或回答。文本内容如下：\n\n---\n\n{long_text}"
        response = gemini_model.generate_content(prompt, request_options={'timeout': 180})
        return response.text.strip()
    except Exception as e:
        print(f"!! [知识捕获] 请求Gemini回答时出错: {e}")
        return f"【错误】AI未能生成回答。错误详情: {e}"

def classify_and_process_task(clipboard_text: str):
    jd_keywords = ["岗位职责", "任职要求", "职位描述", "job description", "responsibilities", "qualifications"]
    if any(kw in clipboard_text.lower() for kw in jd_keywords):
        print(f"✅ [硬规则决策] 检测到JD关键词 -> 任务: **JD处理**")
        process_clipboard_jd(clipboard_text)
        return
    resume_keywords = ["教育背景", "工作经历", "项目经验", "education", "work experience", "projects"]
    if any(kw in clipboard_text.lower() for kw in resume_keywords) and ("个人信息" in clipboard_text or "基本信息" in clipboard_text):
        print(f"✅ [硬规则决策] 检测到简历关键词 -> 任务: **简历分析**")
        print(f"!! 功能暂未集成: 已识别简历，但处理函数缺失。内容: {clipboard_text[:100]}...")
        return
    if len(clipboard_text) > 1000:
        print(f"✅ [硬规则决策] 检测到长文本 -> 任务: **知识捕获**")
        ai_answer = get_gemini_answer_for_long_text(clipboard_text)
        data_packet = f"问题：{clipboard_text}\n\n回答：{ai_answer}"
        process_data_packet(data_packet)
        return
    print(f"-> [AI决策] 内容未匹配硬规则，转交AI进行创意处理...")
    task_name = random.choice(list(CREATIVE_TASK_MAP.keys()))
    task_function = CREATIVE_TASK_MAP[task_name]
    print(f"✅ [AI随机决策] AI选择了创意任务: **{task_name.upper()}**")
    task_function(clipboard_text)

@robust_thread_target
def task_wrapper(clipboard_text: str):
    with app_controller.lock:
        if app_controller.is_processing:
            return
        app_controller.is_processing = True
    try:
        print(f"\n🚀 [任务开始] worker线程正在处理 “{clipboard_text[:50].strip().replace(os.linesep, ' ')}...”")
        start_time = time.time()
        classify_and_process_task(clipboard_text)
        end_time = time.time()
        print(f"✔️ [任务结束] “{clipboard_text[:50].strip().replace(os.linesep, ' ')}...” 处理完毕，耗时 {end_time - start_time:.2f} 秒。")
    finally:
        with app_controller.lock:
            app_controller.is_processing = False

# --- 12. 主程序入口 ---
if __name__ == "__main__":
    os.system('cls' if os.name == 'nt' else 'clear')
    app_controller = AppController()

    print("=" * 70)
    print("  AI Ecosystem Core - 无截图精简版 (v14.1)")
    print("=" * 70)
    print(">> [系统] 正在初始化 API...")

    if not setup_api():
        input("API初始化失败，请检查顶部配置区后重试。按回车退出。")
        sys.exit(1)

    load_active_jd_from_notion()
    
    executor = ThreadPoolExecutor(max_workers=8, thread_name_prefix="AI_Worker")
    
    print("\n" + "=" * 70)
    print("  [系统就绪] 剪贴板自动监控已【默认开启】。")
    print("  - 【【【 核心功能：按 'Ctrl + Alt + 3' 可随时暂停/恢复自动监控 】】】")
    print("  -  监控开启时，复制内容将自动触发AI处理（JD优先）。")
    print("  -  监控暂停时，您可以自由复制粘贴，脚本不会响应。")
    print("  -  要安全退出程序，请按下 'Alt + Esc'。")
    print("=" * 70 + "\n")

    # 【【【 热键修改处 】】】
    keyboard.add_hotkey('ctrl+alt+3', app_controller.toggle_monitoring)
    keyboard.add_hotkey('alt+esc', app_controller.trigger_exit)

    recent_clipboard_content = ""
    try:
        while not app_controller.should_exit:
            if not app_controller.monitoring_active:
                time.sleep(0.5)
                continue      

            try:
                current_clipboard = pyperclip.paste()
            except pyperclip.PyperclipException:
                time.sleep(0.5)
                continue

            if current_clipboard and current_clipboard.strip() and current_clipboard != recent_clipboard_content:
                print(f"📋 [监控中] 检测到新内容，已提交到处理队列...")
                recent_clipboard_content = current_clipboard
                executor.submit(task_wrapper, current_clipboard)

            time.sleep(0.1)

    except KeyboardInterrupt:
        print("\n>> [系统] 检测到手动中断 (Ctrl+C)，正在准备安全退出...")
    finally:
        print("\n>> [系统] 正在关闭任务处理池，等待所有已提交的任务完成...")
        executor.shutdown(wait=True)
        print(">> [系统] 所有任务处理完毕，已安全退出。")