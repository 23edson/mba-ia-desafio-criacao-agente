"""Pacote principal do Assistente Virtual do Residencial Aurora."""

from src.agents.agent import root_agent
from src.agents.root_agent import build_root_agent

__all__ = ["build_root_agent", "root_agent"]
