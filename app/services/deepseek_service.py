"""Adapter DeepSeek untuk fitur generate soal AI.

Kontrak publik identik dengan app/services/ai_service.py (9router) supaya
controller, frontend, dan database tidak perlu diubah:
- generate_soal_with_ai(template) -> BatchQuestionsGenerated
- generate_bulk_soal_with_ai(template, total_questions) -> List[Dict]
- stream_bulk_soal_with_ai(template, total_questions) -> AsyncIterator[Dict]

Prompt bulk, parser JSON, dan normalizer diimpor dari ai_service supaya
struktur soal yang dihasilkan sama persis dengan 9router (satu sumber).
"""

import logging
import os
from typing import Any, AsyncIterator, Dict, List

from dotenv import load_dotenv
from fastapi import HTTPException

from app.models import QuestionTemplate
from app.schemas.soal_generated import BatchQuestionsGenerated
from app.services.ai_provider import DEEPSEEK, get_provider_config
from app.services.ai_service import (
    _build_bulk_prompt,
    _extract_reasoning_details,
    _normalize_bulk_questions,
    _safe_json_load,
)

load_dotenv()

logger = logging.getLogger(__name__)

_SINGLE_MAX_TOKENS = 2500  # sama dengan setelan single model di 9router
_BULK_MAX_TOKENS = 64000


def _drop_invalid_questions(batch: BatchQuestionsGenerated) -> BatchQuestionsGenerated:
    """Buang soal tanpa jawaban benar (paritas dengan _normalize_bulk_questions)."""
    valid = [q for q in batch.questions if any(a.is_correct for a in q.answers)]
    if not valid:
        raise HTTPException(
            status_code=502,
            detail="AI tidak mengembalikan soal dengan jawaban benar.",
        )
    if len(valid) != len(batch.questions):
        logger.warning("DeepSeek: %s soal dibuang karena tanpa jawaban benar", len(batch.questions) - len(valid))
    return BatchQuestionsGenerated(questions=valid)

# Lazy init: client dibuat saat panggilan pertama, bukan saat import (hemat RAM)
_models: Dict[str, Any] = {}


def _get_model(kind: str) -> Any:
    """kind: 'single' | 'bulk' | 'bulk_stream'."""
    if kind not in _models:
        from langchain.chat_models import init_chat_model

        cfg = get_provider_config(DEEPSEEK)
        max_tokens = _SINGLE_MAX_TOKENS if kind == "single" else int(
            os.getenv("BULK_MAX_TOKENS", str(_BULK_MAX_TOKENS))
        )
        logger.info("Initializing DeepSeek model '%s' (%s)...", kind, cfg.model)
        _models[kind] = init_chat_model(
            model=cfg.model,
            model_provider="openai",
            base_url=cfg.base_url,
            api_key=cfg.api_key,
            max_tokens=max_tokens,
            streaming=kind == "bulk_stream",
            model_kwargs={"response_format": {"type": "json_object"}},
        )
    return _models[kind]


def generate_soal_with_ai(template: QuestionTemplate) -> BatchQuestionsGenerated:
    """Kirim template ke DeepSeek, terima BatchQuestionsGenerated berisi 3 soal."""
    # _build_bulk_prompt(total=3) menghasilkan skema JSON yang sama dengan prompt
    # single 9router, jadi tidak perlu prompt kedua yang bisa basi.
    prompt = _build_bulk_prompt(template, 3)

    try:
        model = _get_model("single").with_structured_output(
            BatchQuestionsGenerated, method="json_mode"
        )
        batch = model.invoke(prompt)
    except Exception as e:
        logger.error(f"DeepSeek structured output failed. Fallback manual. Error: {e}")
        try:
            raw_response = _get_model("single").invoke(prompt)
            batch = BatchQuestionsGenerated(**_safe_json_load(raw_response.content))
        except Exception as fallback_e:
            logger.error(f"Error DeepSeek Service: {fallback_e}", exc_info=True)
            raise HTTPException(
                status_code=502,
                detail=f"Koneksi ke layanan AI gagal atau format tidak sesuai: {str(fallback_e)}",
            )

    return _drop_invalid_questions(batch)


def generate_bulk_soal_with_ai(
    template: QuestionTemplate,
    total_questions: int = 100,
) -> List[Dict[str, Any]]:
    """Kirim template ke DeepSeek dan terima JSON banyak soal sekaligus."""
    if total_questions <= 0:
        raise ValueError("total_questions harus lebih dari 0")
    prompt = _build_bulk_prompt(template, total_questions)

    try:
        raw_response = _get_model("bulk").invoke(prompt)
        payload = _safe_json_load(raw_response.content)
        questions = _normalize_bulk_questions(payload, total_questions)
        if not questions:
            raise HTTPException(
                status_code=502,
                detail="AI tidak mengembalikan daftar soal dengan benar.",
            )
        return questions
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error DeepSeek Service (bulk): {e}", exc_info=True)
        raise HTTPException(
            status_code=502,
            detail=f"Koneksi ke layanan AI gagal atau format tidak sesuai: {str(e)}",
        )


async def stream_bulk_soal_with_ai(
    template: QuestionTemplate,
    total_questions: int = 100,
) -> AsyncIterator[Dict[str, Any]]:
    """Streaming token per token untuk bulk generation.

    Catatan: endpoint DeepSeek mengirim reasoning di field reasoning_content yang
    dibuang langchain-openai, jadi event thinking hanya muncul kalau provider
    menyediakannya lewat reasoning_details atau tag  thinking di konten.
    """
    if total_questions <= 0:
        raise ValueError("total_questions harus lebih dari 0")

    prompt = _build_bulk_prompt(template, total_questions)

    try:
        model = _get_model("bulk_stream")
        async for chunk in model.astream(prompt):
            payload = {
                "text": getattr(chunk, "content", None),
                "reasoning_details": _extract_reasoning_details(chunk),
            }
            if payload["text"] or payload["reasoning_details"]:
                yield payload
    except Exception as e:
        logger.error(f"Error DeepSeek Service (bulk stream): {e}", exc_info=True)
        raise HTTPException(
            status_code=502,
            detail=f"Koneksi ke layanan AI gagal atau format tidak sesuai: {str(e)}",
        )
