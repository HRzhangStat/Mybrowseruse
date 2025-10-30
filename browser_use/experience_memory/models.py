from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field


class ExperienceMemoryItem(BaseModel):
	"""A single experience memory entry stored in JSONL.

	Each line is a JSON object of this schema.
	"""

	id: str
	created_at: datetime = Field(default_factory=datetime.utcnow)
	source: str | None = None  # e.g. "github_analysis", "paper_reading"
	# High level description for retrieval
	summary: str
	# Optional tags to aid retrieval
	tags: list[str] = Field(default_factory=list)
	# Arbitrary payload captured from a session: task, todo, state, urls, findings, etc.
	data: dict[str, Any] = Field(default_factory=dict)

	@staticmethod
	def default_dir() -> Path:
		return Path('/home/zhanghairong/browser-use/browser_use/experience_memory')

	@staticmethod
	def default_file() -> Path:
		return ExperienceMemoryItem.default_dir() / 'experience_memory.jsonl'


