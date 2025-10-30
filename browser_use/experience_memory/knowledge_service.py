from __future__ import annotations

import json
from pathlib import Path
from typing import Iterable

from pydantic import BaseModel

from .knowledge_models import KnowledgeItem
from .service import RetrievalQuery


class KnowledgeStore:
	"""Append-only JSONL store for knowledge items.

	- File format: one JSON object per line (Pydantic-validated).
	- Thread-safety is not guaranteed; agent writes are typically sequential.
	"""

	def __init__(self, file_path: str | Path | None = None):
		self.file_path = Path(file_path) if file_path else KnowledgeItem.default_file()
		self.file_path.parent.mkdir(parents=True, exist_ok=True)
		if not self.file_path.exists():
			self.file_path.touch()

	def append(self, item: KnowledgeItem) -> None:
		with self.file_path.open('a', encoding='utf-8') as f:
			f.write(item.model_dump_json() + '\n')

	def read_all(self) -> list[KnowledgeItem]:
		items: list[KnowledgeItem] = []
		with self.file_path.open('r', encoding='utf-8') as f:
			for line in f:
				line = line.strip()
				if not line:
					continue
				try:
					obj = json.loads(line)
					items.append(KnowledgeItem.model_validate(obj))
				except Exception:
					# Skip malformed lines silently
					continue
		return items


class KnowledgeAgent:
	"""Simple in-process retrieval agent for knowledge items.

	Current strategy: keyword overlap scoring based on task/todo/history/url/tags.
	Can be replaced later with vector search.
	"""

	def __init__(self, store: KnowledgeStore | None = None):
		self.store = store or KnowledgeStore()

	def retrieve(self, query: RetrievalQuery, top_k: int = 5) -> list[KnowledgeItem]:
		candidates = self.store.read_all()
		if not candidates:
			return []

		query_text_parts: list[str] = []
		for v in [query.task, query.todo, query.history_recent, query.url]:
			if v:
				query_text_parts.append(v.lower())
		query_text = ' \n '.join(query_text_parts)
		query_tags = set((query.tags or []))

		def score(item: KnowledgeItem) -> float:
			base = 0.0
			# tag overlap
			if query_tags:
				base += len(query_tags.intersection(set(item.tags))) * 2.0
			# naive keyword overlaps from summary and data fields
			text = (item.summary or '').lower()
			if 'task' in item.data:
				text += ' ' + str(item.data.get('task', '')).lower()
			if 'urls' in item.data:
				text += ' ' + ' '.join(map(str, item.data.get('urls', []))).lower()
			# overlap heuristic: count common words
			if query_text:
				qs = set(w for w in query_text.split() if len(w) > 3)
				ts = set(w for w in text.split() if len(w) > 3)
				base += len(qs.intersection(ts)) * 0.5
			return base

		scored = sorted(candidates, key=score, reverse=True)
		return scored[:top_k]

	def format_for_prompt(self, items: Iterable[KnowledgeItem]) -> str:
		lines: list[str] = []
		for i, item in enumerate(items, 1):
			lines.append(
				f"- id={item.id} source={item.source or ''} tags={','.join(item.tags)}\n  summary: {item.summary}"
			)
		return '\n'.join(lines)


