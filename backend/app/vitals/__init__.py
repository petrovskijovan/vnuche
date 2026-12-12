"""Vital-sign sensors (sensor-plan.md): ingest, rule layer, learned model, caregiver alerts.

features.py and rules.py are numpy-only and shared with ml/sensors/ (training and evaluation),
so the model sees the same numbers in training and in production.
"""
