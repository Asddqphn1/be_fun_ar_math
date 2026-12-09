"""Router tipis generate soal: teruskan panggilan ke provider aktif.

Provider dipilih lewat env AI_SOAL_PROVIDER (lihat app/services/ai_provider.py).
Konsumen cukup import dari sini, jadi pindah provider = ubah .env saja.
"""

import logging
from typing import Any, AsyncIterator, Dict, List

from app.models import QuestionTemplate
from app.schemas.soal_generated import BatchQuestionsGenerated
from app.services import ai_provider, ai_service, deepseek_service

# Parser & helper ini tidak bergantung provider, cukup satu implementasi.
ThinkTagStreamParser = ai_service.ThinkTagStreamParser
parse_bulk_questions = ai_service.parse_bulk_questions

logger = logging.getLogger(__name__)

_IMPLEMENTASI = {
    ai_provider.NINE_ROUTER: ai_service,
    ai_provider.DEEPSEEK: deepseek_service,
}


def _impl():
    provider = ai_provider.get_active_provider()
    logger.debug("Generate soal memakai provider: %s", provider)
    return _IMPLEMENTASI[provider]


def generate_soal_with_ai(template: QuestionTemplate) -> BatchQuestionsGenerated:
    return _impl().generate_soal_with_ai(template)


def generate_bulk_soal_with_ai(
    template: QuestionTemplate,
    total_questions: int = 100,
) -> List[Dict[str, Any]]:
    return _impl().generate_bulk_soal_with_ai(template, total_questions=total_questions)


async def stream_bulk_soal_with_ai(
    template: QuestionTemplate,
    total_questions: int = 100,
) -> AsyncIterator[Dict[str, Any]]:
    impl = _impl()
    async for payload in impl.stream_bulk_soal_with_ai(
        template, total_questions=total_questions
    ):
        yield payload
