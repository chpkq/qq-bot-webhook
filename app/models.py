from pydantic import BaseModel, Field, field_validator


class SendMessageRequest(BaseModel):
    qq_number: str = Field(
        ...,
        min_length=5,
        max_length=12,
        pattern=r"^[1-9]\d{4,11}$",
        description="普通 QQ 号",
    )
    title: str = Field(..., min_length=1, max_length=10000, description="消息标题")
    content: str = Field(..., min_length=1, max_length=10000, description="消息内容")

    @field_validator("qq_number", mode="before")
    @classmethod
    def normalize_qq_number(cls, value: object) -> str:
        return str(value).strip()

    @field_validator("title", "content")
    @classmethod
    def reject_blank_text(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("标题或消息内容不能为空")
        return normalized

    @property
    def combined_message(self) -> str:
        return f"{self.title}\n{self.content}"


class SendMessageResponse(BaseModel):
    success: bool = True
    qq_number: str
    message_id: str
