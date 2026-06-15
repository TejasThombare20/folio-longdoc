"""PipelineStep (Command) + StepResult.

Every pipeline stage is a uniform command: ``execute(ctx) -> StepResult``. Because the
interface is identical for all steps, the runner can run, retry, log, and deploy any of
them the same way — and a step can be moved to its own worker service without touching
its logic.
"""

from __future__ import annotations

import abc
from dataclasses import dataclass, field
from typing import Any

from app.pipeline.context import PipelineContext
from app.pipeline.state import StepName


@dataclass
class StepResult:
    """What a step produced: the data (-> pipeline_steps.output) + metrics."""

    output: dict[str, Any]
    metrics: dict[str, Any] = field(default_factory=dict)


class PipelineStep(abc.ABC):
    #: The step this command implements; set on each concrete subclass.
    name: StepName

    @abc.abstractmethod
    def execute(self, ctx: PipelineContext) -> StepResult:
        raise NotImplementedError
