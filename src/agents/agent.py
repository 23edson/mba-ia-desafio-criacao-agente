"""Ponto de entrada do agente raiz para `adk web`."""

from src.agents.root_agent import build_root_agent

root_agent = build_root_agent()

__all__ = ["root_agent"]
