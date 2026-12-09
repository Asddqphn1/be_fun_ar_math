import sys

sys.path.insert(0, r"d:\projek\projek_pak_pizai\be_fun_ar")

from fastapi import HTTPException
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine, select

import app.models as m
from app.helper.generated_helper import _select_existing_batch_questions
from app.models import (
    AnswerGenerated,
    ExamSession,
    OptionLabelEnum,
    QuestionGenerated,
    QuestionTemplate,
    SchoolToken,
    User,
)
from app.routes.soal import decideGeneratedReview, getGeneratedReviewQueue
from app.schemas.soal_generated import ReviewDecisionRequest

engine = create_engine(
    "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
)
SQLModel.metadata.create_all(engine)
session = Session(engine)

school = SchoolToken(school_name="SMA 1", token="123456")
other = SchoolToken(school_name="SMA 2", token="654321")
user = User(email="g@x.id", full_name="Guru", google_id="g1")
session.add(school)
session.add(other)
session.add(user)
session.commit()

template = QuestionTemplate(topic="Pecahan", difficulty=1, question_text="1/2 + 1/4 = ?")
session.add(template)
session.commit()
session.refresh(template)

exam = ExamSession(user_id=user.id, topic="Pecahan")
session.add(exam)
session.commit()
session.refresh(exam)


def make_q(token_row, difficulty=1, status="PENDING"):
    q = QuestionGenerated(
        question_template_id=template.id,
        topic="Pecahan",
        difficulty=difficulty,
        question_text="Soal?",
        school_token_id=token_row.id,
        review_status=status,
    )
    session.add(q)
    session.flush()
    for i, label in enumerate(["A", "B", "C", "D"]):
        session.add(
            AnswerGenerated(
                question_generated_id=q.id,
                option_label=OptionLabelEnum(label),
                option_text=f"opsi {label}",
                is_correct=(i == 1),
            )
        )
    session.commit()
    session.refresh(q)
    return q


bank_q = make_q(school, status="APPROVED")
pending = [make_q(school) for _ in range(3)]
foreign = make_q(other)
foreign_approved = make_q(other, status="APPROVED")

# 1. Draf PENDING sekolah ini tampil di antrean review, lengkap dengan pilihan jawaban
queue = getGeneratedReviewQueue("123456", session)
assert [q.id for q in queue] == [q.id for q in pending], queue
assert len(queue[0].answers) == 4

# 2. Token salah ditolak
try:
    getGeneratedReviewQueue("000000", session)
    raise AssertionError("token salah harus ditolak 400")
except HTTPException as e:
    assert e.status_code == 400, e

# 3. ACC 2 soal + tolak 1; soal sekolah lain tidak boleh ikut berubah
res = decideGeneratedReview(
    ReviewDecisionRequest(
        token="123456",
        approve_ids=[pending[0].id, pending[1].id],
        reject_ids=[pending[2].id, foreign.id],
    ),
    session,
)
assert res == {"approved": 2, "rejected": 1}, res
assert session.get(QuestionGenerated, foreign.id).review_status == "PENDING"
assert session.get(QuestionGenerated, pending[2].id).review_status == "REJECTED"
assert getGeneratedReviewQueue("123456", session) == []

# 4. Bank soal ujian hanya berisi soal APPROVED milik sekolah itu
picked = _select_existing_batch_questions(
    session, exam.id, "Pecahan", 1, amount=10, batch_num=1, school_token_id=school.id
)
assert picked and all(len(item["options"]) == 4 for item in picked)
allowed = {bank_q.id, pending[0].id, pending[1].id}
used = {eq.generated_question_id for eq in session.exec(select(m.ExamQuestion)).all()}
assert used <= allowed, used
assert pending[2].id not in used
assert foreign_approved.id not in used

print("review gate self-check OK")
