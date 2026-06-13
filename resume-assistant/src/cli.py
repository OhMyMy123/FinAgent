# -*- coding: utf-8 -*-
import argparse
import io
import sys

# Windows 控制台 GBK 兼容
if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

from src.crm import add_application, format_applications, update_status
from src.greeting import generate_boss_greeting
from src.jd_scorer import format_score_report, score_jd
from src.resume_manager import (
    bump_version,
    load_master,
    render_platform_resume,
    render_sync_checklist,
    render_text_resume,
    save_master,
)
from src.sync_manager import mark_synced


def _print_box(title, text):
    width = 60
    print("\n" + "=" * width)
    print(" " + title)
    print("=" * width)
    print(text)
    print("=" * width + "\n")


def cmd_status(_args):
    _print_box("同步状态", render_sync_checklist())


def cmd_bump(args):
    data = load_master()
    data = bump_version(data, args.pdf or None)
    save_master(data)
    print("主简历已升级至 v%s" % data["version"])
    print(render_sync_checklist())


def cmd_resume(args):
    if args.platform:
        text = render_platform_resume(args.platform, args.profile or None)
    else:
        text = render_text_resume(args.profile or None)
    _print_box("简历草稿", text)


def cmd_sync_done(args):
    msg = mark_synced(args.platform, attachment=not args.no_attachment, notes=args.notes or "")
    print(msg)


def cmd_score(args):
    if args.file:
        with open(args.file, encoding="utf-8") as f:
            jd_text = f.read()
    elif args.jd:
        jd_text = args.jd
    else:
        print("请提供 --jd 或 --file")
        sys.exit(1)
    _print_box("JD 匹配分析", format_score_report(jd_text, args.company or "", args.title or ""))


def cmd_greet(args):
    if args.file:
        with open(args.file, encoding="utf-8") as f:
            jd_text = f.read()
    else:
        jd_text = args.jd or ""
    text = generate_boss_greeting(args.company, args.title, jd_text, args.profile)
    _print_box("BOSS 打招呼语", text)


def cmd_add(args):
    match_score = 0
    if args.jd:
        results = score_jd(args.jd, args.profile)
        match_score = results[0].score if results else 0
    app_id = add_application(
        args.company, args.title, args.platform, args.profile,
        match_score, jd_snippet=args.jd or "",
    )
    print("已添加 #%s  匹配分: %s" % (app_id, match_score))


def cmd_list(args):
    print(format_applications(args.status or None))


def cmd_track(args):
    msg = update_status(args.app_id, args.status, args.notes or "")
    print(msg)


def cmd_workflow(_args):
    steps = [
        ("1. 改简历", "在简历网站编辑 -> 导出 PDF -> 同步 master.yaml",
         "python -m src.cli bump --pdf data/resume/resume.pdf"),
        ("2. 查待办", "看哪些平台还没同步", "python -m src.cli status"),
        ("3. 生成草稿", "生成 BOSS/猎聘 在线简历文本", "python -m src.cli resume --platform boss"),
        ("4. 网页同步", "打开网页版 -> 粘贴 -> 上传 PDF -> 标记完成", "python -m src.cli sync-done boss"),
        ("5. 筛 JD", "复制 JD -> 自动打分", 'python -m src.cli score --company XX --title XX --jd "..."'),
        ("6. 投递", "生成打招呼语 -> 投递 -> 记入 CRM", 'python -m src.cli greet "公司" "岗位" --jd "..."'),
        ("7. 追踪", "更新投递状态", "python -m src.cli track <id> 已投递"),
    ]
    print("\n求职 Agent 推荐工作流")
    print("-" * 70)
    for step, action, command in steps:
        print("%s  %s" % (step, action))
        print("    %s\n" % command)
    print("提示: 网页版 BOSS/猎聘 比 App 更适合「复制粘贴 + 上传附件」半自动流程\n")


def main():
    parser = argparse.ArgumentParser(description="求职 Agent — 简历同步、JD 筛选、投递管理")
    sub = parser.add_subparsers(dest="command")

    sub.add_parser("status", help="查看同步状态").set_defaults(func=cmd_status)
    sub.add_parser("workflow", help="显示推荐工作流").set_defaults(func=cmd_workflow)

    p_bump = sub.add_parser("bump", help="升级主简历版本号")
    p_bump.add_argument("--pdf", default="", help="新 PDF 路径")
    p_bump.set_defaults(func=cmd_bump)

    p_resume = sub.add_parser("resume", help="生成简历文本草稿")
    p_resume.add_argument("--platform", default="", help="boss / liepin / zhaopin")
    p_resume.add_argument("--profile", default="", help="java_backend / ai_application")
    p_resume.set_defaults(func=cmd_resume)

    p_sync = sub.add_parser("sync-done", help="标记平台已同步")
    p_sync.add_argument("platform", help="boss / liepin / zhaopin / maimai")
    p_sync.add_argument("--no-attachment", action="store_true", help="未上传附件")
    p_sync.add_argument("--notes", default="", help="备注")
    p_sync.set_defaults(func=cmd_sync_done)

    p_score = sub.add_parser("score", help="JD 匹配打分")
    p_score.add_argument("--jd", default="", help="JD 文本")
    p_score.add_argument("--file", default="", help="JD 文件路径")
    p_score.add_argument("--company", default="", help="公司名称")
    p_score.add_argument("--title", default="", help="岗位名称")
    p_score.set_defaults(func=cmd_score)

    p_greet = sub.add_parser("greet", help="生成 BOSS 打招呼语")
    p_greet.add_argument("company", help="公司名称")
    p_greet.add_argument("title", help="岗位名称")
    p_greet.add_argument("--jd", default="", help="JD 文本")
    p_greet.add_argument("--file", default="", help="JD 文件")
    p_greet.add_argument("--profile", default="java_backend", help="求职方向")
    p_greet.set_defaults(func=cmd_greet)

    p_add = sub.add_parser("add", help="添加投递记录")
    p_add.add_argument("company", help="公司名称")
    p_add.add_argument("title", help="岗位名称")
    p_add.add_argument("--platform", default="boss", help="招聘平台")
    p_add.add_argument("--profile", default="java_backend", help="求职方向")
    p_add.add_argument("--jd", default="", help="JD 文本")
    p_add.set_defaults(func=cmd_add)

    p_list = sub.add_parser("list", help="查看投递记录")
    p_list.add_argument("--status", default="", help="状态筛选")
    p_list.set_defaults(func=cmd_list)

    p_track = sub.add_parser("track", help="更新投递状态")
    p_track.add_argument("app_id", help="记录 ID")
    p_track.add_argument("status", help="待投递/已投递/面试中/已拒绝/offer")
    p_track.add_argument("--notes", default="", help="备注")
    p_track.set_defaults(func=cmd_track)

    args = parser.parse_args()
    if not args.command:
        parser.print_help()
        sys.exit(0)
    args.func(args)


if __name__ == "__main__":
    main()
