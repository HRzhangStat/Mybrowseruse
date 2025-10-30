## 浏览器代理（browser-use）日志落盘位置与规则分析

### 结论速览
- **默认行为（无文件路径配置时）**: 仅输出到控制台（stdout），不写入文件。
- **何时写入文件**:
  - 设置环境变量：`BROWSER_USE_DEBUG_LOG_FILE`、`BROWSER_USE_INFO_LOG_FILE` 为文件路径；或
  - 代码中显式调用 `setup_logging(debug_log_file=..., info_log_file=...)`。
- **你当前环境的实际情况**:
  - 已存在文件：`/home/zhanghairong/browser-use/browser_use/debug.log` 与 `/home/zhanghairong/browser-use/browser_use/info.log`，说明之前通过环境变量或代码参数启用了文件日志落盘。
- **日志等级控制**: 由 `BROWSER_USE_LOGGING_LEVEL` 控制（如 `debug`/`info`/`result` 等）。

---

### 行为来自哪里
1) 模块导入即初始化（除非显式禁用）：

```1:21:browser_use/__init__.py
import os
from typing import TYPE_CHECKING

from browser_use.logging_config import setup_logging

# Only set up logging if not in MCP mode or if explicitly requested
if os.environ.get('BROWSER_USE_SETUP_LOGGING', 'true').lower() != 'false':
    from browser_use.config import CONFIG

    # Get log file paths from config/environment
    debug_log_file = getattr(CONFIG, 'BROWSER_USE_DEBUG_LOG_FILE', None)
    info_log_file = getattr(CONFIG, 'BROWSER_USE_INFO_LOG_FILE', None)

    # Set up logging with file handlers if specified
    logger = setup_logging(debug_log_file=debug_log_file, info_log_file=info_log_file)
else:
    import logging

    logger = logging.getLogger('browser_use')
```

- 说明：默认导入 `browser_use` 时会调用 `setup_logging(...)`。若设置 `BROWSER_USE_SETUP_LOGGING=false` 则跳过自动初始化（例如 TUI/MCP 模式会这样做）。

2) 文件落盘在何处配置：

```64:89:browser_use/logging_config.py
def setup_logging(stream=None, log_level=None, force_setup=False, debug_log_file=None, info_log_file=None):
    """Setup logging configuration for browser-use.
    ...
    debug_log_file: Path to log file for debug level logs only
    info_log_file: Path to log file for info level logs only
    """
    # ...
    # Clear existing handlers
    root = logging.getLogger()
    root.handlers = []
```

```139:153:browser_use/logging_config.py
# Create debug log file handler
if debug_log_file:
    debug_handler = logging.FileHandler(debug_log_file, encoding='utf-8')
    debug_handler.setLevel(logging.DEBUG)
    debug_handler.setFormatter(BrowserUseFormatter('%(asctime)s - %(levelname)-8s [%(name)s] %(message)s', logging.DEBUG))
    file_handlers.append(debug_handler)
    root.addHandler(debug_handler)

# Create info log file handler
if info_log_file:
    info_handler = logging.FileHandler(info_log_file, encoding='utf-8')
    info_handler.setLevel(logging.INFO)
    info_handler.setFormatter(BrowserUseFormatter('%(asctime)s - %(levelname)-8s [%(name)s] %(message)s', logging.INFO))
    file_handlers.append(info_handler)
    root.addHandler(info_handler)
```

- 说明：只有当 `debug_log_file` 或 `info_log_file` 有值时，才会添加对应的文件处理器，开始向文件写日志。

3) 这些路径从哪里来（环境变量配置项）：

```185:194:browser_use/config.py
# Logging and telemetry
BROWSER_USE_LOGGING_LEVEL: str = Field(default='info')
CDP_LOGGING_LEVEL: str = Field(default='WARNING')
BROWSER_USE_DEBUG_LOG_FILE: str | None = Field(default=None)
BROWSER_USE_INFO_LOG_FILE: str | None = Field(default=None)
ANONYMIZED_TELEMETRY: bool = Field(default=True)
BROWSER_USE_CLOUD_SYNC: bool | None = Field(default=None)
```

- 说明：默认值均为 `None`，即默认不落盘。需要通过环境变量或代码参数进行启用。

4) 示例代码对日志的影响：
   - 绝大多数 example 并不会自行指定落盘路径，因而是否落盘取决于你设置的环境变量。
   - 个别示例（如 Slack 集成）会显式调用 `setup_logging()`，但不传入文件路径参数，仍然遵循上述环境变量配置。

```20:24:examples/integrations/slack/slack_api.py
from browser_use.logging_config import setup_logging

setup_logging()
logger = logging.getLogger('slack')
```

---

### 与 CLI/TUI/MCP 的关系
- CLI 单次任务（oneshot）会将 `BROWSER_USE_LOGGING_LEVEL` 设置为 `result`，但不会强制写文件；仍需 `*_LOG_FILE` 变量来启用落盘。
- Textual UI 与 MCP 模式通常会设置 `BROWSER_USE_SETUP_LOGGING=false`，避免自动输出到 stdout/stderr；与文件落盘同理，仍取决于是否提供文件路径。

---

### 你当前仓库的实际文件
- 观察到文件：
  - `/home/zhanghairong/browser-use/browser_use/debug.log`
  - `/home/zhanghairong/browser-use/browser_use/info.log`

这表明此前在环境（或 .env）中设置过：

```bash
export BROWSER_USE_DEBUG_LOG_FILE="/home/zhanghairong/browser-use/browser_use/debug.log"
export BROWSER_USE_INFO_LOG_FILE="/home/zhanghairong/browser-use/browser_use/info.log"
```

或在某段代码中调用了：

```python
from browser_use.logging_config import setup_logging
setup_logging(
    debug_log_file="/home/zhanghairong/browser-use/browser_use/debug.log",
    info_log_file="/home/zhanghairong/browser-use/browser_use/info.log",
)
```

---

### 如何自定义/定位日志落盘
- **仅控制台输出**（默认）: 不设置 `BROWSER_USE_DEBUG_LOG_FILE`/`BROWSER_USE_INFO_LOG_FILE`。
- **同时写入文件**: 设置任意一个或两个：

```bash
export BROWSER_USE_LOGGING_LEVEL=debug  # 可选：更详细
export BROWSER_USE_DEBUG_LOG_FILE="/path/to/debug.log"   # 可选
export BROWSER_USE_INFO_LOG_FILE="/path/to/info.log"     # 可选
```

- **在示例/脚本中显式指定**：调用 `setup_logging(debug_log_file=..., info_log_file=...)`。

---

### 额外说明：命名管道（不是文件落盘）
`setup_log_pipes(session_id, base_dir)` 会创建命名管道（如 `agent.pipe`、`cdp.pipe`、`events.pipe`）用于实时流式消费日志，并非写入普通文件：

```284:326:browser_use/logging_config.py
def setup_log_pipes(session_id: str, base_dir: str | None = None):
    """Setup named pipes for log streaming.
    ...
    agent_handler = FIFOHandler(str(pipe_dir / 'agent.pipe'))
    # ...
    cdp_handler = FIFOHandler(str(pipe_dir / 'cdp.pipe'))
    # ...
    event_handler = FIFOHandler(str(pipe_dir / 'events.pipe'))
```

---

### 最终结论
- **运行 examples 时日志写到哪**：
  - 若未设置文件路径：只在控制台显示，不落盘。
  - 若设置了 `BROWSER_USE_DEBUG_LOG_FILE`/`BROWSER_USE_INFO_LOG_FILE` 或在代码里传入了对应参数：写入指定文件路径。
  - 当前环境下已在 `browser_use/` 目录下看到 `debug.log` 与 `info.log`，说明已启用文件落盘，文件路径即这两个绝对路径。


