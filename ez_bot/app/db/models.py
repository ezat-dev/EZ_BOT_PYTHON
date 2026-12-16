from sqlalchemy import Column, Integer, String, Text, Boolean, DateTime, BigInteger, DECIMAL
from sqlalchemy.sql import func
from app.db.database import Base

class ChatLog(Base):
    __tablename__ = "bot_adm_chat_log"

    id         = Column(BigInteger, primary_key=True, index=True)
    session_id = Column(String(100))
    question   = Column(Text)
    answer     = Column(Text)
    source     = Column(String(20))
    faq_score  = Column(DECIMAL(5,4), nullable=True)  # 추가
    ref_manual = Column(Text, nullable=True)   # ✅ 추가 — 참조한 매뉴얼 파일/페이지 (JSON 문자열로 저장)
    created_at = Column(DateTime, default=func.now())

class UploadedFile(Base):
    __tablename__ = "uploaded_files"

    id = Column(Integer, primary_key=True, index=True)
    filename = Column(String(255))
    file_path = Column(String(500))
    chroma_id = Column(String(100))
    status = Column(String(20), default="processing")
    created_at = Column(DateTime, default=func.now())

    # ✅ 매뉴얼 관리 화면용 메타데이터
    doc_type     = Column(String(50))               # bot_mst_comm_code_comment(DOC_TYPE)의 code_value (예: "제품매뉴얼")
    scope_type   = Column(String(10), default="COMMON")  # 'COMMON'(공통) 또는 'FACILITY'(특정 설비)
    category     = Column(String(50), nullable=True)     # 제품매뉴얼일 때만: PROD_MANUAL_CAT의 code_value (예: "차단기")
    product_name = Column(String(100), nullable=True)    # 제품명 (자유 텍스트)
    ref_id       = Column(String(50), nullable=True)   # ✅ 추가 — 연결된 대상 id (예: 보전이력.id)
    ocr_used     = Column(Boolean, default=False)         # 텍스트 추출 0글자라 OCR 폴백을 썼는지 (품질 낮을 수 있음 표시용)


class UploadedFileFacility(Base):
    """scope_type='FACILITY'일 때, 이 파일이 어느 설비(들)에 해당하는지 (다대다)"""
    __tablename__ = "bot_adm_file_facility"

    id      = Column(Integer, primary_key=True, index=True)
    file_id = Column(Integer, index=True)   # uploaded_files.id
    fac_code = Column(String(50), index=True)

# models.py 수정

class FAQ(Base):
    __tablename__ = "bot_adm_faq"

    id       = Column(BigInteger, primary_key=True, index=True)
    question = Column(Text)
    answer   = Column(Text)
    category = Column(String(100))
    fac_code = Column(BigInteger, nullable=True)
    use_yn   = Column(String(1), default='Y')

class Keyword(Base):
    __tablename__ = "bot_adm_keyword"

    id       = Column(BigInteger, primary_key=True, index=True)
    keyword  = Column(String(100))
    response = Column(Text)
    priority = Column(Integer, default=0)
    fac_code = Column(BigInteger, nullable=True)
    use_yn   = Column(String(1), default='Y')

class Feedback(Base):
    __tablename__ = "feedback"

    id = Column(Integer, primary_key=True, index=True)
    chat_log_id = Column(Integer)
    star = Column(Integer, default=3)
    is_satisfied = Column(Boolean, default=True)
    correct_answer = Column(Text, nullable=True)
    site = Column(String(100), nullable=True)
    status = Column(String(20), default="대기중")
    created_at = Column(DateTime, default=func.now())

class Facility(Base):
    __tablename__ = "bot_mst_facility"
 
    id          = Column(BigInteger, primary_key=True, autoincrement=True)
    fac_code    = Column(String(50), nullable=False)   # ✅ BigInteger → String (VARCHAR 마이그레이션 반영)
    fac_name    = Column(String(100))
    fac_type    = Column(String(50))
    fac_no      = Column(String(50))
    sort_order  = Column(Integer, default=0)           # ✅ 추가
    use_yn      = Column(String(1), default='Y')
    created_at  = Column(DateTime, server_default=func.now())
    created_by  = Column(String(20))
    updated_at  = Column(DateTime, server_default=func.now(), onupdate=func.now())
    updated_by  = Column(String(20))
 
 
class AdmSession(Base):
    __tablename__ = "bot_adm_session"
 
    id          = Column(BigInteger, primary_key=True, autoincrement=True)
    session_id  = Column(String(100), nullable=False, unique=True)
    fac_code    = Column(String(50), nullable=True)    # ✅ BigInteger → String (동일한 이유)
    remember_yn = Column(String(1), default='N')
    created_at  = Column(DateTime, server_default=func.now())
    updated_at  = Column(DateTime, onupdate=func.now())