import logging
from typing import Any

from browser_use.llm.messages import AssistantMessage, BaseMessage, SystemMessage, UserMessage


def _message_text(message: BaseMessage) -> str:
    if isinstance(message, (SystemMessage, UserMessage, AssistantMessage)):
        try:
            return message.text
        except Exception:
            pass
    content = getattr(message, 'content', '')
    return content if isinstance(content, str) else str(content)


def log_llm_request(messages: list[BaseMessage], provider: str | None = None, model: str | None = None) -> None:
    logger = logging.getLogger('browser_use.llm')
    if not logger.isEnabledFor(logging.DEBUG):
        return

    header = f'📤 LLM Request{" [" + provider + "]" if provider else ""}{" (" + model + ")" if model else ""}'
    logger.debug(header)

    for idx, m in enumerate(messages):
        # 跳过 SystemMessage，避免在 DEBUG 下输出冗长的 system prompt
        if isinstance(m, SystemMessage):
            continue
        role = getattr(m, 'role', 'unknown')
        text = _message_text(m)
        logger.debug(f'  [{idx:02d}] {role}: {text}')


def log_llm_response_text(text: str, provider: str | None = None, model: str | None = None) -> None:
    logger = logging.getLogger('browser_use.llm')
    if not logger.isEnabledFor(logging.DEBUG):
        return

    header = f'📥 LLM Response{" [" + provider + "]" if provider else ""}{" (" + model + ")" if model else ""}'
    logger.debug(header)
    logger.debug(f'  assistant: {text}')


def log_llm_response_parsed(parsed: Any, provider: str | None = None, model: str | None = None) -> None:
    logger = logging.getLogger('browser_use.llm')
    if not logger.isEnabledFor(logging.DEBUG):
        return

    header = f'📥 LLM Response (structured){" [" + provider + "]" if provider else ""}{" (" + model + ")" if model else ""}'
    logger.debug(header)
    try:
        if hasattr(parsed, 'model_dump_json'):
            logger.debug(parsed.model_dump_json())
        elif hasattr(parsed, 'model_dump'):
            logger.debug(str(parsed.model_dump()))
        else:
            logger.debug(str(parsed))
    except Exception:
        logger.debug(str(parsed))


