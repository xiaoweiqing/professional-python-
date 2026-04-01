# ===================================================================================
# AI 招聘助理 v21.3 - 智能仲裁 & 深度汇总 & 本地持久化缓存版
# ===================================================================================
# 版本说明:
# - 【【【 新增核心功能: 本地持久化缓存 】】】:
#   1. 新增 analysis_cache.json 文件，用于在本地永久保存所有分析结果。
#   2. 程序启动时，会自动加载所有历史分析记录到内存中。
#   3. 解决了关闭命令行再开启后，浏览器插件显示“未分析”的核心问题。
# - v21.2 的所有功能 (深度汇总报告、智能仲裁等) 均被完整保留。
# ===================================================================================
import re  # 用于清理文本格式
from datetime import datetime # 用于生成带时间戳的文件名
import os
import shutil
import threading
if 'all_proxy' in os.environ: del os.environ['all_proxy']
if 'ALL_PROXY' in os.environ: del os.environ['ALL_PROXY']
import asyncio
import hashlib
import json
import logging
import re
import sys
import tempfile
import time
import traceback
import unicodedata
import uuid
from datetime import datetime, timezone, timedelta
from pathlib import Path

import google.generativeai as genai
import notion_client
from notion_client.errors import APIResponseError

try:
    from watchdog.observers import Observer
    from watchdog.events import FileSystemEventHandler
    WATCHDOG_AVAILABLE = True
except ImportError:
    WATCHDOG_AVAILABLE = False

try:
    from qdrant_client import AsyncQdrantClient, models
    from sentence_transformers import SentenceTransformer
    QDRANT_AVAILABLE = True
except ImportError:
    QDRANT_AVAILABLE = False

try:
    from PIL import Image, ImageGrab
    import pytesseract
    PIL_AVAILABLE = True
except ImportError:
    PIL_AVAILABLE = False

# --- 路径定义 ---
IPC_DIR = Path.home() / ".ai_assistant_ipc"
INBOX_DIR = IPC_DIR / "inbox"
ARCHIVE_DIR = IPC_DIR / "archive"
SUMMARY_REPORT_DIR = Path(__file__).resolve().parent / "所有汇总报告"
# <--- 第1处新增: 定义本地缓存文件路径 --->
ANALYSIS_CACHE_FILE = IPC_DIR / "analysis_cache.json"

# --- 配置区 (请确保这里是你的真实信息) ---
API_KEY = "AIzaSyCNWHOWu4PdJkUsTrjVvP_pwa95AkLiSV0"
NOTION_TOKEN = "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"
JD_HUB_DATABASE_ID = "23a584b1cda380ed8d7bceb856c6dc0c"
CANDIDATE_DB_ID = "22a584b1cda3802dbb5dd8e1aba9a967"
CANDIDATE_PROFILE_HUB_DB_ID = "238584b1cda380888c78ee2ca403cd72"
TRAINING_HUB_DATABASE_ID = "231584b1cda380a1927be2ab6f22cf33"
COMPANY_DB_ID = "249584b1cda3808880bdde866f939f60"

NOTION_PROPS = {
    "analysis_total_id": "TotalID", "analysis_name": "候选人姓名", "analysis_score": "最高匹配分",
    "analysis_best_position": "最匹配职位", "analysis_reason": "评分理由",
    "analysis_date": "创建时间", "analysis_phone": "联系电话", "analysis_email": "候选人邮箱",
    "analysis_relation_to_company": "关联公司情报", "jd_hard_requirements": "硬性门槛", "jd_status": "状态",
    "jd_title": "职位名称", "profile_name": "姓名", "profile_age": "年龄", "profile_gender": "性别",
    "profile_education": "学历", "profile_experience": "岗位经验", "profile_core_skills": "核心能力或技能",
    "profile_current_location": "目前所在地", "profile_desired_city": "期望城市", "profile_current_salary": "目前薪资",
    "profile_expected_salary": "期望薪资", "profile_availability": "到岗时间", "profile_resume_hash": "简历内容哈希",
    "profile_relation_to_analysis": "关联分析报告", "training_task_title": "训练任务", "training_task_type": "任务类型",
    "training_input": "源数据 (Input)", "training_output": "理想输出 (Output)", "training_status": "标注状态",
    "training_relation_to_candidate": "源链接-候选人中心", "comp_name": "公司名称",
    "comp_relation_to_analysis": "候选人档案", "comp_relation_to_profile": "候选人信息库"
}
class Colors:
    """ ANSI color codes for terminal output """
    RESET = '\033[0m'
    BOLD = '\033[1m'
    GREEN = '\033[92m'
    YELLOW = '\033[93m'
    RED = '\033[91m'
    CYAN = '\033[96m'
    MAGENTA = '\033[95m'

AI_PROMPT_TEMPLATE = """
角色
你是一位顶级的AI技术猎头，同时扮演三个角色：【严格的筛选官】、【宏观的战略顾问】和【最终的决策官】。

---
第一部分：作为【严格的筛选官】
---
# 核心规则
1.  **强制逐项检查**: 对于每个职位的【硬性门槛】，必须在`hard_req_breakdown`中对每一项进行独立的“是/否/不明确”评估。
2.  **评分与门槛强绑定**: `hard_req_breakdown` 中只要有任何一项的 "met" 为 "否"，最终的 "score" 就【必须】在 0.0 到 2.0 之间。
3.  **档案提取**: 必须尽可能完整地提取 `profile_data` 中的所有字段。
4.  **真实性评估**: 必须在 `authenticity_assessment` 中对简历的“AI代写可能性”和“经历虚构风险”进行 0-10 分的评估。理由(reason)部分【必须保持一句话以内的极度精简】。

---
第二部分：作为【宏观的战略顾问】
---
# 核心规则
在 `talent_assessment` 部分，跳出具体职位的条条框框，用简洁、精炼的语言完成以下两个维度的宏观分析：
1.  **market_competitiveness**: 综合候选人的年龄、经验、技能栈和稳定性，判断其在当前市场上的稀缺度和价值。分类为：【普通人才】、【优质人才】、【稀缺人才】、【顶尖人才】之一，并给出核心理由。
2.  **learnable_insights**: 从候选人的职业发展路径、技能组合或项目经验中，提炼出1-2个最值得招聘团队学习的、具有启发性的点。如果没有，则明确指出“无特别之处”。

---
第三部分：作为【最终的决策官】
---
# 核心规则
在 `talent_assessment.recommendation` 字段中，你必须**同时参考**前面两个角色的分析结果，给出一个**经过权衡的、最终的、可执行的推进建议**。
-   **如果出现矛盾**（例如，候选人整体价值很高，但未通过某个职位的硬性门槛），你**必须**明确指出这种矛盾，并给出你的最终裁决。
-   **示例1 (无矛盾)**: "【建议立即推进】 - 候选人完美匹配'资深工程师'职位的所有硬性要求，且其市场稀缺性高，建议优先面试。"
-   **示例2 (有矛盾，最终裁决为推荐)**: "【建议破格推进面试】 - **尽管**候选人未完全满足'资深AI智能体工程师'关于特定工具的硬性要求，但其展现的【稀缺人才】特质、强大的工程背景和快速转型能力，足以构成破格理由。建议面试时重点考察其相关技能的学习潜力。"
-   **示例3 (有矛盾，最终裁决为不推荐)**: "【建议作为人才储备】 - 候选人是【优质人才】，潜力巨大。**但**其目前与我们核心岗位'大模型算法工程师'的硬性要求差距过大，直接推进风险较高。建议保持联系，待其相关经验更丰富后再行考虑。"

补充上下文 (来自内部人才库)
{retrieved_context}

输入
职位要求清单 (JDs): 
{jd_input}

输入文本 (候选人简历): 
{resume_text}

输出格式 (严格遵循此JSON结构)
{{
    "is_resume": true,
    "profile_data": {{
        "name":"...", "email":"...", "phone":"...", "age":null, "gender":"...", "education":"...", "work_experience_summary":"...", "core_competencies":"...", "current_location":"...", "desired_city":"...", "current_salary":"...", "expected_salary":"...", "availability":"..."
    }},
    "evaluation": {{
        "position_analysis": [
            {{
                "position_title":"...",
                "score":0.0,
                "hard_req_breakdown":[],
                "reasoning":"..."
            }}
        ]
    }},
    "authenticity_assessment": {{
        "aigc_probability_score":0.0,
        "aigc_probability_reason":"...",
        "fabrication_risk_score":0.0,
        "fabrication_risk_reason":"..."
    }},
    "talent_assessment": {{
        "market_competitiveness": "...",
        "recommendation": "...",
        "learnable_insights": "..."
    }}
}}
"""

SAFETY_SETTINGS = [
    {"category": c, "threshold": "BLOCK_NONE"} for c in [
        "HARM_CATEGORY_HARASSMENT", "HARM_CATEGORY_HATE_SPEECH", 
        "HARM_CATEGORY_SEXUALLY_EXPLICIT", "HARM_CATEGORY_DANGEROUS_CONTENT"
    ]
]

flash_model, ACTIVE_JD_DATA, app_controller, IS_RAG_ENABLED = None, {}, None, False
QDRANT_CLIENT: AsyncQdrantClient = None
EMBEDDING_MODEL: SentenceTransformer = None
QDRANT_COLLECTION_NAME = "ai_recruitment_hub_v2"

task_queue = asyncio.Queue()
candidate_id_counter = None
summary_list = []
summary_list_lock = asyncio.Lock()

all_analysis_results = []
all_analysis_results_lock = asyncio.Lock()
# <--- 第2处新增: 为本地缓存文件操作添加一个锁 --->
cache_lock = asyncio.Lock()

# <--- 第3处新增: 从本地缓存加载和保存数据的函数 --->
def load_analysis_cache():
    """程序启动时调用，从本地文件加载历史数据到内存"""
    global all_analysis_results
    try:
        if ANALYSIS_CACHE_FILE.exists():
            with open(ANALYSIS_CACHE_FILE, 'r', encoding='utf-8') as f:
                all_analysis_results = json.load(f)
            print(f"✅ [本地缓存] 成功加载 {len(all_analysis_results)} 条历史分析记录。")
        else:
            print(">> [本地缓存] 未找到缓存文件，本次将创建新缓存。")
            all_analysis_results = []
    except (json.JSONDecodeError, IOError) as e:
        print(f"❌ [本地缓存] 读取缓存文件失败: {e}。将从零开始。")
        all_analysis_results = []

async def save_analysis_to_cache_async(new_result):
    """每次分析成功后调用，将新结果追加到本地文件"""
    async with cache_lock:
        current_data = []
        try:
            # 先读取现有数据
            if ANALYSIS_CACHE_FILE.exists() and ANALYSIS_CACHE_FILE.stat().st_size > 0:
                with open(ANALYSIS_CACHE_FILE, 'r', encoding='utf-8') as f:
                    current_data = json.load(f)
            
            # 追加新数据并写回
            current_data.append(new_result)
            with open(ANALYSIS_CACHE_FILE, 'w', encoding='utf-8') as f:
                json.dump(current_data, f, ensure_ascii=False, indent=2)
        except Exception as e:
            print(f"❌ [本地缓存] 写入缓存文件时出错: {e}")

class AppController:
    def __init__(self): self.should_exit = False
    def trigger_exit(self):
        print("\n>> 收到退出指令，正在准备安全关闭...")
        self.should_exit = True

class AsyncSafeCounter:
    def __init__(self, start_id=0): self.value = start_id; self.lock = asyncio.Lock()
    async def get_next(self):
        async with self.lock: self.value += 1; return self.value

def setup_api():
    global flash_model
    try:
        genai.configure(api_key=API_KEY)
        flash_model = genai.GenerativeModel('models/gemini-2.5-flash', generation_config={"response_mime_type": "application/json"})
        print(">> [AI引擎] Gemini 1.5 Flash 模型初始化成功。")
        return True
    except Exception as e: print(f"!! [AI引擎] 初始化失败: {e}"); return False

async def setup_qdrant_async():
    global QDRANT_CLIENT, EMBEDDING_MODEL, IS_RAG_ENABLED
    if not QDRANT_AVAILABLE:
        print("❌ [知识库] 严重错误: qdrant-client 或 sentence-transformers 未安装。")
        IS_RAG_ENABLED = False; return
    try:
        print(">> [知识库] 正在加载本地 embedding 模型...")
        EMBEDDING_MODEL = SentenceTransformer('paraphrase-multilingual-MiniLM-L12-v2')
        vector_size = EMBEDDING_MODEL.get_sentence_embedding_dimension()
        print(f"✅ [知识库] Embedding 模型加载成功，向量维度: {vector_size}。")
        print(">> [知识库] 正在连接到 Qdrant 服务 (localhost:6333)...")
        QDRANT_CLIENT = AsyncQdrantClient(host="localhost", port=6333)
        collection_exists = await QDRANT_CLIENT.collection_exists(collection_name=QDRANT_COLLECTION_NAME)
        if not collection_exists:
            print(f">> [知识库] 集合 '{QDRANT_COLLECTION_NAME}' 不存在，正在创建...")
            await QDRANT_CLIENT.create_collection(
                collection_name=QDRANT_COLLECTION_NAME,
                vectors_config=models.VectorParams(size=vector_size, distance=models.Distance.COSINE)
            )
        count = await QDRANT_CLIENT.count(collection_name=QDRANT_COLLECTION_NAME, exact=True)
        print(f"✅ [知识库] 成功连接到 Qdrant！当前库中有 {count.count} 条记录。")
        IS_RAG_ENABLED = True
    except Exception as e:
        print(f"❌ [知识库] 严重错误: 无法连接到 Qdrant: {e}")
        IS_RAG_ENABLED = False

def get_text_embedding(text: str):
    if not EMBEDDING_MODEL: return None
    return EMBEDDING_MODEL.encode(text, convert_to_tensor=False).tolist()

async def get_page_content_async(notion, page_id):
    content, has_more, start_cursor = [], True, None
    try:
        while has_more:
            response = await notion.blocks.children.list(block_id=page_id, start_cursor=start_cursor)
            for block in response.get("results", []):
                if 'type' in block and block.get(block['type'], {}).get('rich_text'):
                    for text_part in block[block['type']]['rich_text']:
                        content.append(text_part.get('plain_text', ''))
            has_more, start_cursor = response.get("has_more"), response.get("next_cursor")
        return "\n".join(content)
    except Exception as e: print(f"!! [深度抓取] 读取页面 {page_id} 内容失败: {e}"); return ""

async def load_active_jd_from_notion_async():
    global ACTIVE_JD_DATA
    try:
        print(">> [JD加载器] 正在从Notion同步“有效”JD...")
        async with notion_client.AsyncClient(auth=NOTION_TOKEN, timeout_ms=30000) as notion:
            has_more, start_cursor, active_pages = True, None, []
            while has_more:
                response = await notion.databases.query(
                    database_id=JD_HUB_DATABASE_ID,
                    filter={"property": NOTION_PROPS["jd_status"], "select": {"equals": "Active"}},
                    start_cursor=start_cursor
                )
                active_pages.extend(response.get("results", []))
                has_more, start_cursor = response.get("has_more"), response.get("next_cursor")
            
            print(f">> [深度抓取] 发现 {len(active_pages)} 个有效职位，开始逐一抓取正文内容...")
            tasks = [get_page_content_async(notion, page['id']) for page in active_pages]
            all_contents = await asyncio.gather(*tasks)

            jds = {}
            for page, page_body_text in zip(active_pages, all_contents):
                props = page.get('properties', {})
                title = props.get(NOTION_PROPS["jd_title"], {}).get('title', [{}])[0].get('plain_text', f"未知_{page['id']}")
                hard_reqs = "".join(t.get('plain_text', '') for t in props.get(NOTION_PROPS["jd_hard_requirements"], {}).get('rich_text', [])).strip()
                if hard_reqs or page_body_text:
                    jds[title] = {"hard_requirements": hard_reqs, "main_content": page_body_text.strip()}
                    print(f"  ✅ 成功抓取: {title}")
            
            ACTIVE_JD_DATA = jds
            print(f"✅ [JD加载器] 成功加载 {len(jds)} 个有效职位的完整JD。"); return True
    except Exception as e: print(f"!! [JD加载器] 同步JD时出错: {e}"); return False

async def get_current_max_total_id_async():
    total_id_prop = NOTION_PROPS.get("analysis_total_id")
    if not CANDIDATE_DB_ID or not total_id_prop: return 0
    try:
        async with notion_client.AsyncClient(auth=NOTION_TOKEN, timeout_ms=30000) as notion:
            response = await notion.databases.query(
                database_id=CANDIDATE_DB_ID,
                sorts=[{"property": total_id_prop, "direction": "descending"}],
                page_size=1
            )
            results = response.get("results")
            if not results: return 0
            last_id = results[0].get("properties", {}).get(total_id_prop, {}).get("number", 0)
            return last_id if last_id is not None else 0
    except Exception: return 0

def clean_json_response(text: str) -> str:
    match = re.search(r"```json\s*(\{.*\})\s*```", text, re.DOTALL)
    if match: return match.group(1)
    text = text.strip()
    start, end = text.find('{'), text.rfind('}')
    return text[start:end+1] if start != -1 and end != -1 else "{}"

def clean_text(input_text: str) -> str:
    if not isinstance(input_text, str): return ""
    text = unicodedata.normalize('NFKC', input_text)
    text = ''.join(ch for ch in text if unicodedata.category(ch)[0] != 'C' or ch in '\n\r\t')
    text = re.sub(r'[ \t]+', ' ', text)
    text = re.sub(r'\n\s*\n', '\n\n', text)
    return text.strip()

async def calculate_and_print_scores(parsed_data, candidate_id):
    if not isinstance(parsed_data, dict):
        print(f"!! [评分错误] ID {candidate_id}: AI返回的数据不是有效的字典格式，无法评分。")
        return None

    candidate_name = parsed_data.get("profile_data", {}).get("name", "未知候选人")
    evaluation_dict = parsed_data.get("evaluation")
    
    if not isinstance(evaluation_dict, dict):
        print(f"!! [评分警告] ID {candidate_id}: 'evaluation' 字段不是字典，而是 {type(evaluation_dict).__name__}。")
        if isinstance(evaluation_dict, list) and evaluation_dict and isinstance(evaluation_dict[0], dict):
            parsed_data["evaluation"] = evaluation_dict[0]
            evaluation_dict = parsed_data["evaluation"]
            print(f"   -> [自动修正] 已将 'evaluation' 从列表修正为字典。")
        else:
            print(f"!! [评分错误] ID {candidate_id}: 无法从非标准格式中恢复 'evaluation' 数据。将使用空评估。")
            parsed_data["evaluation"] = {}
            evaluation_dict = parsed_data["evaluation"]

    analysis_list = evaluation_dict.get("position_analysis", [])
    
    if not isinstance(analysis_list, list):
        print(f"!! [评分错误] ID {candidate_id}: 'position_analysis' 字段不是列表格式。")
        analysis_list = []

    for analysis in analysis_list:
        if not isinstance(analysis, dict): continue
        breakdown = analysis.get("hard_req_breakdown", [])
        analysis['hard_req_passed'] = not any(item.get("met") == "否" for item in breakdown)

    print("\n" + "="*70)
    print(f"--- 候选人 [{candidate_id}] “{candidate_name}” 综合筛选结果 ---")
    print(f"| {'职位名称'.ljust(34)} | {'硬性门槛是否通过'.ljust(12)} | {'综合评分'.ljust(10)} |")
    print(f"|{'-'*36}|{'-'*18}|{'-'*15}|")

    sorted_list = sorted(
        [a for a in analysis_list if isinstance(a, dict)], 
        key=lambda x: (x.get('hard_req_passed', False), x.get('score', 0.0)), 
        reverse=True
    )
    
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
    
    async with summary_list_lock:
        summary_list.append({"name": candidate_name, "position": best_position})
        
    parsed_data['analysis_time'] = datetime.now().strftime("%Y-%m-%d %H:%M")
    
    # 将新结果同时添加到内存列表和本地缓存中
    async with all_analysis_results_lock:
        all_analysis_results.append(parsed_data)
    
    # <--- 新增的唯一调用点: 异步保存到本地缓存文件 --->
    asyncio.create_task(save_analysis_to_cache_async(parsed_data))
        
    return parsed_data
def stream_print(text, speed=0.005):
    pattern = re.compile(r"(【[^】]+】)")
    parts = pattern.split(text)
    for part in parts:
        if pattern.match(part):
            colored_part = f"{Colors.BOLD}{Colors.MAGENTA}{part}{Colors.RESET}"
            for char in colored_part:
                print(char, end='', flush=True)
                time.sleep(0.001)
        else:
            for char in part:
                print(char, end='', flush=True)
                time.sleep(speed)
    print()

async def write_to_training_hub_async(resume_text, parsed_data, analysis_page_id, profile_page_id):
    if not TRAINING_HUB_DATABASE_ID or not isinstance(parsed_data, dict): return
    try:
        async with notion_client.AsyncClient(auth=NOTION_TOKEN, timeout_ms=30000) as notion:
            title = f"【实时分析】{parsed_data.get('profile_data', {}).get('name', '未知')}"
            output_str = json.dumps(parsed_data, ensure_ascii=False, indent=2)
            
            # --- 【核心修改点】 ---
            # 将切片从 [:1999] 修改为 [:2000]，确保精确符合 Notion API ≤ 2000 的要求
            input_text_safe = resume_text[:2000]
            output_text_safe = output_str[:2000]
            # --- 【修改结束】 ---

            props = {
                NOTION_PROPS["training_task_title"]: {"title": [{"text": {"content": title}}]},
                # 使用处理过的安全文本
                NOTION_PROPS["training_input"]: {"rich_text": [{"type": "text", "text": {"content": input_text_safe}}]},
                NOTION_PROPS["training_output"]: {"rich_text": [{"type": "text", "text": {"content": output_text_safe}}]},
                NOTION_PROPS["training_status"]: {"select": {"name": "待审核"}},
            }
            if "training_task_type" in NOTION_PROPS: 
                props[NOTION_PROPS["training_task_type"]] = {"select": {"name": "简历分析-RAG版"}}
            
            relation_id = analysis_page_id or profile_page_id
            if relation_id and "training_relation_to_candidate" in NOTION_PROPS:
                props[NOTION_PROPS["training_relation_to_candidate"]] = {"relation": [{"id": relation_id}]}

            await notion.pages.create(
                parent={"database_id": TRAINING_HUB_DATABASE_ID},
                properties={k:v for k,v in props.items() if v}
            )
            print(f"  > [后台任务] 已写入训练中心。")
    except APIResponseError as e:
        # 增加针对性的错误捕获，可以更清晰地看到问题
        print(f"  !! [后台任务] 写入训练中心失败 (Notion API Error): {e}")
    except Exception as e: 
        print(f"  !! [后台任务] 写入训练中心失败 (General Error): {e}")

async def vectorize_profile_async(profile_page_id, parsed_data):
    if not IS_RAG_ENABLED or not profile_page_id or not isinstance(parsed_data, dict): return
    
    profile = parsed_data.get('profile_data', {})
    name = profile.get('name', '未知')
    try:
        loop = asyncio.get_running_loop()
        text_to_embed = f"候选人姓名: {name}, 学历: {profile.get('education', 'N/A')}, 经验: {profile.get('work_experience_summary', 'N/A')}, 技能: {profile.get('core_competencies', 'N/A')}"
        vector = await loop.run_in_executor(None, get_text_embedding, text_to_embed)
        if vector is None: return
        
        point_id = str(uuid.uuid4())
        await QDRANT_CLIENT.upsert(
            collection_name=QDRANT_COLLECTION_NAME,
            points=[models.PointStruct(
                id=point_id, 
                vector=vector, 
                payload={
                    "source_db": "candidate_profile", 
                    "source_title": f"候选人档案: {name}", 
                    "profile_id": str(profile_page_id), 
                    "text": text_to_embed
                }
            )],
            wait=True
        )
        print(f"  > [后台任务] 已将 '{name}' 的档案向量化并存入 Qdrant。")
    except Exception as e: print(f"  !! [后台任务] 向量化档案失败: {e}")

async def comprehensive_sync_in_background_async(parsed_data, resume_text, new_id):
    if not isinstance(parsed_data, dict): return
    
    profile_data = parsed_data.get("profile_data", {})
    analysis_page_id, profile_page_id = None, None

    async with notion_client.AsyncClient(auth=NOTION_TOKEN, timeout_ms=60000) as notion:
        try:
            name = profile_data.get("name") or "未知候选人"
            phone, email = profile_data.get("phone"), profile_data.get("email")
            
            sorted_analysis = parsed_data.get("evaluation", {}).get("position_analysis", [])
            highest_item = sorted_analysis[0] if isinstance(sorted_analysis, list) and sorted_analysis else {}
            reason_summary = [f"- {item.get('position_title', '未知')} ({item.get('score', 0.0):.1f}分): {item.get('reasoning', '无')}" for item in sorted_analysis if isinstance(item, dict)]

            props = {
                NOTION_PROPS["analysis_total_id"]: {"number": new_id},
                NOTION_PROPS["analysis_name"]: {"title": [{"text": {"content": name}}]},
                NOTION_PROPS["analysis_phone"]: {"phone_number": phone},
                NOTION_PROPS["analysis_email"]: {"email": email},
                NOTION_PROPS["analysis_date"]: {"date": {"start": datetime.now(timezone(timedelta(hours=8))).isoformat()}},
                NOTION_PROPS["analysis_score"]: {"number": highest_item.get('score', 0.0)},
                NOTION_PROPS["analysis_best_position"]: {"rich_text": [{"text": {"content": highest_item.get('position_title', "无")}}]},
                NOTION_PROPS["analysis_reason"]: {"rich_text": [{"text": {"content": "\n".join(reason_summary)[:1999]}}]},
            }
            new_analysis_page = await notion.pages.create(
                parent={"database_id": CANDIDATE_DB_ID},
                properties={k:v for k,v in props.items() if v}
            )
            analysis_page_id = new_analysis_page['id']
            print(f"  > [后台同步] 已为【第 {new_id} 号】创建分析报告。")
        except Exception as e: print(f"!! [后台同步] ID {new_id} 同步分析报告失败: {e}")

        try:
            def create_rich_text(v): return {"rich_text": [{"text": {"content": str(v)}}]} if v else None
            props = {
                NOTION_PROPS["profile_name"]: {"title": [{"text": {"content": profile_data.get("name") or "未知"}}]},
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
            age_val = profile_data.get("age")
            if age_val: props[NOTION_PROPS["profile_age"]] = {"number": int(age_val)}
            gender_val = profile_data.get("gender")
            if gender_val in ["男", "女"]: props[NOTION_PROPS["profile_gender"]] = {"select": {"name": gender_val}}
            if analysis_page_id: props[NOTION_PROPS["profile_relation_to_analysis"]] = {"relation": [{"id": analysis_page_id}]}

            new_profile_page = await notion.pages.create(
                parent={"database_id": CANDIDATE_PROFILE_HUB_DB_ID},
                properties={k: v for k, v in props.items() if v}
            )
            profile_page_id = new_profile_page['id']
            print(f"  > [后台同步] 已为【第 {new_id} 号】创建增强版档案。")
        except Exception as e: print(f"!! [后台同步] ID {new_id} 同步档案失败: {e}")

    if profile_page_id: asyncio.create_task(vectorize_profile_async(profile_page_id, parsed_data))
    asyncio.create_task(write_to_training_hub_async(resume_text, parsed_data, analysis_page_id, profile_page_id))
    print(f"  > [后台同步] 【第 {new_id} 号】候选人所有同步任务已启动。")

async def query_knowledge_base_async(query_text, top_n=3):
    if not IS_RAG_ENABLED: return "内部人才库未启用。"
    try:
        loop = asyncio.get_running_loop()
        query_vector = await loop.run_in_executor(None, get_text_embedding, query_text[:1024])
        if query_vector is None: return "内部人才库 embedding 失败。"
        
        search_result = await QDRANT_CLIENT.search(
            collection_name=QDRANT_COLLECTION_NAME,
            query_vector=query_vector,
            limit=top_n
        )
        
        if not search_result: return "在内部人才库中未找到相关记录。"
        
        context = "以下是内部人才库中可能相关的历史记录：\n"
        for i, doc in enumerate(search_result):
            context += f"\n--- 相关记录 {i+1} (相似度: {doc.score:.2%}) ---\n"
            context += f"来源: {doc.payload.get('source_title', '未知')}\n内容摘要: {doc.payload.get('text', '')}\n"
        return context.strip()
    except Exception as e:
        print(f"!! [RAG查询错误] 查询 Qdrant 时出错: {e}")
        traceback.print_exc() 
        return "查询内部人才库时发生错误。"

def format_ai_quick_preview(data):
    if not isinstance(data, dict): return "AI快速预览生成失败：数据格式错误。"
    output = ["="*26 + " AI 快速预览报告 " + "="*26]
    
    profile = data.get("profile_data", {})
    if profile:
        output.append("\n👤 候选人档案 (Candidate Profile)")
        output.append(f"   - 姓名 (Name): {profile.get('name', 'N/A')}")
        output.append(f"   - 经验 (Experience): {profile.get('work_experience_summary', 'N/A')}")

    auth = data.get("authenticity_assessment", {})
    if auth:
        aigc, fab = auth.get("aigc_probability_score", 0.0), auth.get("fabrication_risk_score", 0.0)
        overall = max(0, 10 - (aigc * 0.4 + fab * 0.6))
        output.append("\n🕵️ 简历真实性评估 (Authenticity Assessment)")
        output.append(f"   - 综合真实性评分 (Overall Score): {overall:.1f} / 10.0")

    output.append("\n" + "="*70)
    return "\n".join(output)

async def trigger_smart_analysis_async(content_input, new_candidate_id):
    loop = asyncio.get_running_loop()
    resume_text = None
    is_image = isinstance(content_input, Path) or (isinstance(content_input, str) and os.path.isfile(content_input))
    
    original_filepath = content_input if is_image else None

    if is_image:
        print(f"  > [内容识别] 检测到图片路径，正在进行 OCR...")
        try:
            image_path = str(content_input)
            image = await loop.run_in_executor(None, Image.open, image_path)
            raw_ocr_text = await loop.run_in_executor(None, pytesseract.image_to_string, image, 'chi_sim+eng')
            resume_text = clean_text(raw_ocr_text)
        except Exception as ocr_error:
            print(f"!! [OCR错误] 处理图片失败: {ocr_error}")
        finally:
            if original_filepath and os.path.exists(original_filepath):
                try:
                    ARCHIVE_DIR.mkdir(exist_ok=True)
                    filepath_obj = Path(original_filepath)
                    shutil.move(str(original_filepath), str(ARCHIVE_DIR / filepath_obj.name))
                    print(f"   -> 🗄️ 图片文件 '{filepath_obj.name}' 已存档。")
                except Exception as move_error:
                    print(f"   -> !! 存档图片文件 {original_filepath} 失败: {move_error}")
    else:
        resume_text = clean_text(content_input)

    if not resume_text or len(resume_text.strip()) < 50:
        print(f">> [预检] ID {new_candidate_id} 内容过短或清洗后为空，已跳过。"); return
    
    jd_input_text = "\n\n---\n\n".join(
        [f"## 职位: {title}\n【硬性门槛】:\n{data.get('hard_requirements', '')}\n【其他要求】:\n{data.get('main_content', '')}".strip() 
        for title, data in ACTIVE_JD_DATA.items()]
    )
    
    print(f"  > [RAG] 正在查询 Qdrant 获取【第 {new_candidate_id} 号】候选人上下文...")
    retrieved_context = await query_knowledge_base_async(resume_text)
    print(f"  > [RAG] 查询完成。")
    
    final_prompt = AI_PROMPT_TEMPLATE.format(jd_input=jd_input_text, resume_text=resume_text, retrieved_context=retrieved_context)
    
    parsed_data = None
    for attempt in range(3):
        try:
            print(f"  > [AI分析] 正在向模型发起请求... (第 {attempt + 1} 次尝试)")
            response = await flash_model.generate_content_async(
                final_prompt,
                request_options={"timeout": 180},
                safety_settings=SAFETY_SETTINGS
            )
            cleaned_json = clean_json_response(response.text) 
            if not cleaned_json: raise ValueError("AI did not return a valid JSON structure.")
            parsed_data = json.loads(cleaned_json)
            if isinstance(parsed_data, dict): break
            else: raise TypeError(f"AI返回了非预期的格式: {type(parsed_data)}")
        except Exception as e:
            print(f"  !! [AI分析警告] 第 {attempt + 1} 次尝试失败: {e}")
            if attempt < 2: await asyncio.sleep(2)
            else: print(f"!! [AI分析失败] ID {new_candidate_id}: 模型在3次尝试后仍失败。"); return

    if not parsed_data:
        print(f">> [AI哨兵] AI未能从输入中解析出有效数据，已跳过。"); return

    quick_preview = format_ai_quick_preview(parsed_data)
    stream_print(quick_preview)
    
    data_with_scores = await calculate_and_print_scores(parsed_data, new_candidate_id)
    if data_with_scores is None: return

    auth_assessment = data_with_scores.get("authenticity_assessment", {})
    talent_assessment = data_with_scores.get("talent_assessment", {})
    if auth_assessment or talent_assessment:
        print("\n" + "="*28 + " 决策辅助中心 " + "="*28)
        if auth_assessment:
            aigc_score = auth_assessment.get("aigc_probability_score", "N/A")
            fab_score = auth_assessment.get("fabrication_risk_score", "N/A")
            print(f"🕵️【简历真实性评估】")
            stream_print(f"  - AI代写可能性: {aigc_score}/10 | 经历虚构风险: {fab_score}/10")
        
        if talent_assessment:
            print(f"\n💡【人才价值综合评估】")
            stream_print(f"  - 市场竞争力: {talent_assessment.get('market_competitiveness', '评估失败')}")
            stream_print(f"  - 推进建议: {talent_assessment.get('recommendation', '评估失败')}")
            stream_print(f"  - 可学习洞察: {talent_assessment.get('learnable_insights', '评估失败')}")
        print("="*70)

    asyncio.create_task(comprehensive_sync_in_background_async(data_with_scores, resume_text, new_candidate_id))
    candidate_name = data_with_scores.get("profile_data", {}).get("name", "未知")
    print(f"--- ✅【第 {new_candidate_id} 号】候选人 “{candidate_name}” 分析完毕 (后台同步中...) ---")

async def consumer_worker_async(queue, counter):
    while not app_controller.should_exit:
        try:
            content_input = await queue.get()
            new_id = await counter.get_next()
            print(f"\n--- 正在分析【第 {new_id} 号】候选人 ---")
            await trigger_smart_analysis_async(content_input, new_id)
            queue.task_done()
        except asyncio.CancelledError:
            break
        except Exception:
            print(f"!! [消费者任务错误]: 捕获到未处理的异常，任务已跳过。")
            traceback.print_exc()

async def print_final_summary():
    async with summary_list_lock:
        if not summary_list: print("\n>> 本次运行未分析任何候选人。"); return
        print("\n\n" + "="*25 + " 本次运行快速汇总 " + "="*25)
        print(f"| {'候选人姓名'.ljust(20)} | {'最匹配职位'.ljust(43)} |")
        print(f"|{'-'*22}|{'-'*45}|")
        for item in summary_list:
            print(f"| {str(item.get('name', 'N/A'))[:20].ljust(20)} | {str(item.get('position', 'N/A'))[:43].ljust(43)} |")
        print("="*70)

def print_enhanced_summary(results: list):
    """
    生成一个包含高分汇总、按职位分组并带有分析日期的详细报告，
    同时打印到屏幕并保存到指定的固定文件夹中。
    """
    if not results:
        return

    summary_by_position = {}
    high_score_candidates = [] 
    HIGH_SCORE_THRESHOLD = 9.0 

    for candidate_data in results:
        candidate_name = candidate_data.get("profile_data", {}).get("name", "未知")
        recommendation = candidate_data.get("talent_assessment", {}).get("recommendation", "N/A")
        analysis_time = candidate_data.get('analysis_time', 'N/A')
        
        position_analyses = candidate_data.get("evaluation", {}).get("position_analysis", [])
        
        if not isinstance(position_analyses, list): continue
        
        for analysis in position_analyses:
            if not isinstance(analysis, dict): continue
            
            pos_title = analysis.get("position_title", "未知职位")
            score = analysis.get("score", 0.0)

            if pos_title not in summary_by_position:
                summary_by_position[pos_title] = []
            
            candidate_info = {
                "name": candidate_name, "score": score,
                "reasoning": analysis.get("reasoning", "N/A"),
                "recommendation": recommendation, "position": pos_title,
                "analysis_time": analysis_time
            }
            summary_by_position[pos_title].append(candidate_info)

            if score >= HIGH_SCORE_THRESHOLD:
                high_score_candidates.append(candidate_info)

    report_lines = []
    
    report_lines.append("="*31 + " 高分候选人汇总 (>=9.0分) " + "="*31)
    if high_score_candidates:
        sorted_high_scores = sorted(high_score_candidates, key=lambda x: x['score'], reverse=True)
        report_lines.append(f"{'候选人姓名'.ljust(15)} | {'分数'.ljust(6)} | {'匹配职位'.ljust(35)} | {'分析日期'.ljust(16)} | {'推进建议'}")
        report_lines.append(f"{'-'*17}|{'-'*8}|{'-'*37}|{'-'*18}|{'-'*20}")
        for c in sorted_high_scores:
            name = str(c['name'])[:14].ljust(15)
            score = f"{c['score']:.1f}".ljust(6)
            position = str(c['position'])[:34].ljust(35)
            time_str = str(c['analysis_time']).ljust(16)
            rec_match = re.search(r"【([^】]+)】", c['recommendation'])
            rec_text = rec_match.group(1) if rec_match else c['recommendation']
            recommendation = rec_text[:24]
            report_lines.append(f"{name} | {score} | {position} | {time_str} | {recommendation}")
    else:
        report_lines.append("本次运行没有产出9.0分以上的候选人。")
    report_lines.append("=" * 110)

    report_lines.append("\n\n" + "="*30 + " 按职位分类详细报告 " + "="*30)
    for position, candidates in summary_by_position.items():
        sorted_candidates = sorted(candidates, key=lambda x: x['score'], reverse=True)
        report_lines.append(f"\n\n--- 职位: {position} ---")
        report_lines.append("-" * (len(position) + 12))
        if not sorted_candidates:
            report_lines.append("该职位下没有匹配的候选人。")
            continue
        report_lines.append(f"{'候选人姓名'.ljust(15)} | {'分数'.ljust(6)} | {'分析日期'.ljust(16)} | {'推进建议'.ljust(25)} | {'核心理由 (摘要)'}")
        report_lines.append(f"{'-'*17}|{'-'*8}|{'-'*18}|{'-'*27}|{'-'*20}")
        for c in sorted_candidates:
            name = str(c['name'])[:14].ljust(15)
            score = f"{c['score']:.1f}".ljust(6)
            time_str = str(c['analysis_time']).ljust(16)
            rec_match = re.search(r"【([^】]+)】", c['recommendation'])
            rec_text = rec_match.group(1) if rec_match else c['recommendation']
            recommendation = rec_text[:24].ljust(25)
            reasoning = c['reasoning'].replace('\n', ' ')[:40] + "..."
            report_lines.append(f"{name} | {score} | {time_str} | {recommendation} | {reasoning}")
        highest = sorted_candidates[0]
        lowest = sorted_candidates[-1]
        report_lines.append("-" * 100)
        report_lines.append(f"📈 最高分: {highest['name'].strip()} ({highest['score']:.1f}分)")
        if len(sorted_candidates) > 1:
            report_lines.append(f"📉 最低分: {lowest['name'].strip()} ({lowest['score']:.1f}分)")
        report_lines.append("=" * 100)

    full_report_str = "\n".join(report_lines)
    def colorize_report(text):
        text = re.sub(r"(--- 职位: .* ---)", f"{Colors.BOLD}{Colors.CYAN}\\1{Colors.RESET}", text)
        text = re.sub(r"(📈 最高分:.*)", f"{Colors.GREEN}\\1{Colors.RESET}", text)
        text = re.sub(r"(📉 最低分:.*)", f"{Colors.RED}\\1{Colors.RESET}", text)
        text = re.sub(r"建议立即推进|建议破格推进", f"{Colors.YELLOW}\\g<0>{Colors.RESET}", text)
        text = re.sub(r"高分候选人汇总", f"{Colors.BOLD}{Colors.MAGENTA}\\g<0>{Colors.RESET}", text)
        return text
    
    print("\n\n" + colorize_report(full_report_str))

    try:
        SUMMARY_REPORT_DIR.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now().strftime("%Y-%m-%d_%H%M%S")
        filename = f"汇总报告_{timestamp}.txt"
        full_path = SUMMARY_REPORT_DIR / filename
        with open(full_path, 'w', encoding='utf-8') as f:
            clean_report = re.sub(r'\033\[.*?m', '', full_report_str)
            f.write(clean_report)
        print(f"\n✅ {Colors.BOLD}{Colors.GREEN}汇总报告已成功保存到指定位置: {full_path}{Colors.RESET}")
    except Exception as e:
        print(f"\n❌ {Colors.BOLD}{Colors.RED}保存汇总报告到文件时出错: {e}{Colors.RESET}")

class InboxHandler(FileSystemEventHandler):
    def __init__(self, loop, queue):
        self.loop = loop
        self.queue = queue
        self.last_processed_time = {}

    def on_created(self, event):
        if event.is_directory:
            return
        
        filepath = Path(event.src_path)
        now = time.time()
        if filepath in self.last_processed_time and now - self.last_processed_time[filepath] < 0.5:
            return
        self.last_processed_time[filepath] = now
        
        asyncio.run_coroutine_threadsafe(self.process_file(filepath), self.loop)

    async def process_file(self, filepath: Path):
        try:
            await asyncio.sleep(0.2) 
            
            file_extension = filepath.suffix.lower()
            
            should_move_now = True

            if file_extension in ['.txt', '.md', '.rtf']:
                print(f"\n>> [收件箱] 收到文本简历: {filepath.name}")
                content = filepath.read_text(encoding='utf-8')
                await self.queue.put(content)
                print(f"   -> ✅ 文本内容已加入队列 (当前队列数: {self.queue.qsize()})")

            elif file_extension in ['.png', '.jpg', '.jpeg', '.bmp', '.gif']:
                print(f"\n>> [收件箱] 收到图片简历: {filepath.name}")
                await self.queue.put(filepath)
                print(f"   -> ✅ 图片路径已加入队列 (当前队列数: {self.queue.qsize()})")
                should_move_now = False

            else:
                print(f"   -> 🟡 文件类型 '{file_extension}' 不支持，已忽略。")

            if should_move_now:
                try:
                    ARCHIVE_DIR.mkdir(exist_ok=True)
                    shutil.move(str(filepath), str(ARCHIVE_DIR / filepath.name))
                    print(f"   -> 🗄️ 文件 '{filepath.name}' 已存档。")
                except Exception as e:
                    print(f"   -> !! 移动文件 {filepath.name} 到存档失败: {e}。尝试删除...")
                    try:
                        os.unlink(filepath)
                    except OSError as unlink_e:
                        print(f"   -> !! 删除文件 {filepath.name} 也失败: {unlink_e}")

        except Exception as e:
            print(f"!! [文件处理错误] 处理 {filepath.name} 时出错: {e}")
            traceback.print_exc()

async def main():
    global app_controller, candidate_id_counter
    app_controller = AppController()
    
    IPC_DIR.mkdir(exist_ok=True)
    INBOX_DIR.mkdir(exist_ok=True)
    ARCHIVE_DIR.mkdir(exist_ok=True)
    
    os.system('cls' if os.name == 'nt' else 'clear')
    print("="*10 + " AI 招聘助理 v21.3 - 智能仲裁 & 深度汇总 & 本地持久化缓存版 " + "="*10)
    print(">> 系统启动：正在初始化...")
    print("-" * 70)
    
    # <--- 新增的唯一调用点: 在程序最开始加载本地缓存 --->
    load_analysis_cache()

    if not WATCHDOG_AVAILABLE:
        input("!! [严重错误] watchdog 库未安装！请运行 'pip install watchdog' 后重试。"); sys.exit(1)
        
    if not setup_api() or not await load_active_jd_from_notion_async():
        input("系统核心初始化失败，请检查网络或配置后重试。按回车退出。"); sys.exit(1)

    await setup_qdrant_async()
    
    start_id = await get_current_max_total_id_async()
    candidate_id_counter = AsyncSafeCounter(start_id=start_id)
    
    NUM_WORKERS = 16 
    worker_tasks = [asyncio.create_task(consumer_worker_async(task_queue, candidate_id_counter)) for _ in range(NUM_WORKERS)]
    print(f"\n>> [系统] 已启动 {NUM_WORKERS} 个后台异步分析任务...")

    event_handler = InboxHandler(asyncio.get_running_loop(), task_queue)
    observer = Observer()
    observer.schedule(event_handler, str(INBOX_DIR), recursive=False)
    observer.start()

    print("\n" + "="*70)
    print("  [系统就绪] 后台服务已启动，正在通过 Watchdog 监听收件箱...")
    print(f"  - 监听目录: {INBOX_DIR}")
    print(f"  - 存档目录: {ARCHIVE_DIR}")
    print("  - 请使用新的快捷键命令将简历（文本或图片）直接存入此目录。")
    print("\n  按 Ctrl+C 即可安全退出程序，并查看【最终深度汇总报告】。")
    print("="*70)

    try:
        while not app_controller.should_exit:
            await asyncio.sleep(1)
    except (KeyboardInterrupt, asyncio.CancelledError):
        app_controller.trigger_exit()
    finally:
        print("\n>> AI 招聘助理正在关闭...")
        observer.stop()
        observer.join()
        
        await task_queue.join()
        for task in worker_tasks: task.cancel()
        await asyncio.gather(*worker_tasks, return_exceptions=True)
        
        await print_final_summary()
        print_enhanced_summary(all_analysis_results)
        
        if QDRANT_CLIENT: await QDRANT_CLIENT.close()
        print("\n✅ AI 招聘助理已安全关闭。")

from flask import Flask, jsonify, request
from flask_cors import CORS
import threading
import logging

log = logging.getLogger('werkzeug')
log.setLevel(logging.ERROR)

app = Flask(__name__)
app.json.ensure_ascii = False
CORS(app)
# 这是【新的】代码，请用它来替换上面的旧代码
# 这是【终极修复版】的代码，请用它替换您脚本中现有的 find_candidate_analysis 函数
# ===================================================================================
# 这是【【【 终极修复版 】】】的代码，请用它替换您脚本中现有的 find_candidate_analysis 函数
# ===================================================================================
# ===================================================================================
# 这是【【【 终极修复版 v2 】】】的代码，请用它替换您脚本中现有的 find_candidate_analysis 函数
# ===================================================================================
def find_candidate_analysis(name_from_web: str):
    """
    在已加载到内存的全局结果列表 all_analysis_results 中查找候选人信息。
    通过更宽松的“包含”逻辑来解决名称细微不匹配的问题。
    """
    if not name_from_web:
        return None
    
    # 1. 对来自网页的名称进行标准化处理
    normalized_web_name = re.sub(r'[\s\W_]+', '', unicodedata.normalize('NFKC', name_from_web)).lower()
    if not normalized_web_name:
        return None

    # 2. 从最新的记录开始反向查找
    for result in reversed(all_analysis_results):
        profile_name_from_db = result.get("profile_data", {}).get("name")
        
        if profile_name_from_db:
            # 3. 对来自数据库的名称进行同样的标准化处理
            normalized_db_name = re.sub(r'[\s\W_]+', '', unicodedata.normalize('NFKC', profile_name_from_db)).lower()

            # 4. 使用“包含”逻辑进行模糊匹配
            if normalized_web_name in normalized_db_name or normalized_db_name in normalized_web_name:
                talent_assessment = result.get("talent_assessment", {})
                evaluation = result.get("evaluation", {}).get("position_analysis", [])
                best_match = evaluation[0] if evaluation else {}

                # 【【【 核心修改：返回 recommendation 字段 】】】
                return {
                    "name": profile_name_from_db,
                    "score": best_match.get("score", 0.0),
                    "best_position": best_match.get("position_title", "N/A"),
                    "recommendation": talent_assessment.get("recommendation", "N/A"), # 确保返回这个字段
                    "market_competitiveness": talent_assessment.get("market_competitiveness", "N/A"),
                }
                
    return None
# ===================================================================================
# ===================================================================================
@app.route('/get_candidate_info', methods=['GET'])
def get_candidate_info():
    """
    暴露给浏览器插件调用的 API 端点。
    """
    candidate_name = request.args.get('name')
    if not candidate_name:
        return jsonify({"error": "缺少候选人姓名参数 'name'"}), 400

    analysis_data = find_candidate_analysis(candidate_name)

    if analysis_data:
        return jsonify(analysis_data)
    else:
        return jsonify({"error": f"未在已分析列表中找到名为 '{candidate_name}' 的候选人"}), 404

def run_flask_app():
    """ 在 5000 端口启动 Flask 服务器 """
    print("\n" + "="*70)
    print(f"  [API服务器] {Colors.BOLD}{Colors.GREEN}启动成功！{Colors.RESET} 正在监听: http://127.0.0.1:5000")
    print("  - 现在可以安装并启用浏览器用户脚本了。")
    print("="*70)
    app.run(host='127.0.0.1', port=5000, debug=False)

# =========================================================================
# 【【【 新增的诊断专用API，请将此代码块添加到您的Python脚本末尾 】】】
# =========================================================================
@app.route('/get_all_names', methods=['GET'])
def get_all_names_in_cache():
    """
    一个诊断专用API，用于从浏览器直接查看当前内存中所有已分析候选人的姓名列表。
    """
    if not all_analysis_results:
        return jsonify({"error": "缓存为空，尚未分析任何候选人。"}), 404
    
    names_in_cache = []
    for result in all_analysis_results:
        try:
            name = result.get("profile_data", {}).get("name", "姓名缺失")
            names_in_cache.append(name)
        except Exception:
            names_in_cache.append("数据格式错误")

    # 加上这条日志，可以在后端控制台看到列表
    print(f"[后端诊断] /get_all_names 被调用，返回列表: {names_in_cache}")
    
    return jsonify({"analyzed_names": names_in_cache})
# =========================================================================
# (请确保上面的代码块在 `if __name__ == "__main__":` 这一行的上方)
# =========================================================================



if __name__ == "__main__":
    try:
        flask_thread = threading.Thread(target=run_flask_app, daemon=True)
        flask_thread.start()
        
        asyncio.run(main())
        
    except KeyboardInterrupt:
        print("\n程序被强制退出。")