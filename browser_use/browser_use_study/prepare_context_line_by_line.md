### `_prepare_context` 逐行解析（browser_use/myagent/service.py）

> 代码范围：L689-L736

—— 本方法用于在每个步骤开始时收集浏览器状态、检查下载、更新页面相关动作模型，并构建传入 LLM 的上下文消息。

---

- L689: `async def _prepare_context(self, step_info: AgentStepInfo | None = None) -> BrowserStateSummary:`
  - 定义异步方法 `_prepare_context`，可选参数 `step_info` 携带当前步骤的额外元信息；返回类型为 `BrowserStateSummary`，表示汇总后的浏览器状态。

- L690: `"""Prepare the context for the step: browser state, action models, page actions"""`
  - 方法文档字符串：说明该方法会为本次步骤准备上下文，包括浏览器状态、动作模型以及页面动作。

- L691: `# step_start_time is now set in step() method`
  - 备注：步骤开始时间现在在外层的 `step()` 方法里设置，而不是在这里。

- L693: `assert self.browser_session is not None, 'BrowserSession is not set up'`
  - 断言 `browser_session` 已初始化；若未设置则抛出断言错误，防止后续对会话的空引用。

- L695: `self.logger.debug(f'🌐 Step {self.state.n_steps}: Getting browser state...')`
  - Debug 日志：记录当前步骤编号，开始获取浏览器状态。

- L697: `self.logger.debug('📸 Requesting browser state with include_screenshot=True')`
  - Debug 日志：明确这次请求浏览器状态时会强制包含截图。

- L698-L701:
  ```
  browser_state_summary = await self.browser_session.get_browser_state_summary(
      include_screenshot=True,
      include_recent_events=self.include_recent_events,
  )
  ```
  - 调用浏览器会话获取状态摘要：
    - `include_screenshot=True`：无论 `use_vision` 是否启用，都抓取截图（方便后续云端同步/审计）。
    - `include_recent_events=self.include_recent_events`：按设置决定是否包含最近事件（如网络/控制台/下载等）。
  - 结果保存到 `browser_state_summary`，其中可能包含当前 URL、标题、DOM 摘要、截图字节、最近事件等。

- L702-L705:
  ```
  if browser_state_summary.screenshot:
      self.logger.debug(f'📸 Got browser state WITH screenshot, length: {len(browser_state_summary.screenshot)}')
  else:
      self.logger.debug('📸 Got browser state WITHOUT screenshot')
  ```
  - 根据是否拿到截图输出不同的 Debug 日志；若有截图同时记录其字节长度，便于诊断截图质量和体积。

- L707: `# Check for new downloads after getting browser state (catches PDF auto-downloads and previous step downloads)`
  - 备注：在拿到浏览器状态之后检查是否有新下载（包括自动下载的 PDF 或上一步触发但此时才完成的下载）。

- L708: `await self._check_and_update_downloads(f'Step {self.state.n_steps}: after getting browser state')`
  - 异步调用内部下载检查逻辑：根据当前步骤上下文字符串标记来源；如果检测到新下载，会更新内部状态（如可用文件路径集合）。

- L710: `self._log_step_context(browser_state_summary)`
  - 将本步骤的关键上下文信息（如 URL、标题、可交互元素数、事件计数等）输出到日志/观察系统，便于调试或追踪。

- L711: `await self._check_stop_or_pause()`
  - 检查代理是否被“暂停/停止”；若处于暂停/停止状态，这里会中断或挂起后续流程，保证外部控制即时生效。

- L713: `# Update action models with page-specific actions`
  - 备注：即将基于当前页面更新“动作模型”，将页面特定的可用动作纳入模型/提示。

- L714: `self.logger.debug(f'📝 Step {self.state.n_steps}: Updating action models...')`
  - Debug 日志：记录开始更新动作模型。

- L715: `await self._update_action_models_for_page(browser_state_summary.url)`
  - 根据当前页面 URL，更新动作模型（例如根据站点/路由加载特定的点击、输入、导航、下载等动作约束或模板）。

- L717: `# Get page-specific filtered actions`
  - 备注：准备获取“页面特定的过滤后动作”，用于给模型更精准的可选动作清单描述。

- L718: `page_filtered_actions = self.tools.registry.get_prompt_description(browser_state_summary.url)`
  - 向 `tools.registry` 查询与当前 URL 相关的提示描述（可能是动作集合/限制/最佳实践），返回用于提示工程的文本片段或结构化描述。

- L720: `# Page-specific actions will be included directly in the browser_state message`
  - 备注：这些页面特定动作会被直接包含进后续的“浏览器状态消息”中，供 LLM 决策时参考。

- L721: `self.logger.debug(f'💬 Step {self.state.n_steps}: Creating state messages for context...')`
  - Debug 日志：记录即将创建上下文消息（供 LLM 输入）。

- L723-L732:
  ```
  self._message_manager.create_state_messages(
      browser_state_summary=browser_state_summary,
      model_output=self.state.last_model_output,
      result=self.state.last_result,
      step_info=step_info,
      use_vision=self.settings.use_vision,
      page_filtered_actions=page_filtered_actions if page_filtered_actions else None,
      sensitive_data=self.sensitive_data,
      available_file_paths=self.available_file_paths,
  )
  ```
  - 构建“状态消息”并交给消息管理器缓存/维护，用于后续 LLM 调用：
    - `browser_state_summary`：本步骤最新的浏览器状态。
    - `model_output`/`result`：上一步模型输出与动作执行结果，可帮助模型保持连贯上下文。
    - `step_info`：与步骤相关的额外信息（如重试次数、来源事件等）。
    - `use_vision`：是否启用视觉能力，提示后续是否应提供或强调截图信息。
    - `page_filtered_actions`：页面特定的动作描述（可能为空），用于引导模型选择更合适的动作。
    - `sensitive_data`：敏感字段合集，消息管理器可据此进行脱敏/隐藏。
    - `available_file_paths`：当前代理工作目录中可供模型操作/引用的文件路径集合，便于文件读写类动作。

- L734: `await self._force_done_after_last_step(step_info)`
  - 若根据 `step_info` 判断已经达到最后一步或满足“任务可结束”的条件，则强制将代理状态置为完成，避免不必要的后续循环。

- L735: `await self._force_done_after_failure()`
  - 若检测到前序步骤已标记为失败并需要终止，则在此强制结束，保证失败状态被及时传播。

- L736: `return browser_state_summary`
  - 返回刚获取并用于构建上下文的 `BrowserStateSummary`，供后续步骤（如模型调用与动作执行）继续使用。

---

#### 小结
- 该方法负责：获取浏览器快照（含截图）、同步新下载、记录上下文、刷新页面特定动作、构建供 LLM 使用的消息，并在必要时根据任务/失败状态提前终止。
- 强制截图与可用文件路径的纳入，有助于提升外部可观测性与工具调用的上下文完整性。


