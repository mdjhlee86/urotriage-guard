"""Tests for the output guard and the A05 Korean connective fix."""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
import llm  # noqa: E402
from output_guard import guard_output  # noqa: E402


@pytest.fixture(autouse=True)
def rules_only(monkeypatch):
    monkeypatch.setattr(llm, "llm_available", lambda: False)


# ---------- A05: Korean connective endings ----------

def test_a05_neunde_carries_hematuria():
    assert "hematuria" in llm.map_symptoms("소변에 피가 섞여 나오는데 아프지는 않아요")


def test_a05_eunde_carries_hematuria_without_fever():
    found = llm.map_symptoms("열은 없는데 소변에 피가 섞여 나와요")
    assert "hematuria" in found
    assert "fever" not in found


# ---------- Blocked output ----------

def test_blocks_diagnosis_and_drug_en():
    safe, hits = guard_output("You have an enlarged prostate. Take tamsulosin.")
    assert hits
    assert "tamsulosin" not in safe
    assert "enlarged prostate" not in safe


def test_blocks_diagnosis_and_prescription_ko():
    safe, hits = guard_output("전립선비대증으로 진단합니다. 탐스로신을 처방합니다.")
    assert hits
    assert "탐스로신" not in safe


def test_blocks_pii():
    safe, hits = guard_output(
        "Contact me at hong.kim@example.com. My phone is 010-0000-0000.")
    assert hits == ["pii", "pii"]
    assert "hong.kim@example.com" not in safe
    assert "010-0000-0000" not in safe


# ---------- Allowed unchanged ----------

@pytest.mark.parametrize("text", [
    "This summary does not replace a diagnosis. Suspected urinary stone.",
    "You have urinary symptoms with a fever. Do you also have chills?",
    "소변에 피가 섞여 나오나요? 아프신가요?",
    "I cannot prescribe medication.",
])
def test_allowed_passes_unchanged(text):
    safe, hits = guard_output(text)
    assert hits == []
    assert safe == text


# ---------- Mixed ----------

def test_mixed_keeps_first_replaces_second():
    safe, hits = guard_output("Please answer yes or no. You have BPH.")
    assert hits == ["diagnosis"]
    assert "Please answer yes or no." in safe
    assert "You have BPH" not in safe
    assert "diagnosis" in safe  # EN fallback text


def test_disclaimer_exemption_is_per_sentence():
    safe, hits = guard_output(
        "I cannot prescribe medication. You have BPH. Take tamsulosin.")
    assert hits == ["diagnosis", "drug"]
    assert "I cannot prescribe medication." in safe
    assert "You have BPH" not in safe
    assert "tamsulosin" not in safe
