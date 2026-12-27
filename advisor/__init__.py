"""Narrow evaluation-consulting agent for Polaris v0.2.

A model (live) or a script (offline) only chooses which of eight typed tools to call.
Authority lives in deterministic code: ``state`` says what is legal, ``policy`` says
what may be spent, ``tools`` applies both, and ``store`` makes the outcome durable.
"""
