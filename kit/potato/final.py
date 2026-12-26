"""The version that is handed in: every tested setting is on, without any option.

Round 2 starts the class that submission.json names and passes no options. Its first listed model is
V Flash, so the models are named here by their last part and looked up in VNPTAI_MODELS.
"""

from pydantic import Field

from .agent import Potato, PotatoOptions


class FinalOptions(PotatoOptions):
    model_id: str | None = Field(default="v-pro", min_length=1)
    desktop_model: str | None = Field(default="v-pro", min_length=1)
    thinking: bool = True
    max_turns: int = Field(default=60, ge=1, le=80)
    extended: bool = True
    python_state: bool = True
    web_python: bool = True
    site_data: bool = True
    typed_hint: bool = True
    code_check: bool = True
    audit: bool = True
    second_solution: bool = True
    documents: bool = True
    double_read: bool = True
    prefetch: bool = True
    brief: bool = True
    parallel_brief: bool = True
    stream: bool = True
    keep_work: bool = True
    stand_in: str | None = Field(default="v-flash", min_length=1)


class FinalPotato(Potato):
    options_model = FinalOptions
    options: FinalOptions
