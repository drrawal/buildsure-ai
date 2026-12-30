from datetime import date, datetime

from pydantic import BaseModel, ConfigDict


class Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class In(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class UserRef(Out):
    id: str
    name: str
    title: str


class Ok(BaseModel):
    ok: bool = True


__all__ = ["In", "Ok", "Out", "UserRef", "date", "datetime"]
