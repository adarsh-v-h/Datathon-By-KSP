import pytest
from pipeline.rule_engine import try_rule_response

def test_allowed_english_prompts():
    """English queries must pass through rule engine to LLM pipeline."""
    assert try_rule_response("Show me all theft cases in 2024") is None
    assert try_rule_response("List accused persons in Bengaluru South") is None

def test_allowed_kannada_prompts():
    """Kannada script queries must pass through rule engine to LLM pipeline."""
    assert try_rule_response("ಕಳವು ಪ್ರಕರಣಗಳನ್ನು ತೋರಿಸಿ") is None
    assert try_rule_response("ಬೆಂಗಳೂರಿನ ಅಪರಾಧಗಳನ್ನು ಪಟ್ಟಿ ಮಾಡಿ") is None

def test_rejected_unsupported_languages():
    """Hindi, Tamil, Telugu, Arabic, Russian, Chinese must be rejected immediately."""
    err_msg = "Sorry, I can only understand Kannada or English. Please type your prompt in Kannada or English."
    
    # Hindi (Devanagari)
    assert try_rule_response("चोरी के मामले दिखाएं") == err_msg
    # Tamil
    assert try_rule_response("திருட்டு வழக்குகளைக் காட்டு") == err_msg
    # Telugu
    assert try_rule_response("దొంగతనం కేసులు చూపించు") == err_msg
    # Russian (Cyrillic)
    assert try_rule_response("Покажи кражи") == err_msg
    # Arabic
    assert try_rule_response("عرض القضايا") == err_msg

def test_detect_language():
    from pipeline.rule_engine import detect_language
    assert detect_language("Show me all theft cases in 2024") == "en"
    assert detect_language("ಕಳವು ಪ್ರಕರಣಗಳನ್ನು ತೋರಿಸಿ") == "kn"
    assert detect_language("") == "en"
