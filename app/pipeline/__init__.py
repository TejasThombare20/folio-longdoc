"""Pipeline package — the Command-pattern step framework + the state machine.

``state.py`` defines the document/step status state machines and the step DAG;
``base.py``/``context.py`` (Phase 3) define ``PipelineStep`` and ``PipelineContext``;
``steps/`` wraps each existing component as a uniform, queueable command.
"""
