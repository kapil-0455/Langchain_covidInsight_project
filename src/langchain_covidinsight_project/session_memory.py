"""Per-Streamlit-session LangChain message memory for short follow-ups."""

from __future__ import annotations

from dataclasses import dataclass, field

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage


@dataclass
class LangChainSessionMemory:
    """Keep a bounded sequence of LangChain messages in the user's app session."""

    messages: list[BaseMessage] = field(default_factory=list)
    max_messages: int = 12

    def add_user_message(self, content: str) -> None:
        self._append(HumanMessage(content=content))

    def add_ai_message(self, content: str) -> None:
        self._append(AIMessage(content=content))

    def _append(self, message: BaseMessage) -> None:
        self.messages.append(message)
        if len(self.messages) > self.max_messages:
            del self.messages[:-self.max_messages]
