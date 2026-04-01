# ===================================================================================
#      AI 招聘助理 v15.2 - 流式输出与真实性分析增强版 (向量库修正)
# ===================================================================================
# 版本说明:
# - 【【【 BUG 修复 】】】: 修正了向量数据库的连接方式，恢复为本地文件持久化模式。
# - 【【【 新增功能 】】】:
#   1.  【流式输出】: AI的分析和评估理由将以打字机效果实时显示，无需等待。
#   2.  【最终汇总表】: 所有任务完成后，在末尾生成一个清晰的候选人-职位汇总表。
#   3.  【简历真实性评估】: 移除简历建议，新增对“AI代写可能性”和“经历虚构风险”的评分。
# - 【v15.1 增强容错】: 保留了 AI 模型 JSON 输出错误的自动重试机制。
# - 【【【 Wayland 原生支持 】】】: 彻底移除 Pynput，改为文件监听模式，完美兼容 Wayland。
# - 【与系统集成】: 通过在 GNOME/Fedora 系统设置中配置快捷键来触发脚本。
# - 【根治窗口跳动】: 无任何后台轮询，无焦点窃取问题。
# - 【全功能保留】: 核心分析、Notion 同步等功能全部保留。
# ===================================================================================

import atexit
import signal
import pyperclip
import time
import queue
import google.generativeai as genai
import sys
# PYNPUT 已被彻底移除
import threading
import os
import re
import logging
import json
import notion_client
from datetime import datetime, timezone, timedelta
import hashlib
from notion_client.errors import APIResponseError
import chromadb
from chromadb.config import Settings
import traceback
import tempfile
from pathlib import Path

# --- 新增功能依赖 ---
try:
    from PIL import Image, ImageGrab
    import pytesseract
    PIL_AVAILABLE = True
except ImportError:
    PIL_AVAILABLE = False

# --- 新的热键触发机制：通过文件系统 ---
IPC_DIR = Path.home() / ".ai_assistant_ipc"
TRIGGER_TEXT_FILE = IPC_DIR / "trigger_text"
TRIGGER_IMAGE_FILE = IPC_DIR / "trigger_image"


# --- 0. User Configuration ---
# ===================================================================================
#      【【【  KEY 和 ID 已为您填充好 - 请按需检查  】】】
# --- API Keys ---
API_KEY = "AIzaSyCfOhsqjWI2bUU1QCFBmZf5lpOq3RDGwJk"
NOTION_TOKEN = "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"

# --- Notion Database IDs ---
JD_HUB_DATABASE_ID = "23a584b1cda380ed8d7bceb856c6dc0c"
CANDIDATE_DB_ID = "22a584b1cda3802dbb5dd8e1aba9a967"
CANDIDATE_PROFILE_HUB_DB_ID = "238584b1cda380888c78ee2ca403cd72"
TRAINING_HUB_DATABASE_ID = "231584b1cda380a1927be2ab6f22cf33"
COMPANY_DB_ID = "249584b1cda3808880bdde866f939f60"
# ===================================================================================
# --- Notion Property Names (v13.8 增强版) ---
NOTION_PROPS = {
    "analysis_total_id": "TotalID", "analysis_name": "候选人姓名", "analysis_score": "最高匹配分",
    "analysis_best_position": "最匹配职位", "analysis_reason": "评分理由",
    "analysis_date": "创建时间", "analysis_phone": "联系电话", "analysis_email": "候选人邮箱",
    "analysis_relation_to_company": "关联公司情报",
    "jd_hard_requirements": "硬性门槛", "jd_status": "状态", "jd_title": "职位名称",
    "profile_name": "姓名", "profile_age": "年龄", "profile_gender": "性别",
    "profile_education": "学历", "profile_experience": "岗位经验",
    "profile_core_skills": "核心能力或技能", "profile_current_location": "目前所在地",
    "profile_desired_city": "期望城市", "profile_current_salary": "目前薪资",
    "profile_expected_salary": "期望薪资", "profile_availability": "到岗时间",
    "profile_resume_hash": "简历内容哈希", "profile_relation_to_analysis": "关联分析报告",
    "training_task_title": "训练任务", "training_task_type": "任务类型",
    "training_input": "源数据 (Input)", "training_output": "理想输出 (Output)",
    "training_status": "标注状态", "training_relation_to_candidate": "源链接-候选人中心",
    "comp_name": "公司名称", "comp_relation_to_analysis": "候选人档案", "comp_relation_to_profile": "候选人信息库"
}

# --- System & Model Configuration ---
# ===================================================================================
#  【【【  v15.2 更新: 修改 Prompt 以支持真实性分析  】】】
# ===================================================================================
AI_PROMPT_TEMPLATE = """
# 角色
你是一位经验丰富的AI技术招聘专家和导师，以严格、精准、善于总结著称。你的任务不仅是从简历中提取信息并评估，还要评估其内容的真实性，并从中提炼出可供学习的知识点。

# 核心规则与评分体系
1.  **强制逐项检查**: 对于提供了【硬性门槛】的职位，你必须在`hard_req_breakdown`中对每一项进行独立的“是/否/不明确”评估。
2.  **评分与门槛强绑定**: `hard_req_breakdown` 中只要有任何一项的 "met" 为 "否"，最终的 "score" 就【必须】在 0.0 到 2.0 之间。
3.  **档案提取**: 必须尽可能完整地提取 `profile_data` 中的所有字段。
4.  **真实性评估**: 必须在 `authenticity_assessment` 中对简历的“AI代写可能性”和“经历虚构风险”进行 0-10 分的评估，并给出理由。评分标准：0-3分（低风险/可能性），4-6分（中等），7-10分（高风险/可能性）。
5.  **学习与总结**: 在完成评估后，必须在 `learning_insights` 部分提供有价值的反馈。
6.  **质检**: 如果输入不是简历（例如，只是一段代码、一张图表或普通对话），必须将 `is_resume` 设为 `false`，并将其他所有字段留空。这是关键的过滤步骤。

# 补充上下文 (来自内部人才库)
# 注意: 这是系统自动检索到的相似档案，请用它来辅助你的判断。
{retrieved_context}

# 输入
1.  **职位要求清单 (JDs)**:
    {jd_input}
2.  **输入文本 (候选人简历)**:
    {resume_text}

# 输出格式 (严格遵循此JSON结构)
{{
  "is_resume": true,
  "profile_data": {{
    "name": "...", "email": "...", "phone": "...", "age": null, "gender": "...",
    "education": "...", "work_experience_summary": "...", "core_competencies": "...",
    "current_location": "...", "desired_city": "...", "current_salary": "...",
    "expected_salary": "...", "availability": "..."
  }},
  "evaluation": {{
    "position_analysis": [
      {{"position_title": "...", "score": 0.0, "hard_req_breakdown": [], "reasoning": "..."}}
    ]
  }},
  "authenticity_assessment": {{
      "aigc_probability_score": 0.0,
      "aigc_probability_reason": "...",
      "fabrication_risk_score": 0.0,
      "fabrication_risk_reason": "..."
  }},
  "learning_insights": {{
    "technical_insights": "[从简历中提到的技术栈、项目或行业背景中，总结出1-2个值得学习的技术知识点或行业趋势。例如：'该候选人使用的ClickHouse在实时数据分析场景下表现优异，值得关注。'或'简历中提到的微服务治理方案，特别是服务网格(Istio)的应用，是当前云原生领域的热点。']"
  }}
}}
"""
SAFETY_SETTINGS = [{"category": c, "threshold": "BLOCK_NONE"} for c in ["HARM_CATEGORY_HARASSMENT", "HARM_CATEGORY_HATE_SPEECH", "HARM_CATEGORY_SEXUALLY_EXPLICIT", "HARM_CATEGORY_DANGEROUS_CONTENT"]]
flash_model, ACTIVE_JD_DATA, app_controller, CHROMA_CLIENT, KNOWLEDGE_COLLECTION, IS_RAG_ENABLED = None, {}, None, None, None, False
logging.getLogger('pynput').setLevel(logging.CRITICAL)

# --- 全局任务队列和计数器 ---
task_queue = queue.Queue()
candidate_id_counter = None
# --- 【新增】全局汇总列表 ---
summary_list = []
summary_list_lock = threading.Lock()


class AppController:
    def __init__(self):
        self.should_exit = False
    def trigger_exit(self):
        print("\n>> 收到退出指令，正在准备安全关闭...")
        self.should_exit = True

class ThreadSafeCounter:
    def __init__(self, start_id=0): self.value = start_id; self.lock = threading.Lock()
    def get_next(self):
        with self.lock: self.value += 1; return self.value

def robust_thread_target(func):
    def wrapper(*args, **kwargs):
        try: func(*args, **kwargs)
        except Exception as e: print(f"!!!!\n!! [后台线程错误] 在 '{func.__name__}' 中: {e}\n!!!!"); traceback.print_exc()
    return wrapper

def setup_api():
    global flash_model
    try:
        genai.configure(api_key=API_KEY)
        flash_model = genai.GenerativeModel('models/gemini-2.5-flash')
        print(">> [AI引擎] Gemini 1.5 Flash 模型初始化成功。")
        return True
    except Exception as e:
        print(f"!! [AI引擎] 初始化失败: {e}")
        return False

# ===================================================================================
#  【【【  v15.2 BUG修复: 恢复本地向量数据库连接方式  】】】
# ===================================================================================
def setup_chromadb():
    global CHROMA_CLIENT, KNOWLEDGE_COLLECTION, IS_RAG_ENABLED
    try:
        # 确保通信目录存在
        IPC_DIR.mkdir(exist_ok=True)
        # 定义持久化存储路径
        chroma_path = str(IPC_DIR / "vector_db")
        print(f">> [知识库] 正在连接到本地向量数据库 (路径: {chroma_path})...")
        # 使用 PersistentClient 来连接到本地文件数据库
        CHROMA_CLIENT = chromadb.PersistentClient(path=chroma_path, settings=Settings(anonymized_telemetry=False))
        KNOWLEDGE_COLLECTION = CHROMA_CLIENT.get_or_create_collection(name="ai_ecosystem_core")
        print(f"✅ [知识库] 成功连接【AI生态核心库】！当前库中有 {KNOWLEDGE_COLLECTION.count()} 条记录。")
        IS_RAG_ENABLED = True
    except Exception as e:
        print(f"❌ [知识库] 严重错误：无法连接到本地向量数据库: {e}")
        print("   -> RAG增强功能（如人才激活）将不可用。"); IS_RAG_ENABLED = False

def process_image_with_ocr(image_path: str) -> str | None:
    """使用 OCR 从图片文件中提取文本。"""
    if not PIL_AVAILABLE: return None
    try:
        text = pytesseract.image_to_string(Image.open(image_path), lang='chi_sim+eng')
        return text
    except Exception as e:
        print(f"!! [OCR错误] 处理图片 '{os.path.basename(image_path)}' 失败: {e}")
        return None

def clean_json_response(text: str) -> str:
    match = re.search(r"```json\s*(\{.*\})\s*```", text, re.DOTALL)
    if match: return match.group(1)
    text = text.strip()
    start, end = text.find('{'), text.rfind('}')
    return text[start:end+1] if start != -1 and end != -1 else "{}"

def get_page_content(notion_client_instance, page_id):
    content = []
    try:
        paginator = notion_client.helpers.collect_paginated_api(notion_client_instance.blocks.children.list, block_id=page_id)
        for block in paginator:
            if 'type' in block and block.get(block['type'], {}).get('rich_text'):
                for text_part in block[block['type']]['rich_text']: content.append(text_part.get('plain_text', ''))
        return "\n".join(content)
    except Exception as e: print(f"!! [深度抓取] 读取页面 {page_id} 内容失败: {e}"); return ""

def load_active_jd_from_notion():
    global ACTIVE_JD_DATA
    try:
        print(">> [JD加载器] 正在从Notion同步“有效”JD...")
        notion = notion_client.Client(auth=NOTION_TOKEN, timeout_ms=30000)
        jds = {}
        paginator = notion_client.helpers.collect_paginated_api(notion.databases.query, database_id=JD_HUB_DATABASE_ID, filter={"property": NOTION_PROPS["jd_status"], "select": {"equals": "Active"}})
        active_pages = list(paginator)
        print(f">> [深度抓取] 发现 {len(active_pages)} 个有效职位，开始逐一抓取正文内容...")
        for page in active_pages:
            page_id, props = page.get('id'), page.get('properties', {})
            title = props.get(NOTION_PROPS["jd_title"], {}).get('title', [{}])[0].get('plain_text', f"未知_{page_id}")
            hard_reqs_prop_text = "".join(t.get('plain_text', '') for t in props.get(NOTION_PROPS["jd_hard_requirements"], {}).get('rich_text', [])).strip()
            page_body_text = get_page_content(notion, page_id).strip()
            if hard_reqs_prop_text or page_body_text:
                jds[title] = { "hard_requirements": hard_reqs_prop_text, "main_content": page_body_text }
                print(f"  ✅ 成功抓取: {title}")
            else:
                print(f"  ❌ 抓取失败或内容为空: {title}")
        ACTIVE_JD_DATA = jds
        print(f"✅ [JD加载器] 成功加载 {len(jds)} 个有效职位的完整JD。"); return True
    except Exception as e: print(f"!! [JD加载器] 同步JD时出错: {e}"); return False

def get_current_max_total_id():
    total_id_prop_name = NOTION_PROPS.get("analysis_total_id")
    if not CANDIDATE_DB_ID or not total_id_prop_name: return 0
    try:
        notion = notion_client.Client(auth=NOTION_TOKEN, timeout_ms=30000)
        response = notion.databases.query(database_id=CANDIDATE_DB_ID, sorts=[{"property": total_id_prop_name, "direction": "descending"}], page_size=1)
        if not response or not response.get("results"): return 0
        last_id = response["results"][0].get("properties", {}).get(total_id_prop_name, {}).get("number", 0)
        return last_id if last_id is not None else 0
    except Exception: return 0

def calculate_and_print_scores(parsed_data, candidate_id):
    global summary_list
    candidate_name = parsed_data.get("profile_data", {}).get("name", "未知候选人")
    analysis_list = parsed_data.get("evaluation", {}).get("position_analysis", [])
    for analysis in analysis_list:
        breakdown = analysis.get("hard_req_breakdown", [])
        analysis['hard_req_passed'] = not any(item.get("met") == "否" for item in breakdown)
    print("\n" + "="*70)
    print(f"--- 候选人 [{candidate_id}] “{candidate_name}” 综合筛选结果 ---")
    print(f"| {'职位名称'.ljust(34)} | {'硬性门槛是否通过'.ljust(12)} | {'综合评分'.ljust(10)} |")
    print(f"|{'-'*36}|{'-'*18}|{'-'*15}|")
    sorted_list = sorted(analysis_list, key=lambda x: (x.get('hard_req_passed', False), x.get('score', 0.0)), reverse=True)
    best_position = "无匹配职位"
    if not sorted_list:
        print("| 未找到任何匹配分析。".ljust(72) + "|")
    else:
        best_position = sorted_list[0].get('position_title', '未知职位')
        for item in sorted_list:
            title = item.get('position_title', '未知职位')
            score_str = f"{item.get('score', 0.0):.1f} / 10"
            passed_str = "✅ 通过" if item.get('hard_req_passed', False) else "❌ 不通过"
            print(f"| {title[:34].ljust(34)} | {passed_str.ljust(16)} | {score_str.ljust(10)} |")
    print("="*70)
    parsed_data["evaluation"]["position_analysis"] = sorted_list

    # 【新增】将结果添加到全局汇总列表
    with summary_list_lock:
        summary_list.append({"name": candidate_name, "position": best_position})

    return parsed_data

@robust_thread_target
def write_to_training_hub(resume_text, parsed_data, analysis_page_id, profile_page_id):
    if not TRAINING_HUB_DATABASE_ID: return
    try:
        notion = notion_client.Client(auth=NOTION_TOKEN, timeout_ms=30000)
        title = f"【实时分析】{parsed_data.get('profile_data', {}).get('name', '未知')}"
        output_str = json.dumps(parsed_data, ensure_ascii=False, indent=2)
        props = {
            NOTION_PROPS["training_task_title"]: {"title": [{"text": {"content": title}}]},
            NOTION_PROPS["training_input"]: {"rich_text": [{"type": "text", "text": {"content": resume_text[:1999]}}]},
            NOTION_PROPS["training_output"]: {"rich_text": [{"type": "text", "text": {"content": output_str[:1999]}}]},
            NOTION_PROPS["training_status"]: {"select": {"name": "待审核"}},
        }
        if "training_task_type" in NOTION_PROPS:
             props[NOTION_PROPS["training_task_type"]] = {"select": {"name": "简历分析-RAG版"}}
        relation_id = analysis_page_id or profile_page_id
        if relation_id and "training_relation_to_candidate" in NOTION_PROPS:
             props[NOTION_PROPS["training_relation_to_candidate"]] = {"relation": [{"id": relation_id}]}
        notion.pages.create(parent={"database_id": TRAINING_HUB_DATABASE_ID}, properties={k:v for k,v in props.items() if v})
        print(f"  > [后台任务] 已写入训练中心。")
    except APIResponseError as e:
        print(f"  !! [后台任务] 写入训练中心失败 (Notion API Error): {e.body}")
    except Exception as e:
        print(f"  !! [后台任务] 写入训练中心时发生未知错误: {e}")

@robust_thread_target
def vectorize_profile(profile_page_id, parsed_data):
    if not IS_RAG_ENABLED or not profile_page_id: return
    profile = parsed_data.get('profile_data', {})
    name = profile.get('name', '未知')
    try:
        text = f"候选人姓名: {name}, 学历: {profile.get('education', 'N/A')}, 经验: {profile.get('work_experience_summary', 'N/A')}, 技能: {profile.get('core_competencies', 'N/A')}"
        metadata = {"source_db": "candidate_profile", "source_title": f"候选人档案: {name}", "profile_id": str(profile_page_id)}
        KNOWLEDGE_COLLECTION.upsert(ids=[str(profile_page_id)], documents=[text], metadatas=[metadata])
        print(f"  > [后台任务] 已将 '{name}' 的档案向量化并存入【AI生态核心库】。")
    except Exception as e: print(f"  !! [后台任务] 向量化档案失败: {e}")

@robust_thread_target
def comprehensive_sync_in_background(parsed_data, resume_text, new_id):
    notion = notion_client.Client(auth=NOTION_TOKEN, timeout_ms=60000)
    profile_data = parsed_data.get("profile_data", {})
    analysis_page_id, profile_page_id = None, None
    try:
        name = profile_data.get("name") or "未知候选人"
        phone = profile_data.get("phone") or None
        email = profile_data.get("email") or None
        sorted_analysis = parsed_data.get("evaluation", {}).get("position_analysis", [])
        highest_score_item = sorted_analysis[0] if sorted_analysis else {}
        highest_score = highest_score_item.get('score', 0.0)
        best_position = highest_score_item.get('position_title', "无匹配职位")
        reason_summary = [f"- {item.get('position_title', '未知')} ({item.get('score', 0.0):.1f}分): {item.get('reasoning', '无具体理由')}" for item in sorted_analysis]
        props = {
            NOTION_PROPS["analysis_total_id"]: {"number": new_id},
            NOTION_PROPS["analysis_name"]: {"title": [{"text": {"content": name}}]},
            NOTION_PROPS["analysis_phone"]: {"phone_number": phone},
            NOTION_PROPS["analysis_email"]: {"email": email},
            NOTION_PROPS["analysis_date"]: {"date": {"start": datetime.now(timezone(timedelta(hours=8))).isoformat()}},
            NOTION_PROPS["analysis_score"]: {"number": highest_score},
            NOTION_PROPS["analysis_best_position"]: {"rich_text": [{"text": {"content": best_position}}]},
            NOTION_PROPS["analysis_reason"]: {"rich_text": [{"text": {"content": "\n".join(reason_summary)[:1999]}}]},
        }
        new_analysis_page = notion.pages.create(parent={"database_id": CANDIDATE_DB_ID}, properties={k:v for k,v in props.items() if v})
        analysis_page_id = new_analysis_page['id']
        print(f"  > [后台同步] 已为【第 {new_id} 号】创建分析报告。")
    except Exception as e:
        print(f"!! [后台同步] ID {new_id} 同步分析报告失败: {e}")
        traceback.print_exc()
    try:
        def create_rich_text(value):
            return {"rich_text": [{"text": {"content": str(value)}}]} if value else None
        props = {
            NOTION_PROPS["profile_name"]: {"title": [{"text": {"content": profile_data.get("name") or "未知候选人"}}]},
            NOTION_PROPS["profile_education"]: create_rich_text(profile_data.get("education")),
            NOTION_PROPS["profile_experience"]: create_rich_text(profile_data.get("work_experience_summary")),
            NOTION_PROPS["profile_core_skills"]: create_rich_text(profile_data.get("core_competencies")),
            NOTION_PROPS["profile_current_location"]: create_rich_text(profile_data.get("current_location")),
            NOTION_PROPS["profile_desired_city"]: create_rich_text(profile_data.get("desired_city")),
            NOTION_PROPS["profile_current_salary"]: create_rich_text(profile_data.get("current_salary")),
            NOTION_PROPS["profile_expected_salary"]: create_rich_text(profile_data.get("expected_salary")),
            NOTION_PROPS["profile_availability"]: create_rich_text(profile_data.get("availability")),
            NOTION_PROPS["profile_resume_hash"]: create_rich_text(hashlib.sha256(resume_text.encode('utf-8')).hexdigest()),
        }
        age = profile_data.get("age")
        if age and isinstance(age, (int, float)): props[NOTION_PROPS["profile_age"]] = {"number": age}
        gender = profile_data.get("gender")
        if gender and gender in ["男", "女"]: props[NOTION_PROPS["profile_gender"]] = {"select": {"name": gender}}
        if analysis_page_id: props[NOTION_PROPS["profile_relation_to_analysis"]] = {"relation": [{"id": analysis_page_id}]}

        new_profile_page = notion.pages.create(parent={"database_id": CANDIDATE_PROFILE_HUB_DB_ID}, properties={k: v for k, v in props.items() if v})
        profile_page_id = new_profile_page['id']
        print(f"  > [后台同步] 已为【第 {new_id} 号】创建增强版档案。")
    except Exception as e:
        print(f"!! [后台同步] ID {new_id} 同步档案失败: {e}")
        traceback.print_exc()
    if profile_page_id:
        threading.Thread(target=vectorize_profile, args=(profile_page_id, parsed_data), daemon=True).start()
    threading.Thread(target=write_to_training_hub, args=(resume_text, parsed_data, analysis_page_id, profile_page_id), daemon=True).start()
    print(f"  > [后台同步] 【第 {new_id} 号】候选人所有同步任务已启动。")

def query_knowledge_base(query_text, top_n=3):
    if not IS_RAG_ENABLED: return "内部人才库未启用。"
    try:
        query_snippet = query_text[:1024]
        results = KNOWLEDGE_COLLECTION.query(query_texts=[query_snippet], n_results=top_n)
        if not results or not results.get('documents') or not results['documents'][0]: return "在内部人才库中未找到相关记录。"
        context_str = "以下是内部人才库中可能相关的历史记录：\n"
        for i, doc in enumerate(results['documents'][0]):
            metadata = results['metadatas'][0][i]
            source_title = metadata.get('source_title', '未知来源')
            distance = results['distances'][0][i]
            context_str += f"\n--- 相关记录 {i+1} (相似度: {1-distance:.2%}) ---\n"
            context_str += f"来源: {source_title}\n内容摘要: {doc}\n"
        return context_str.strip()
    except Exception as e:
        print(f"!! [RAG查询错误] 查询内部知识库时出错: {e}")
        return "查询内部人才库时发生错误。"

# ========================================================
#      【【【  v15.2 新增: 流式输出处理函数  】】】
# ========================================================
def stream_print(text, speed=0.01):
    """以打字机效果打印文本"""
    for char in text:
        print(char, end='', flush=True)
        time.sleep(speed)
    print() # 换行

@robust_thread_target
def trigger_smart_analysis(content_input, new_candidate_id):
    resume_text = None
    # 智能判断输入是文件路径还是纯文本
    if os.path.isfile(content_input) and content_input.lower().endswith(('.png', '.jpg', '.jpeg', '.bmp', '.tiff')):
        print(f"  > [内容识别] 检测到图片文件路径，正在进行 OCR...")
        resume_text = process_image_with_ocr(content_input)
        if content_input.startswith(os.path.join(tempfile.gettempdir(), "resume_")):
            try:
                os.remove(content_input)
                print(f"  > [清理] 已删除临时图片文件。")
            except OSError as e:
                print(f"  > [清理] 无法删除临时文件 {os.path.basename(content_input)}: {e}")
    else:
        resume_text = content_input

    if not resume_text or len(resume_text.strip()) < 50:
        print(f">> [预检] ID {new_candidate_id} 内容过短或 OCR 失败，不像简历，已跳过。")
        return

    jd_input_text_parts = []
    for title, data in ACTIVE_JD_DATA.items():
        part = f"## 职位: {title}\n"
        if data.get("hard_requirements"): part += f"【硬性门槛】:\n{data['hard_requirements']}\n"
        if data.get("main_content"): part += f"【其他要求】:\n{data['main_content']}"
        jd_input_text_parts.append(part.strip())
    jd_input_text = "\n\n---\n\n".join(jd_input_text_parts)
    print(f"  > [RAG] 正在查询内部人才库以获取【第 {new_candidate_id} 号】候选人的补充上下文...")
    retrieved_context = query_knowledge_base(resume_text)
    print(f"  > [RAG] 查询完成。")
    final_prompt = AI_PROMPT_TEMPLATE.format(jd_input=jd_input_text, resume_text=resume_text, retrieved_context=retrieved_context)

    # ===================================================================================
    # 【【【 v15.2 更新: 启用流式响应并处理 】】】
    # ===================================================================================
    full_response_text = ""
    parsed_data = None
    max_retries = 3
    for attempt in range(max_retries):
        try:
            print(f"  > [AI分析] 正在向模型发起流式请求... (第 {attempt + 1} 次尝试)")
            # 使用 stream=True 来获取流式响应
            response_stream = flash_model.generate_content(final_prompt, stream=True, generation_config={"response_mime_type": "application/json"}, request_options={"timeout": 180}, safety_settings=SAFETY_SETTINGS)
            
            # --- 流式输出 ---
            print("\n" + "="*28 + " AI 实时分析流 " + "="*28)
            sys.stdout.write("🧠 AI: ")
            sys.stdout.flush()
            
            temp_buffer = ""
            for chunk in response_stream:
                if chunk.text:
                    full_response_text += chunk.text
                    temp_buffer += chunk.text
                    # 打印 chunk 内容
                    sys.stdout.write(chunk.text)
                    sys.stdout.flush()
            print("\n" + "="*70) # 流式输出结束
            # --- 流式输出结束 ---

            cleaned_json_string = clean_json_response(full_response_text)
            if not cleaned_json_string: raise ValueError("AI did not return a valid JSON structure in stream.")
            parsed_data = json.loads(cleaned_json_string)
            break
        except Exception as e:
            print(f"  !! [AI分析警告] 第 {attempt + 1} 次尝试失败。错误: {e}")
            full_response_text = "" # 重置 full_response_text 以便重试
            if attempt < max_retries - 1:
                time.sleep(1)
            else:
                print(f"!! [AI分析失败] ID {new_candidate_id}: 模型在 {max_retries} 次尝试后仍未能返回有效的JSON。")
                traceback.print_exc()
                return
    # ===================================================================================

    if not isinstance(parsed_data, dict):
        print(f"!! [AI分析失败] ID {new_candidate_id}: 模型返回了非预期的顶级数据类型 (应为 dict)，已跳过。")
        return
    if not parsed_data.get("is_resume"):
        print(f">> [AI哨兵] AI判断【第 {new_candidate_id} 号】的输入不是有效简历，已跳过。"); return

    data_with_scores = calculate_and_print_scores(parsed_data, new_candidate_id)
    threading.Thread(target=comprehensive_sync_in_background, args=(data_with_scores, resume_text, new_candidate_id), daemon=True).start()
    candidate_name = data_with_scores.get("profile_data", {}).get("name", "未知候选人")
    print(f"--- ✅【第 {new_candidate_id} 号】候选人 “{candidate_name}” 分析完毕 (数据后台同步中...) ---")

    # ========================================================
    #      【【【 v15.2 更新: 输出真实性评估和学习总结 】】】
    # ========================================================
    auth_assessment = parsed_data.get("authenticity_assessment", {})
    learning_insights = parsed_data.get("learning_insights", {})

    if auth_assessment or learning_insights:
        print("\n" + "="*28 + " 本次分析学习总结 " + "="*28)
        if auth_assessment:
            aigc_score = auth_assessment.get("aigc_probability_score", "N/A")
            aigc_reason = auth_assessment.get("aigc_probability_reason", "无")
            fab_score = auth_assessment.get("fabrication_risk_score", "N/A")
            fab_reason = auth_assessment.get("fabrication_risk_reason", "无")
            print(f"🕵️【简历真实性评估】")
            stream_print(f"  - AI代写可能性: {aigc_score}/10分。理由: {aigc_reason}")
            stream_print(f"  - 经历虚构风险: {fab_score}/10分。理由: {fab_reason}\n")

        if learning_insights:
            insights = learning_insights.get("technical_insights", "无").strip()
            print(f"💡【技术与行业洞察】")
            stream_print(insights)
        
        print("="*70)
    # ========================================================

def consumer_worker(task_queue, counter):
    while not app_controller.should_exit:
        try:
            content_input = task_queue.get(timeout=1)
            if content_input is None:
                break
            new_id = counter.get_next()
            print(f"\n--- 正在分析【第 {new_id} 号】候选人 ---")
            trigger_smart_analysis(content_input, new_id)
            task_queue.task_done()
        except queue.Empty:
            continue
        except Exception as e:
            print(f"!! [消费者线程错误]: {e}")
            traceback.print_exc()

def is_likely_resume_text(text):
    keywords = [
        "简历", "姓名", "电话", "邮箱", "教育", "学历", "经验", "背景",
        "项目", "技能", "求职", "期望", "工作经历", "教育背景", "联系方式", "实习"
    ]
    if len(text) < 50 or len(text) > 30000: return False
    return sum(1 for keyword in keywords if keyword in text) >= 3

def process_clipboard_image():
    print(f"\n>> [图片哨兵] 收到图片处理信号，正在读取剪贴板图片...")
    if not PIL_AVAILABLE:
        print("   -> !! [错误] Pillow 库未安装，无法处理图片。")
        return
    try:
        image = ImageGrab.grabclipboard()
        if isinstance(image, Image.Image):
            with tempfile.NamedTemporaryFile(delete=False, suffix=".png", prefix="resume_") as tmp:
                image.save(tmp.name, "PNG")
                task_queue.put(tmp.name)
            print(f"   -> ✅ 图片已获取并加入处理队列！(队列现有 {task_queue.qsize()} 个任务)")
        else:
            print("   -> 📋 剪贴板中未发现图片。")
    except Exception as e:
        print(f"   -> !! [错误] 无法从剪贴板获取图片: {e}")

def process_clipboard_text():
    print(f"\n>> [文本哨兵] 收到文本处理信号，正在读取剪贴板文本...")
    try:
        current_text = pyperclip.paste().strip()
        if current_text and is_likely_resume_text(current_text):
            task_queue.put(current_text)
            print(f"   -> ✅ 发现疑似简历，已加入处理队列！(队列现有 {task_queue.qsize()} 个任务)")
        elif not current_text:
            print("   -> 📋 剪贴板为空。")
        else:
            print("   -> 📋 剪贴板内容过短或不像简历，已忽略。")
    except Exception as e:
        print(f"   -> !! [错误] 无法从剪贴板获取文本: {e}")

# ========================================================
#      【【【 v15.2 新增: 打印最终汇总表的函数 】】】
# ========================================================
def print_final_summary():
    global summary_list
    with summary_list_lock:
        if not summary_list:
            print("\n>> 本次运行未分析任何候选人。")
            return
        
        print("\n\n" + "="*25 + " 本次运行最终汇总 " + "="*25)
        print(f"| {'候选人姓名'.ljust(20)} | {'最匹配职位'.ljust(43)} |")
        print(f"|{'-'*22}|{'-'*45}|")
        for item in summary_list:
            name = item.get('name', 'N/A')
            position = item.get('position', 'N/A')
            print(f"| {name[:20].ljust(20)} | {position[:43].ljust(43)} |")
        print("="*70)


def main():
    global app_controller, candidate_id_counter, summary_list
    app_controller = AppController()
    
    # 创建用于进程间通信的目录
    IPC_DIR.mkdir(exist_ok=True)
    # 清理旧的触发文件（以防上次异常退出）
    if TRIGGER_TEXT_FILE.exists(): TRIGGER_TEXT_FILE.unlink()
    if TRIGGER_IMAGE_FILE.exists(): TRIGGER_IMAGE_FILE.unlink()
    
    os.system('cls' if os.name == 'nt' else 'clear')
    print("="*10 + " AI 招聘助理 v15.2 - 流式输出与真实性分析版 " + "="*10)
    print(">> 系统启动：正在初始化...")
    print("-" * 70)

    if not PIL_AVAILABLE:
        print("!! [警告] Pillow 库未安装或不完整，图片处理功能将不可用。")
        print("   -> 请运行 'pip install --upgrade Pillow pytesseract'")

    if not setup_api() or not load_active_jd_from_notion():
        input("系统核心初始化失败，请检查API KEY/DB ID或网络连接后重试。按回车退出。"); sys.exit(1)

    # 在API和JD加载后，再初始化数据库
    setup_chromadb()

    candidate_id_counter = ThreadSafeCounter(start_id=get_current_max_total_id())

    NUM_WORKERS = 8
    workers = []
    print(f"\n>> [系统] 正在启动 {NUM_WORKERS} 个后台涡轮分析工作线程...")
    for _ in range(NUM_WORKERS):
        thread = threading.Thread(target=consumer_worker, args=(task_queue, candidate_id_counter), daemon=True)
        thread.start()
        workers.append(thread)

    print("\n" + "="*70)
    print("  [系统就绪] 后台服务已启动，正在监听信号...\n")
    print("  请转到您的 Fedora/GNOME 系统设置中，配置自定义快捷键。")
    print("  - 分析【文本】简历:     快捷键命令 -> touch ~/.ai_assistant_ipc/trigger_text")
    print("  - 分析【图片】简历:     快捷键命令 -> touch ~/.ai_assistant_ipc/trigger_image")
    print("\n  按 Ctrl+C 即可安全退出程序。")
    print("="*70)

    try:
        while not app_controller.should_exit:
            if TRIGGER_TEXT_FILE.exists():
                process_clipboard_text()
                TRIGGER_TEXT_FILE.unlink()

            if TRIGGER_IMAGE_FILE.exists():
                process_clipboard_image()
                TRIGGER_IMAGE_FILE.unlink()
            
            time.sleep(0.5)
    except KeyboardInterrupt:
        app_controller.trigger_exit()
    finally:
        print("\n>> AI 招聘助理正在关闭，请稍候...")
        
        # 等待队列中的所有任务完成
        print(">> 正在等待现有分析任务完成...")
        task_queue.join()

        # 发送停止信号
        for _ in range(NUM_WORKERS):
            task_queue.put(None)

        print(">> 正在等待所有后台线程退出...")
        for worker in workers:
            worker.join()
        
        # 打印最终的汇总表
        print_final_summary()
        
        print("✅ AI 招聘助理已安全关闭。")


if __name__ == "__main__":
    main()