"""Shared, versioned evaluation flow for Polaris v0.2.

``evalkit`` is a driver tier, like ``analysis``: it may wire transport, adapters and
graders together. Nothing in ``grader``, ``adapters`` or ``customers`` may import it.
"""
