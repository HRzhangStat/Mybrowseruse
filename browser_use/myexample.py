import asyncio
from typing import Any
from pathlib import Path
from browser_use.browser.profile import BrowserProfile, ViewportSize
from dotenv import load_dotenv
load_dotenv()
from browser_use import Agent, ChatOpenAI
from browser_use.trajectory.service import TrajectoryService

OPENAI_BASE_URL = "http://10.140.37.33:8888/v1/" 
OPENAI_API_KEY  = "empty"
model_name="Qwen3-4B-Instruct-2507"

# OPENAI_BASE_URL = "http://35.220.164.252:3888/v1/" 
# OPENAI_API_KEY  = "sk-w7nJCPRFGMOGDvNTtGaoNDRVx7bTDwWs4dVpwwKlZCktQd1k"
# model_name="gpt-4o"

# 可选：人工审批回调（本 demo 关闭，避免交互阻塞）

# # 人工审批回调函数（命令行交互）
# def register_action_approval_callback(action: dict[str, Any], action_index: int, total_actions: int):
#     print("\n====== 人类审批 ======")
#     print(f"动作序号: {action_index + 1}/{total_actions}")
#     print(f"候选动作: {action}")

#     ans = input("是否执行该动作? (y/n): ").strip().lower()
#     if ans in ("y", "yes"):
#         return True

#     # 拒绝则要求提供人类指导，确保 Agent 能据此重思考
#     while True:
#         guidance = input("请输入人类指导意见 <human_instruction>（必填，回车确认）: ").strip()
#         if guidance:
#             return {"approved": False, "human_instruction": guidance}
#         print("指导意见不能为空。若拒绝执行，必须提供 <human_instruction> 以便 Agent 重思考。")

# # 为避免类型检查报错，这里将回调以 Any 形式传入
# approval_cb: Any = register_action_approval_callback

approval_cb: Any = None

async def main():

    # 轨迹根目录（包含 video、assets、trajectory.json）
    trajectory_root = Path("/home/zhanghairong/browser-use/trajectory_demo")
    trajectory_root.mkdir(parents=True, exist_ok=True)

    profile = BrowserProfile(
        # ——显示相关——
        headless=False,                               # 强制有头模式（不依赖自动探测）
        window_size=ViewportSize(width=1920, height=1080),  # 窗口尺寸（有头模式下生效）
        no_viewport=False,                            # 有头时默认 no_viewport=True，想固定画面就显式关闭
        viewport=ViewportSize(width=1920, height=1080),     # 让内容渲染固定在 1080p

        # ——录制相关（由 TrajectoryService 指定记录目录）——

        # （可选）调试/回放材料
        # traces_dir="/mnt/petrelfs/zhanghairong/traces",   # 保存 Trace
        # record_har_path="/mnt/petrelfs/zhanghairong/net.har",  # 保存网络 HAR

        # ——体验相关（可选）——
        highlight_elements=True,                      # 交互高亮，录屏里看得清
        enable_default_extensions=True,               # uBlock / Cookie 处理 / URL 清理
    )


    llm = ChatOpenAI(
        model=model_name,
        api_key=OPENAI_API_KEY,
        base_url=OPENAI_BASE_URL,
    )
    print("llm", llm)
    # Demo 任务：访问指定 URL，执行简单导航，便于产生多步轨迹与资产
    demo_task = (
        "请访问 <url>https://www.gameandfishmag.com/</url>,instruction: Find an article on the website that discusses spring bass fishing in Wisconsin and identify at least two specific lakes or rivers mentioned in that article.。"
    )

    agent = Agent(
        task=demo_task,
        llm=llm,
        browser_profile=profile,
        register_action_approval_callback=approval_cb,
        file_system_path="/home/zhanghairong/browser-use/file_system",
        save_conversation_path="/home/zhanghairong/browser-use/conversation",
    )

    # 显式开启轨迹收集（视频/资产/动作），并将浏览器录屏输出重定向到轨迹目录
    agent.settings.collect_trajectory = True
    agent.settings.trajectory_dir = str(trajectory_root)
    agent.trajectory_service = TrajectoryService(
        base_dir=trajectory_root,
        session_id=agent.session_id,
        agent_id=agent.task_id,
        task=agent.task,
    )
    # 将视频输出目录指向 TrajectoryService 的 video 目录
    agent.browser_session.browser_profile.record_video_dir = agent.trajectory_service.get_video_dir()
    print("agent", agent)
    await agent.run(max_steps=5)

    # 输出关键产物位置
    if agent.trajectory_service:
        print("\n=== 轨迹产物 ===")
        print(f"index: {agent.trajectory_service.paths.index_path}")
        print(f"video_dir: {agent.trajectory_service.paths.video_dir}")
        print(f"assets_dir: {agent.trajectory_service.paths.assets_dir}")

asyncio.run(main())