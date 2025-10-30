from __future__ import annotations

import asyncio
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlparse

import anyio
import httpx
from pydantic import BaseModel, Field

from browser_use.agent.views import ActionResult, AgentOutput
from browser_use.browser.views import BrowserStateHistory
from browser_use.dom.views import EnhancedDOMTreeNode


class TrajectoryStep(BaseModel):
    step_number: int
    url: str | None = None
    title: str | None = None
    screenshot_path: str | None = None
    actions: list[dict[str, Any]] = Field(default_factory=list)
    results: list[dict[str, Any]] = Field(default_factory=list)
    assets: list[str] = Field(default_factory=list)
    step_started_at: float | None = None
    step_ended_at: float | None = None


class TrajectoryIndex(BaseModel):
    session_id: str
    agent_id: str
    task: str
    started_at: float | None = None
    ended_at: float | None = None
    video_path: str | None = None
    steps: list[TrajectoryStep] = Field(default_factory=list)


@dataclass
class TrajectoryPaths:
    base_dir: Path
    assets_dir: Path
    video_dir: Path
    index_path: Path


class TrajectoryService:
    """Collects per-step actions, assets, and session video into a structured trajectory.

    This service is side-effect free to the agent logic: callers decide when to record.
    """

    def __init__(self, base_dir: str | Path, session_id: str, agent_id: str, task: str) -> None:
        self.paths = self._ensure_dirs(Path(base_dir))
        self.index = TrajectoryIndex(session_id=session_id, agent_id=agent_id, task=task)
        self._client: httpx.AsyncClient | None = None

    @staticmethod
    def _ensure_dirs(base: Path) -> TrajectoryPaths:
        base_dir = base / 'trajectory'
        assets_dir = base_dir / 'assets'
        video_dir = base_dir / 'video'
        base_dir.mkdir(parents=True, exist_ok=True)
        assets_dir.mkdir(parents=True, exist_ok=True)
        video_dir.mkdir(parents=True, exist_ok=True)
        index_path = base_dir / 'trajectory.json'
        return TrajectoryPaths(base_dir=base_dir, assets_dir=assets_dir, video_dir=video_dir, index_path=index_path)

    def get_video_dir(self) -> Path:
        return self.paths.video_dir

    async def _ensure_client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=10.0, follow_redirects=True)
        return self._client

    async def close(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    @staticmethod
    def _is_data_url(url: str | None) -> bool:
        return bool(url and url.startswith('data:'))

    @staticmethod
    def _candidate_asset_urls_from_node(node: EnhancedDOMTreeNode) -> list[tuple[str, str]]:
        """Extract (attr, url) pairs that look like asset candidates from a single DOM node."""
        if node.node_type.name not in ('ELEMENT_NODE',):
            return []

        tag = node.tag_name.lower() if hasattr(node, 'tag_name') else ''
        attrs = getattr(node, 'attributes', {}) or {}
        candidates: list[tuple[str, str]] = []

        def add(attr_name: str) -> None:
            val = attrs.get(attr_name)
            if isinstance(val, str) and val.strip():
                candidates.append((attr_name, val.strip()))

        if tag == 'img':
            add('src')
            add('srcset')
        elif tag == 'source':
            add('src')
            add('srcset')
        elif tag == 'link':
            rel = (attrs.get('rel') or '').lower()
            if 'icon' in rel or 'apple-touch-icon' in rel or 'shortcut icon' in rel:
                add('href')
        elif tag in ('image',):  # svg image
            add('href')
            add('xlink:href')

        return candidates

    @staticmethod
    def _pick_from_srcset(srcset: str) -> str | None:
        # Simple pick: first URL before space or comma
        # Example: "a.png 1x, b.png 2x" => a.png
        first = srcset.split(',')[0].strip()
        return first.split(' ')[0] if first else None

    @classmethod
    def _normalize_and_filter_urls(cls, page_url: str, raw_pairs: list[tuple[str, str]]) -> list[str]:
        urls: list[str] = []
        for attr, val in raw_pairs:
            if not isinstance(val, str) or not val.strip():
                continue
            if attr == 'srcset':
                picked = cls._pick_from_srcset(val)
                if picked:
                    val = picked
                else:
                    continue
            if cls._is_data_url(val):
                continue
            # Resolve relative URLs against page URL
            try:
                abs_url = urljoin(page_url, val)
                parsed = urlparse(abs_url)
                if parsed.scheme in ('http', 'https'):
                    urls.append(abs_url)
            except Exception:
                continue
        # De-duplicate while preserving order
        seen: set[str] = set()
        result: list[str] = []
        for u in urls:
            if u not in seen:
                seen.add(u)
                result.append(u)
        return result

    async def _download_one(self, client: httpx.AsyncClient, url: str, dest: Path) -> str | None:
        try:
            # Guess filename from URL path
            name = re.sub(r'[^A-Za-z0-9._-]', '_', Path(urlparse(url).path).name or 'asset')
            if not name:
                name = 'asset'
            # Avoid excessively long names
            if len(name) > 200:
                name = name[-200:]
            out_path = dest / name
            # Avoid overwriting by appending numeric suffix
            base = out_path.stem
            suffix = out_path.suffix
            i = 1
            while out_path.exists():
                out_path = dest / f'{base}_{i}{suffix}'
                i += 1

            async with client.stream('GET', url) as resp:
                resp.raise_for_status()
                async with await anyio.open_file(out_path, 'wb') as f:
                    async for chunk in resp.aiter_bytes():
                        await f.write(chunk)
            return str(out_path)
        except Exception:
            return None

    async def record_step(
        self,
        step_number: int,
        page_url: str | None,
        page_title: str | None,
        screenshot_path: str | None,
        model_output: AgentOutput | None,
        results: list[ActionResult],
        step_started_at: float | None = None,
        step_ended_at: float | None = None,
        selector_map: dict[int, EnhancedDOMTreeNode] | None = None,
    ) -> None:
        actions_dump: list[dict[str, Any]] = []
        if model_output and getattr(model_output, 'action', None):
            actions_dump = [a.model_dump(exclude_none=True) for a in model_output.action]

        results_dump = [r.model_dump(exclude_none=True) for r in (results or [])]

        asset_paths: list[str] = []
        if page_url and selector_map:
            raw_pairs: list[tuple[str, str]] = []
            for node in selector_map.values():
                raw_pairs.extend(self._candidate_asset_urls_from_node(node))
            urls = self._normalize_and_filter_urls(page_url, raw_pairs)

            if urls:
                step_dir = self.paths.assets_dir / f'step_{step_number}'
                step_dir.mkdir(parents=True, exist_ok=True)
                client = await self._ensure_client()

                tasks = [self._download_one(client, u, step_dir) for u in urls]
                downloaded = await asyncio.gather(*tasks)
                asset_paths = [p for p in downloaded if p]

        self.index.steps.append(
            TrajectoryStep(
                step_number=step_number,
                url=page_url,
                title=page_title,
                screenshot_path=screenshot_path,
                actions=actions_dump,
                results=results_dump,
                assets=asset_paths,
                step_started_at=step_started_at,
                step_ended_at=step_ended_at,
            )
        )

        await self._write_index_partial()

    async def _write_index_partial(self) -> None:
        try:
            # Write atomically
            data = self.index.model_dump()
            tmp_path = self.paths.index_path.with_suffix('.json.tmp')
            async with await anyio.open_file(tmp_path, 'w', encoding='utf-8') as f:
                await f.write(json.dumps(data, indent=2))
            tmp_path.replace(self.paths.index_path)
        except Exception:
            # Best-effort; do not raise
            pass

    async def finalize(self, history_video_dir: Path | None = None, started_at: float | None = None, ended_at: float | None = None) -> None:
        self.index.started_at = started_at or self.index.started_at
        self.index.ended_at = ended_at or self.index.ended_at
        video_dir = history_video_dir or self.paths.video_dir
        try:
            # Pick the newest video file in the directory
            if video_dir.exists():
                candidates = sorted(video_dir.glob('*.*'), key=lambda p: p.stat().st_mtime, reverse=True)
                if candidates:
                    self.index.video_path = str(candidates[0])
        except Exception:
            pass
        await self._write_index_partial()
        await self.close()


