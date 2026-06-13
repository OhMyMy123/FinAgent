from src.llm import chat, is_llm_available
from src.resume_manager import load_master


def generate_boss_greeting(
    company: str,
    title: str,
    jd_text: str,
    profile: str = "java_backend",
) -> str:
    master = load_master()
    basics = master.get("basics", {})
    skills = master.get("skills", {}).get(profile, [])

    if is_llm_available():
        prompt = f"""请为 BOSS直聘 生成一段简短的打招呼语（80-120字），要求：
1. 自然、专业，不要模板感
2. 点出 1-2 个与岗位最相关的技能或项目
3. 表达求职诚意，不要夸大

候选人: {basics.get('name')}，{basics.get('years')}年经验
核心技能: {', '.join(skills[:6])}
目标公司: {company}
目标岗位: {title}

岗位 JD:
{jd_text[:1500]}
"""
        result = chat(prompt, system="你是求职文案专家，擅长写高回复率的 BOSS 打招呼语。")
        if result:
            return result.strip()

    years = basics.get("years", "")
    skill_str = "、".join(skills[:3])
    return (
        f"您好，我有{years}年开发经验，熟悉{skill_str}等技术，"
        f"看到贵司【{title}】岗位与我的背景较匹配，"
        f"尤其在相关项目中有落地经验，方便进一步沟通吗？"
    )
