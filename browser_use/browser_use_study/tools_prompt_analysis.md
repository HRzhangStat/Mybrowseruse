Agent 工具与 Prompt 注入机制研究

一、Agent 可调用的工具来源
- 默认工具注册点：`browser_use/tools/service.py` 的 `class Tools` 在初始化时通过 `self.registry.action(...)` 装饰器批量注册动作（工具）。核心内置动作包括：`search`、`navigate`、`go_back`、`wait`、`click`、`input`、`upload_file`、`switch`、`close`、`extract`、`scroll`、`send_keys`、`find_text`、`screenshot`、`dropdown_options`、`select_dropdown`、文件系统相关 `write_file`、`replace_file`、`read_file`、`evaluate`、以及 `done`（或结构化 `done`）。
- 注册实现：`browser_use/tools/registry/service.py` 的 `Registry.action()` 负责：
  - 归一化函数签名（将工具实现包装为仅接收 kwargs），
  - 生成或使用 Pydantic `param_model`，
  - 将 `RegisteredAction` 放入 `ActionRegistry.actions`。

二、Agent 如何得到“当前可用工具集合”
- `Agent.__init__` 若未传入 `tools`，则创建 `Tools()`（可通过 `exclude_actions` 屏蔽如 `screenshot`）。
- 初始阶段构建动作模型：
  - `self.ActionModel = self.tools.registry.create_action_model()`
  - `self.AgentOutput = AgentOutput.type_with_custom_actions(self.ActionModel)`（或 no_thinking/flash 变体）
  - `self.DoneActionModel = self.tools.registry.create_action_model(include_actions=['done'])`
- 每步前上下文准备：在 `_prepare_context()` 中按当前 URL 重新过滤动作模型：
  - `await self._update_action_models_for_page(browser_state_summary.url)`（内部会再次调用 `create_action_model(page_url=...)`）
  - 同时生成“页面特定动作描述”：`page_filtered_actions = self.tools.registry.get_prompt_description(browser_state_summary.url)`

三、工具描述如何进入 Prompt
- 系统提示模板：`browser_use/agent/system_prompt*.md`（或自定义 myagent 对应文件）由 `SystemPrompt` 读取，初始系统消息不直接拼接工具列表；
- 运行时用户消息拼接：`MessageManager.create_state_messages()` 构造 `AgentMessagePrompt`，其 `get_user_message()` 会在 `<page_specific_actions>` 区块插入 `page_filtered_actions`（若有）：
  - 这些描述来自 `ActionRegistry.get_prompt_description(page_url)`，逐个 `RegisteredAction.prompt_description()` 生成，格式为：`name: description. (param=type (desc), ...)`；
  - 过滤规则：
    - 无 URL 时（系统级描述）：仅包含 `domains is None` 的动作；
    - 有 URL 时：仅包含匹配 `domains` 过滤的动作（未过滤的动作已在系统级场景出现，不重复）。

四、工具 Schema 如何传给 LLM
- 动态工具 schema：`Registry.create_action_model(page_url)` 基于可用动作构造并返回一个 Union Pydantic 模型 `ActionModel`；
- LLM 调用：`Agent` 在发起推理时将 `AgentOutput`（内含 `ActionModel` 字段定义）作为 `output_format` 传入各 LLM 客户端的 `ainvoke()`：
  - OpenAI 路径（`llm/openai/chat.py`）：当提供 `output_format` 时，使用 OpenAI 的 `response_format=json_schema` 返回严格 JSON，必要时把 schema 追加到 system prompt `<json_schema>`；
  - DeepSeek 路径（`llm/deepseek/chat.py`）：当 `tools` 或 `output_format` 存在时，转换为 function calling 的 `tools` 结构；
  - 其他供应商客户端亦有各自实现，但共同点是由 `output_format` 驱动将 Action schema 传给模型。

五、关键代码引用
```710:725:browser_use/agent/service.py
		# Update action models with page-specific actions
		self.logger.debug(f'📝 Step {self.state.n_steps}: Updating action models...')
		await self._update_action_models_for_page(browser_state_summary.url)

		# Get page-specific filtered actions
		page_filtered_actions = self.tools.registry.get_prompt_description(browser_state_summary.url)

		# Page-specific actions will be included directly in the browser_state message
		self.logger.debug(f'💬 Step {self.state.n_steps}: Creating state messages for context...')

		self._message_manager.create_state_messages(
			browser_state_summary=browser_state_summary,
			model_output=self.state.last_model_output,
			result=self.state.last_result,
			step_info=step_info,
			use_vision=self.settings.use_vision,
			page_filtered_actions=page_filtered_actions if page_filtered_actions else None,
			sensitive_data=self.sensitive_data,
			available_file_paths=self.available_file_paths,  # Always pass current available_file_paths
		)
```

```340:357:browser_use/agent/message_manager/service.py
		# Create single state message with all content
		assert browser_state_summary
		state_message = AgentMessagePrompt(
			browser_state_summary=browser_state_summary,
			file_system=self.file_system,
			agent_history_description=self.agent_history_description,
			read_state_description=self.state.read_state_description,
			task=self.task,
			include_attributes=self.include_attributes,
			step_info=step_info,
			page_filtered_actions=page_filtered_actions,
			sensitive_data=self.sensitive_data_description,
			available_file_paths=available_file_paths,
			screenshots=screenshots,
			vision_detail_level=self.vision_detail_level,
			include_recent_events=self.include_recent_events,
			sample_images=self.sample_images,
		).get_user_message(effective_use_vision)
```

```116:143:browser_use/tools/registry/views.py
def get_prompt_description(self, page_url: str | None = None) -> str:
	"""Get a description of all actions for the prompt

	Args:
		page_url: If provided, filter actions by URL using domain filters.

	Returns:
		A string description of available actions.
		- If page is None: return only actions with no page_filter and no domains (for system prompt)
		- If page is provided: return only filtered actions that match the current page (excluding unfiltered actions)
	"""
	if page_url is None:
		# For system prompt (no URL provided), include only actions with no filters
		return '\n'.join(action.prompt_description() for action in self.actions.values() if action.domains is None)

	# only include filtered actions for the current page URL
	filtered_actions = []
	for action in self.actions.values():
		if not action.domains:
			# skip actions with no filters, they are already included in the system prompt
			continue

		# Check domain filter
		if self._match_domains(action.domains, page_url):
			filtered_actions.append(action)

	return '\n'.join(action.prompt_description() for action in filtered_actions)
```

```600:620:browser_use/agent/service.py
def _setup_action_models(self) -> None:
	"""Setup dynamic action models from tools registry"""
	# Initially only include actions with no filters
	self.ActionModel = self.tools.registry.create_action_model()
	# Create output model with the dynamic actions
	if self.settings.flash_mode:
		self.AgentOutput = AgentOutput.type_with_custom_actions_flash_mode(self.ActionModel)
	elif self.settings.use_thinking:
		self.AgentOutput = AgentOutput.type_with_custom_actions(self.ActionModel)
	else:
		self.AgentOutput = AgentOutput.type_with_custom_actions_no_thinking(self.ActionModel)

	# used to force the done action when max_steps is reached
	self.DoneActionModel = self.tools.registry.create_action_model(include_actions=['done'])
	if self.settings.flash_mode:
		self.DoneAgentOutput = AgentOutput.type_with_custom_actions_flash_mode(self.DoneActionModel)
	elif self.settings.use_thinking:
		self.DoneAgentOutput = AgentOutput.type_with_custom_actions(self.DoneActionModel)
	else:
		self.DoneAgentOutput = AgentOutput.type_with_custom_actions_no_thinking(self.DoneActionModel)
```

```210:225:browser_use/llm/openai/chat.py
				# Add JSON schema to system prompt if requested
				if self.add_schema_to_system_prompt and openai_messages and openai_messages[0]['role'] == 'system':
					schema_text = f'\n<json_schema>\n{response_format}\n</json_schema>'
					if isinstance(openai_messages[0]['content'], str):
						openai_messages[0]['content'] += schema_text
					elif isinstance(openai_messages[0]['content'], Iterable):
						openai_messages[0]['content'] = list(openai_messages[0]['content']) + [
							ChatCompletionContentPartTextParam(text=schema_text, type='text')
						]

				# Return structured response
				response = await self.get_client().chat.completions.create(
					model=self.model,
					messages=openai_messages,
					response_format=ResponseFormatJSONSchema(json_schema=response_format, type='json_schema'),
					**model_params,
				)
```

六、结论（要点）
- 可用工具集合来源于 `Tools` 中注册的所有 `@self.registry.action` 动作，名称即函数名，描述为装饰器入参 `description`，参数模型统一为 Pydantic。
- 工具“描述性清单”通过 `ActionRegistry.get_prompt_description()` 在每步状态消息中以 `<page_specific_actions>` 注入，便于 LLM 基于当前页面上下文选择合适工具。
- 工具“调用 schema”通过 `Registry.create_action_model()` 动态聚合为 Pydantic Union，并作为 `AgentOutput` 的一部分传给 LLM，使模型以严格结构输出要调用的动作与参数。
- 系统 Prompt 模板不直接罗列全部工具；页面相关工具在用户消息中动态注入，且跨供应商的客户端会基于 `output_format` 提供严格结构或函数调用协议。


