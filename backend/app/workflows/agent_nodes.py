"""V3.5 — 工作流 Agent 节点（已迁移至 YAML 插件 plugin_executor）"""

from app.workflows.plugin_executor import execute_agent_plugin, make_agent_plugin_node

__all__ = ["execute_agent_plugin", "make_agent_plugin_node"]
