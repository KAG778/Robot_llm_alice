"""LLM 结构化输出解析器"""
import yaml
from typing import TypeVar, Type, Optional
from pydantic import BaseModel, ValidationError

from .ports import LlmPort, ChatMessage


T = TypeVar('T', bound=BaseModel)


class StructuredOutputError(Exception):
    """结构化输出解析错误"""
    def __init__(self, raw_output: str, validation_error: str, attempts: int):
        self.raw_output = raw_output
        self.validation_error = validation_error
        self.attempts = attempts
        super().__init__(f"Failed to parse structured output after {attempts} attempts: {validation_error}")


class StructuredOutputParser:
    """
    结构化输出解析器

    遵循 PocketFlow 原则：
    1. YAML 格式（减少转义错误）
    2. Ask-Verify-Retry 循环
    3. 注释嵌入推理过程
    """

    def __init__(
        self,
        llm: LlmPort,
        max_retries: int = 3,
        temperature: float = 0.2,
    ):
        self.llm = llm
        self.max_retries = max_retries
        self.temperature = temperature

    def parse(
        self,
        output_type: Type[T],
        system_prompt: str,
        user_prompt: str,
        examples: Optional[str] = None,
    ) -> T:
        """
        解析 LLM 输出为指定类型

        Args:
            output_type: 目标 Pydantic 类型
            system_prompt: 系统提示词
            user_prompt: 用户输入
            examples: 可选的示例

        Returns:
            解析后的对象

        Raises:
            StructuredOutputError: 多次重试后仍失败
        """

        format_instruction = self._build_format_instruction(output_type)
        full_system = f"{system_prompt}\n\n{format_instruction}"
        if examples:
            full_system += f"\n\n## 示例\n{examples}"

        last_error = ""
        last_output = ""

        for attempt in range(self.max_retries):
            messages = [
                ChatMessage(role="system", content=full_system),
                ChatMessage(role="user", content=user_prompt),
            ]

            if attempt > 0 and last_error:
                messages.append(ChatMessage(
                    role="user",
                    content=f"上次输出格式错误：{last_error}\n请重新输出正确的 YAML 格式。"
                ))

            result = self.llm.chat(messages, temperature=self.temperature)
            last_output = result.content

            try:
                parsed = self._parse_yaml_output(result.content, output_type)
                return parsed
            except (yaml.YAMLError, ValidationError) as e:
                last_error = str(e)
                continue

        raise StructuredOutputError(last_output, last_error, self.max_retries)

    def _build_format_instruction(self, output_type: Type[BaseModel]) -> str:
        """构建格式说明"""
        schema = output_type.model_json_schema()
        properties = schema.get("properties", {})
        required = schema.get("required", [])

        fields_desc = []
        for name, prop in properties.items():
            field_type = prop.get("type", "any")
            desc = prop.get("description", "")
            req_mark = "!" if name in required else ""
            fields_desc.append(f"  {name}{req_mark}: {field_type}  # {desc}")

        fields_str = "\n".join(fields_desc)

        return f"""## 输出格式要求

请严格按照以下 YAML 格式输出，不要输出其他内容：

```yaml
# 推理过程（必填，写在注释中）
# 1. 分析用户意图...
# 2. 识别关键实体...
# 3. 判断置信度...

{fields_str}
```

注意：
- 使用 YAML 格式，不是 JSON
- 在注释中写明推理过程
- 字段名后的 ! 表示必填字段
"""

    def _parse_yaml_output(self, content: str, output_type: Type[T]) -> T:
        """解析 YAML 输出"""
        # 提取 YAML 代码块
        if "```yaml" in content:
            start = content.index("```yaml") + 7
            end = content.index("```", start)
            yaml_content = content[start:end].strip()
        elif "```" in content:
            start = content.index("```") + 3
            end = content.index("```", start)
            yaml_content = content[start:end].strip()
        else:
            yaml_content = content.strip()

        data = yaml.safe_load(yaml_content)
        return output_type.model_validate(data)
