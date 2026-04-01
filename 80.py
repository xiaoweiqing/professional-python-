# ==============================================================================
#      AI Ecosystem Core v16.0 - 统一指挥中心 (Fedora 原生增强版)
# ==============================================================================
import pyperclip
import time
import google.generativeai as genai
import sys
import threading
import os
import re
import logging
import json
import notion_client
import subprocess # 用于调用原生命令行工具
from pynput import keyboard # 新的热键库
from qdrant_client import QdrantClient, models # 新的数据库客户端
from sentence_transformers import SentenceTransformer # 用于生成向量
import uuid # 用于生成数据库ID
from googleapiclient.discovery import build
from datetime import datetime, timezone, timedelta
from PIL import Image
from concurrent.futures import ThreadPoolExecutor

# --- 0. 【【【 用户配置区 - v13.0 统一版 】】】 ---
API_KEY = "AIzaSyCNWHOWu4PdJkUsTrjVvP_pwa95AkLiSV0"
NOTION_TOKEN = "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"
CORE_BRAIN_DATABASE_ID = "22d584b1cda38050b104dc4006d90331"
TOOLBOX_LOG_DATABASE_ID = "22d584b1cda3809a806bf8596b1ab96d"
CANDIDATE_DB_ID = "22a584b1cda3802dbb5dd8e1aba9a967"
DAILY_REVIEW_DATABASE_ID = "225584b1cda380ad9c90d5932bbdcfdc"
TRAINING_HUB_DATABASE_ID = "231584b1cda380a1927be2ab6f22cf33"
INBOX_DATABASE_ID = "231584b1cda380f795fce27c31fdc9c2"
JD_HUB_DATABASE_ID = "23a584b1cda380ed8d7bceb856c6dc0c"
CANDIDATE_PROFILE_HUB_DB_ID = "238584b1cda380888c78ee2ca403cd72"
GOOGLE_SEARCH_API_KEY = "AIzaSyD1kzqahyVVU4u_SWmMVOpVF-gRqnipZeA"
GOOGLE_SEARCH_CX = "e283f07269b0e4311"

# ==============================================================================
#                  ⬇⬇⬇ 【【【 Qdrant 数据库升级模块 v16.0 】】】 ⬇⬇⬇
# ==============================================================================
QDRANT_CLIENT = None
IS_QDRANT_AVAILABLE = False
EMBEDDING_MODEL = None

def setup_database_and_embedding():
    global QDRANT_CLIENT, IS_QDRANT_AVAILABLE, EMBEDDING_MODEL
    try:
        print(">> [Embedding] 正在加载本地向量模型 (首次运行可能需要下载)...")
        EMBEDDING_MODEL = SentenceTransformer('all-MiniLM-L6-v2')
        embedding_dimension = EMBEDDING_MODEL.get_sentence_embedding_dimension()
        print(f"✅ [Embedding] 模型加载成功！向量维度: {embedding_dimension}")

        print(">> [Qdrant] 正在连接到后台向量数据库服务器...")
        QDRANT_CLIENT = QdrantClient()

        collections_to_ensure = ["ai_ecosystem_core", "ai_recruitment_assistant"]
        collections_response = QDRANT_CLIENT.get_collections()
        existing_collections = [c.name for c in collections_response.collections]

        for collection_name in collections_to_ensure:
            if collection_name not in existing_collections:
                print(f">> [Qdrant] 未发现知识库 '{collection_name}'，正在创建...")
                QDRANT_CLIENT.create_collection(
                    collection_name=collection_name,
                    vectors_config=models.VectorParams(size=embedding_dimension, distance=models.Distance.COSINE),
                )
        
        core_info = QDRANT_CLIENT.get_collection(collection_name="ai_ecosystem_core")
        print(f"✅ [Qdrant] 成功连接！'核心大脑'知识库中现有 {core_info.points_count} 条记录。")
        IS_QDRANT_AVAILABLE = True
        return True
    except Exception as e:
        print(f"❌ [系统严重错误] 无法连接到 Qdrant 或加载 Embedding 模型: {e}")
        print("   -> 请确保您已通过启动器脚本成功运行了 Docker 容器！")
        return False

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

# --- 全局状态与辅助函数 ---
logging.getLogger('pynput').setLevel(logging.CRITICAL) # 【【【 此处有微小改动 】】】

class AppController:
    def __init__(self):
        self.is_processing = False
        self.should_exit = False
        self.lock = threading.Lock()
        self.capture_mode_active = False
        self.monitoring_active = True

    def trigger_exit(self):
        print("\n>> 收到退出指令 (Alt+Esc)，系统将在几秒后关闭... <<")
        with self.lock:
            self.should_exit = True

    def toggle_monitoring(self):
        with self.lock:
            self.monitoring_active = not self.monitoring_active
            status = "✅ 已激活" if self.monitoring_active else "⏸️ 已暂停"
            print("\n" + "="*20)
            print(f"  [系统状态] 剪贴板自动监控: {status}")
            print("="*20)

    def toggle_capture_mode(self):
        with self.lock:
            self.capture_mode_active = not self.capture_mode_active
            status = "已激活" if self.capture_mode_active else "已停用"
            print(f"\n[核心大脑] 知识捕获模式: {status}")
            safe_notification(title='AI核心大脑 - 捕获模式', message=status, app_name='AI Ecosystem Core', timeout=3)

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

def clean_text(text):
    if not isinstance(text, str): return ""
    return re.sub(r'[x00-x08x0Bx0Cx0E-x1Fx7F-x9F]', '', text)

# --- 核心功能函数 v16.0 ---
@robust_thread_target
def safe_notification(title, message, app_name="AI助手"):
    try:
        subprocess.run(["notify-send", "-a", app_name, title[:50], message[:200]], check=True, timeout=3)
    except Exception: pass

@robust_thread_target
def add_knowledge_to_qdrant(collection_name, document_id, document_text, metadata):
    if not IS_QDRANT_AVAILABLE or not document_text or not EMBEDDING_MODEL: return
    try:
        vector = EMBEDDING_MODEL.encode(clean_text(document_text)).tolist()
        point_id = str(uuid.uuid5(uuid.NAMESPACE_DNS, str(document_id)))
        point = models.PointStruct(id=point_id, vector=vector, payload={"text": document_text, "original_id": str(document_id), **metadata})
        QDRANT_CLIENT.upsert(collection_name=collection_name, points=[point], wait=True)
        info = QDRANT_CLIENT.get_collection(collection_name=collection_name)
        print(f"✅ [Qdrant] 知识已添加/更新！'{collection_name}' 库总量: {info.points_count}")
    except Exception as e: print(f"!! [Qdrant] 添加或更新知识时出错: {e}")

def _capture_screen_area(is_full_screen=False):
    tmp_file = f"/tmp/ai_assistant_screenshot_{uuid.uuid4()}.png"
    command = ["gnome-screenshot", "-f", tmp_file]
    if not is_full_screen: command.insert(1, "-a")
    try:
        subprocess.run(command, check=True, capture_output=True)
        if os.path.exists(tmp_file):
            with Image.open(tmp_file) as img: img.load()
            os.remove(tmp_file)
            return img
    except subprocess.CalledProcessError: print(">> [截图] 操作已由用户取消。")
    except Exception as e: print(f"!! [截图] 发生错误: {e}")
    return None

def get_selected_text_linux():
    try: return subprocess.check_output(['xclip', '-o', '-selection', 'primary'], text=True)
    except Exception: return ""

def create_hotkey_handler(target_func):
    protected_target_func = robust_thread_target(target_func)
    def task_logic():
        text_to_process = get_selected_text_linux()
        if not text_to_process or text_to_process.isspace():
            try: text_to_process = pyperclip.paste()
            except Exception: return
        if text_to_process and not text_to_process.isspace(): protected_target_func(text_to_process)
    def handler():
        threading.Thread(target=task_logic, daemon=True).start()
    return handler

@robust_thread_target
def retrieve_from_multiple_collections(question_text: str, collection_names: list, top_n=3):
    if not IS_QDRANT_AVAILABLE or not EMBEDDING_MODEL: return ""
    all_contexts = []
    query_vector = EMBEDDING_MODEL.encode(question_text).tolist()
    for collection_name in collection_names:
        try:
            search_result = QDRANT_CLIENT.search(collection_name=collection_name, query_vector=query_vector, limit=top_n, with_payload=True)
            contexts = [hit.payload.get("text", "") for hit in search_result if hit.payload]
            if contexts:
                formatted = f"--- 【知识来源: {collection_name}】 ---\n" + "\n---n".join(contexts)
                all_contexts.append(formatted)
        except Exception: pass
    return "\n\n".join(all_contexts)

# --- API, 搜索, 截图等业务逻辑 ---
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
        gemini_model = genai.GenerativeModel('gemini-1.5-flash-latest')
        print(">> [API] Gemini API 初始化成功。所有功能已就绪！")
        return True
    except Exception as e:
        print(f"!! [API] 初始化失败: {e}")
        return False

def generate_search_query(question, max_length=60):
    try:
        print(f">> [查询优化] 正在为问题 “{question[:30]}...” 提炼核心搜索词...")
        prompt = f'''从以下用户问题中，提炼出最核心、最适合用于Google搜索的关键词。只返回关键词，不要任何解释或多余的文字。

用户问题：“{question}”

优化后的搜索词：'''
        response = gemini_model.generate_content(prompt, request_options={'timeout': 10})
        search_query = response.text.strip().replace("\n", " ").replace("", "")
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
        print("-> [Google搜索] 未配置API Key或CX，跳过网络搜索。 ")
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

@robust_thread_target
def analyze_screenshot_deep_logic(img):
    try:
        print(">> [深度分析] 截图成功！正在发送给Gemini进行深度分析...")
        prompt = '''
# 角色: 全能视觉分析与策略洞察专家
# 核心能力:
你是一位精通UI/UX设计、数据可视化、信息架构和中文语境的视觉分析专家。你的任务是接收一张截图，然后从多个维度进行深度分析，并以结构化的JSON格式输出你的洞察。
# 分析维度与指令:
1.  **图片类型 (Image Type)**:
    *   快速判断并归类这张截图。常见类型包括但不限于：软件界面 (Software UI)、网页 (Website)、代码片段 (Code Snippet)、聊天记录 (Chat Log)、数据图表 (Data Chart)、思维导图 (Mind Map)、演示文稿 (Presentation Slide)、文章/文档 (Article/Document)、错误报告 (Error Message)、表单 (Form)。
    *   **输出**: 在`"图片类型"`字段中填入最合适的类别名称。
2.  **文本提取 (Text Extraction)**:
    *   使用你的OCR能力，提取图片中所有清晰可读的中文和英文文本。
    *   保持文本的原始布局和换行，以便理解其结构。
    *   **输出**: 将提取的全部文本填入`"提取文本"`字段。如果图片中没有文字，则留空字符串`""`。
3.  **核心摘要 (Core Summary)**:
    *   **综合**图片内容和提取的文本，用一到两句精炼的中文总结这张截图的核心信息或主要目的。
    *   例如：“这是一个关于项目进度的甘特图，展示了四个主要任务的时间线和依赖关系。”
    *   **输出**: 将你的摘要填入`"核心摘要"`字段。
4.  **行动洞察 (Actionable Insights)**:
    *   这是最重要的部分。基于你的专家角色，从截图内容中发掘出**潜在的机会、风险、优化点或下一步可以采取的具体行动**。
    *   **思考角度**:
        *   **如果它是UI/UX**: 布局是否合理？信息层级是否清晰？有无改进建议？
        *   **如果它是数据图表**: 数据揭示了什么趋势？有没有异常值值得关注？可以基于此数据做出什么决策？
        *   **如果它是聊天记录**: 对话的氛围如何？关键信息是什么？需要采取什么后续沟通？
        *   **如果它是代码**: 代码的逻辑是什么？有没有明显的优化空间或潜在bug？
        *   **如果它是错误信息**: 这个错误的根本原因可能是什么？解决步骤是什么？
    *   **输出**: 在`"行动洞察"`字段中，以**数组形式**提供2-4条最具价值的、可执行的中文洞察建议。
# 输出协议:
你的输出**必须**是一个完整的、严格符合规范的JSON对象，不包含任何JSON之外的解释性文字或代码块标记。
# JSON输出结构:
{
  "图片类型": "string",
  "提取文本": "string",
  "核心摘要": "string",
  "行动洞察": [
    "string",
    "string"
  ]
}
'''
        response = gemini_model.generate_content([prompt, img], generation_config={"response_mime_type": "application/json"}, request_options={'timeout': 180})
        result_data = json.loads(response.text)
        print("\n" + "="*25 + " 智能截图分析结果 " + "="*25)
        print(f"🖼️  图片类型: {result_data.get('图片类型', '未知')}")
        print(f"📝 核心摘要: {result_data.get('核心摘要', '未能生成摘要')}")
        insights = result_data.get('行动洞察', [])
        if insights:
            print("💡 行动洞察:")
            for insight in insights:
                print(f"   - {insight}")
        extracted_text = result_data.get('提取文本', '')
        if extracted_text:
            print(f"\n📋 提取文本 (部分预览):\n---\n{extracted_text[:200]}...\n---")
        print("="*68 + "\n")
        log_input_text = f"【图像分析】对一张 '{result_data.get('图片类型', '未知')}' 类型的截图进行分析。"
        log_output_text = json.dumps(result_data, ensure_ascii=False, indent=2)
        save_log_to_notion("图像分析", log_input_text, log_output_text)
    finally:
        with app_controller.lock:
            app_controller.is_processing = False

@robust_thread_target
def quick_ocr_logic(img):
    try:
        print(">> [极速OCR] 截图成功！正在发送给Gemini进行极速文字提取...")
        prompt = "# 指令：请提取并返回这张图片中的所有文字，只返回纯文本，不要任何其他内容。"
        response = gemini_model.generate_content([prompt, img], request_options={'timeout': 30})
        extracted_text = response.text.strip()
        if extracted_text:
            pyperclip.copy(extracted_text)
            print("\n" + "="*25 + " 极速OCR结果 (已复制) " + "="*25)
            print(extracted_text); print("="*68 + "\n")
        else:
            print("\n>> [极速OCR] 未能从图片中提取到任何文字。")
    finally:
        with app_controller.lock:
            app_controller.is_processing = False

@robust_thread_target
def run_screenshot_flow():
    with app_controller.lock:
        if app_controller.is_processing: return
        app_controller.is_processing = True
    try:
        print("\n>> [深度分析] 请用鼠标拖拽选择要分析的区域 (按Esc取消)...")
        img = _capture_screen_area(is_full_screen=False)
        if img:
            threading.Thread(target=analyze_screenshot_deep_logic, args=(img,), daemon=True).start()
        else:
            print(">> [深度分析] 操作已取消。 ")
            with app_controller.lock: app_controller.is_processing = False
    except Exception as e:
        print(f"!! [截图流程错误] 运行深度分析流程时发生严重错误: {e}")
        with app_controller.lock: app_controller.is_processing = False

@robust_thread_target
def run_quick_ocr_flow():
    with app_controller.lock:
        if app_controller.is_processing: return
        app_controller.is_processing = True
    try:
        print("\n>> [极速OCR] 准备捕获全屏截图...")
        img = _capture_screen_area(is_full_screen=True)
        if img:
            threading.Thread(target=quick_ocr_logic, args=(img,), daemon=True).start()
        else:
            print(">> [极速OCR] 截图失败。")
            with app_controller.lock: app_controller.is_processing = False
    except Exception as e:
        print(f"!! [截图流程错误] 运行极速OCR流程时发生严重错误: {e}")
        with app_controller.lock: app_controller.is_processing = False

# --- Notion 写入与业务逻辑 (v16.0 升级版) ---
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
            "理想输出 (Output)": {"rich_text": [{"text": {"content": safe_output_text}}}},
            "标注状态": {"select": {"name": "待审核"}}
        }
        relation_column_map = {
            'CoreBrain': RELATION_LINK_BRAIN, 'Log': RELATION_LINK_LOG, 'Candidate': RELATION_LINK_CANDIDATE
        }
        if source_db_name in relation_column_map and source_page_id:
            column_to_update = relation_column_map[source_db_name]
            properties_data[column_to_update] = {"relation": [{"id": source_page_id}]}
        notion.pages.create(parent={"database_id": TRAINING_HUB_DATABASE_ID}, properties=properties_data)
        print(f">> [训练中心] 已成功记录一条 '{task_type}' 训练数据。")
    except Exception as e: print(f"!! [训练中心] 写入时出错: {e}")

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
            "输入内容": {"rich_text": [{"text": {"content": input_text[:1900]}}]}, "输出摘要": {"rich_text": [{"text": {"content": output_text[:1900]}}}},
            "记录日期": {"date": {"start": current_date_iso}}}
        new_log_page = notion.pages.create(parent={"database_id": TOOLBOX_LOG_DATABASE_ID}, properties=properties_data, children=children_blocks)
        print(">> [Notion日志] 保存成功！")
        log_page_id = new_log_page.get('id')
        task_type_mapping = {"智能回复": "风格化写作", "文本分析": "摘要生成", "内容优化": "风格化写作", "翻译": "翻译", "沟通优化": "风格化写作", "图像分析": "图像理解与结构化输出", "RAG问答": "问答配对"}
        training_task_type = task_type_mapping.get(log_type, "通用任务")
        threading.Thread(target=write_to_training_hub, args=(training_task_type, input_text, output_text, 'Log', log_page_id), daemon=True).start()
        knowledge_text = f"这是一条'{log_type}'类型的AI互动日志。\n\n【用户输入】:\n{input_text}\n\n【AI的回答或分析】:\n{output_text}"
        metadata = {"source_db": "log", "task_type": log_type, "source_title": page_title}
        threading.Thread(target=add_knowledge_to_qdrant, args=("ai_ecosystem_core", log_page_id, knowledge_text, metadata), daemon=True).start()
    except Exception as e: print(f"!! [Notion日志] 保存时出错: {e}")

@robust_thread_target
def quick_save_to_inbox(text_to_save):
    if not INBOX_DATABASE_ID or len(INBOX_DATABASE_ID) < 32: return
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
        safe_notification(title='快速剪藏成功', message=f'内容已存入: {page_title}', app_name='AI Ecosystem Core', timeout=4)
        inbox_page_id = new_inbox_page.get('id')
        knowledge_text = text_to_save
        metadata = {"source_db": "inbox", "task_type": "quick_capture", "source_title": page_title}
        threading.Thread(target=add_knowledge_to_qdrant, args=("ai_ecosystem_core", inbox_page_id, knowledge_text, metadata), daemon=True).start()
    except Exception as e: print(f"!! [快速剪藏] 保存时出错: {e}")

def answer_question_with_rag(question):
    with app_controller.lock:
        if app_controller.is_processing: return
        app_controller.is_processing = True
    try:
        optimized_query = generate_search_query(question)
        
        # --- 【v16.0 改造】 ---
        collections_to_search = ["ai_ecosystem_core", "ai_recruitment_assistant"]
        personal_context = retrieve_from_multiple_collections(question, collection_names=collections_to_search, top_n=3)
        web_context = google_search_for_context(optimized_query)
        
        combined_context = ""
        if personal_context: combined_context += "--- 【个人知识库信息】 ---" + personal_context
        if web_context:
            if personal_context: combined_context += "\n\n"
            combined_context += "--- 【实时网络搜索结果】 ---" + web_context
        
        if not combined_context.strip():
            prompt = f'''
# 指令：作为通用问答助手, 请用你的通用知识回答以下问题。
# 问题: {question} '''
            print(">> [RAG问答] 个人知识库与网络均无资料，使用LLM通用知识。 ")
        else:
            prompt = f'''
# 角色: 你是一个【信息整合与应答引擎】。
# 核心指令: 根据下面提供的【上下文信息】来回答用户的【问题】。
# 强制规则: 绝对优先【实时网络搜索结果】。禁止以任何理由回避回答。必须具体化回答。忠于上下文。
# 上下文信息:
---
{combined_context}
---
# 问题:
{question} '''
        print(">> [RAG问答] 已构建混合上下文Prompt，正在请求LLM生成答案...")
        response = gemini_model.generate_content(prompt, request_options={'timeout': 300})
        ai_answer = response.text.strip()
        
        print("\n" + "="*25 + " 混合 RAG 智能问答结果 " + "="*25)
        print(f"您的提问: {question}\n")
        print("AI 的回答:"); print(f"> {ai_answer}\n")
        print("="*68 + "\n")
        
        threading.Thread(target=save_log_to_notion, args=("RAG问答", question, ai_answer), daemon=True).start()
        safe_notification(title='RAG智能问答完成', message=f'对“{question[:30]}...”的回答已生成', app_name='AI Ecosystem Core', timeout=5)
        
    except Exception as e: 
        print(f"\n!! [RAG问答] 处理时发生错误: {e}")
    finally:
        with app_controller.lock: 
            app_controller.is_processing = False

# --- AI工具箱 (v16.0 升级版) ---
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
        safe_notification(title='AI 智能回复', message='回复已生成，可直接粘贴！', app_name='AI Ecosystem Core', timeout=4)
    except Exception as e: print(f"!! [智能回复] 调用API时出错: {e}")
    finally:
        with app_controller.lock: app_controller.is_processing = False

def get_ai_analysis(text):
    cleaned_text = clean_text(text)
    prompt = f'''# 角色: 精通中英双语的沟通策略与心理分析专家。
# 待分析内容: “{cleaned_text}”
# 核心任务: 深入分析这段话的真实含义、潜台词，并给出行动建议。
# 输出格式: 请严格按照“1. 真实含义解析 (字面意思, 潜台词) 2. 行动建议 (思维调整, 具体回应)”的结构输出。'''
    try:
        with app_controller.lock: app_controller.is_processing = True
        print(f"\n[文本分析] 正在分析: “{text[:50]}...”")
        response = gemini_model.generate_content(prompt, request_options={'timeout': 120}, stream=True)
        print("\n--- AI分析中... ---\\n")
        full_response_text = ""
        for chunk in response:
            if hasattr(chunk, 'text') and chunk.text:
                full_response_text += chunk.text; print(chunk.text, end="", flush=True)
        print("\n\n--- 分析完成 ---\\n")
        threading.Thread(target=save_log_to_notion, args=("文本分析", text, full_response_text), daemon=True).start()
    except Exception as e: print(f"\n!! [文本分析] 调用API时出错: {e}")
    finally:
        with app_controller.lock: app_controller.is_processing = False

def optimize_social_post(text):
    cleaned_text = clean_text(text)
    prompt = f'''# 任务：深度重塑与双语呈现
将以下内容，重塑为一条具有深度、能引发思考的洞见。同时提供精炼的中文和优雅的英文版本。
# 待处理原文：“{cleaned_text}”
# 输出格式：严格按照“中文:\n[内容]\n\nEnglish:\n[Content]”格式。'''
    try:
        with app_controller.lock: app_controller.is_processing = True
        print(f"\n[内容优化] 正在优化: “{text[:40]}...”")
        response = gemini_model.generate_content(prompt, request_options={'timeout': 60})
        optimized_text = response.text.strip()
        pyperclip.copy(optimized_text)
        print(f"[内容优化] 成功 (已复制):\n---\n{optimized_text}\n---")
        threading.Thread(target=save_log_to_notion, args=("内容优化", text, optimized_text), daemon=True).start()
        safe_notification(title='AI 内容优化', message='优化后的内容已复制！', app_name='AI Ecosystem Core', timeout=4)
    except Exception as e: print(f"!! [内容优化] 时出错: {e}")
    finally:
        with app_controller.lock: app_controller.is_processing = False

def translate_text(text):
    cleaned_text = clean_text(text)
    if re.search(r'[u4e00-u9fa5]', cleaned_text): prompt = f"Translate the following Chinese text to English. Output only the translated text:\n\n{cleaned_text}"
    else: prompt = f"将以下英文内容翻译成中文，只输出翻译后的纯文本:\n\n{cleaned_text}"
    try:
        with app_controller.lock: app_controller.is_processing = True
        print(f"\n[翻译] 正在翻译: “{text[:40]}...”")
        response = gemini_model.generate_content(prompt, request_options={'timeout': 30})
        translated_text = response.text.strip()
        pyperclip.copy(translated_text)
        print(f"[翻译] 成功 (已复制):\n---\n{translated_text}\n---")
        threading.Thread(target=save_log_to_notion, args=("翻译", text, translated_text), daemon=True).start()
        safe_notification(title='AI 翻译', message='翻译结果已复制！', app_name='AI Ecosystem Core', timeout=4)
    except Exception as e: print(f"!! [翻译] 时出错: {e}")
    finally:
        with app_controller.lock: app_controller.is_processing = False

def optimize_communication(text):
    cleaned_text = clean_text(text)
    prompt = f'''# 指令：启动“沟通优化大师”模式
... (rest of prompt)
# 待优化文本
{cleaned_text}
'''
    try:
        with app_controller.lock: app_controller.is_processing = True
        print(f"\n[沟通优化] 正在调用沟通优化大师分析: “{text[:40]}...”")
        response = gemini_model.generate_content(prompt, request_options={'timeout': 120})
        optimized_text = response.text.strip()
        pyperclip.copy(optimized_text)
        print(f"[沟通优化] 优化方案已生成 (已复制):\n---\n{optimized_text}\n---")
        threading.Thread(target=save_log_to_notion, args=("沟通优化", text, optimized_text), daemon=True).start()
        safe_notification(title='AI 沟通优化大师', message='优化方案已生成并复制！', app_name='AI Ecosystem Core', timeout=4)
    except Exception as e: print(f"!! [沟通优化] 时出错: {e}")
    finally:
        with app_controller.lock: app_controller.is_processing = False

# --- 招聘工作流 (v16.0 升级版) ---
@robust_thread_target
def process_clipboard_jd(text):
    with app_controller.lock:
        if app_controller.is_processing: return
        app_controller.is_processing = True
    try:
        print("\n>>>>> (Alt+J) 开始处理剪贴板中的JD文本 <<<<<")
        if not text or len(text.strip()) < 50:
            print("!! [JD处理] 错误：剪贴板内容过短或为空。 "); return
        # NOTE: analyze_and_optimize_jd and create_jd_page_in_notion are missing,
        # as they were part of the old code but not requested to be copied in the
        # same way. For now, we just index the raw text.
        # A more complete implementation would require bringing those functions over.
        print("   -> 正在将原始JD发送给Qdrant进行索引...")
        page_id = str(uuid.uuid4())
        title = f"剪贴板JD {datetime.now().strftime('%H:%M')}"
        knowledge_text = text
        metadata = {"source_db": "job_description", "task_type": "jd_indexing", "source_title": title}
        add_knowledge_to_qdrant("ai_recruitment_assistant", page_id, knowledge_text, metadata)
        print(f"\n>>>>> JD '{title}' 已处理并向量化归档完毕！ <<<<<")
        safe_notification(title='JD处理完成', message=f"职位 '{title}' 已归档", app_name='AI Ecosystem Core', timeout=5)
    finally:
        with app_controller.lock: app_controller.is_processing = False

# ==============================================================================
#      【【【 v16.0 主程序入口 (pynput 热键模型) 】】】
# ==============================================================================
if __name__ == "__main__":
    os.system('clear')
    app_controller = AppController()

    print("=" * 70)
    print("  AI Ecosystem Core v16.0 - Fedora 原生增强版")
    print("=" * 70)
    
    if not setup_api() or not setup_database_and_embedding():
        input("初始化失败，请检查配置和后台服务。按回车退出。")
        sys.exit(1)

    hotkey_map = {
        '<alt>+q': create_hotkey_handler(get_ai_reply),
        '<alt>+w': create_hotkey_handler(get_ai_analysis),
        '<alt>+e': create_hotkey_handler(optimize_social_post),
        '<alt>+r': create_hotkey_handler(translate_text),
        '<alt>+t': create_hotkey_handler(optimize_communication),
        '<alt>+j': create_hotkey_handler(process_clipboard_jd),
        '<alt>+a': run_screenshot_flow,
        '<ctrl>+<alt>+a': run_quick_ocr_flow,
        # A dedicated hotkey for RAG might be useful
        '<alt>+s': create_hotkey_handler(answer_question_with_rag),
        '<alt>+i': create_hotkey_handler(quick_save_to_inbox),
    }
    
    control_hotkey_map = {
        '<alt>+<esc>': app_controller.trigger_exit
    }
    
    print("\n" + "=" * 70)
    print("  [系统就绪] 所有功能已通过热键激活。")
    print("  - Alt+Q: 智能回复")
    print("  - Alt+W: 文本分析")
    print("  - Alt+E: 内容优化")
    print("  - Alt+R: 翻译")
    print("  - Alt+T: 沟通优化")
    print("  - Alt+J: JD处理")
    print("  - Alt+A: 截图分析")
    print("  - Ctrl+Alt+A: 截图OCR")
    print("  - Alt+S: RAG问答")
    print("  - Alt+I: 快速剪藏")
    print("  - Alt+Esc: 退出程序")
    print("=" * 70 + "\n")

    hotkey_listener = keyboard.GlobalHotKeys(hotkey_map)
    control_listener = keyboard.GlobalHotKeys(control_hotkey_map)
    hotkey_listener.start()
    control_listener.start()

    try:
        hotkey_listener.join()
    except KeyboardInterrupt:
        print("\n>> [系统] 检测到手动中断 (Ctrl+C)...")
    finally:
        print("\n>> [系统] 正在安全退出...")
        app_controller.trigger_exit()
        hotkey_listener.stop()
        control_listener.stop()
        print(">> [系统] 已安全退出。")