import os
import tempfile
from datetime import datetime

from fastapi import APIRouter, UploadFile, Form, Depends, HTTPException
from sqlalchemy.orm import Session as DBSession

from database import get_db
from auth.service import get_current_user, require_admin
import models as shared_models
from apps.feedback.backend import models, schemas
try:
    from apps.feedback.backend import fer_model
except Exception:
    fer_model = None  # type: ignore

router = APIRouter(tags=["feedback"])

_EB_KEYS = {"happy", "neutral", "angry", "sad", "surprise", "fear", "disgust"}


def _emotion_to_rating(dominant: str, scores: dict | None = None) -> str:
    if dominant in ("happy", "surprise", "neutral"):
        return "POSITIVE"
    if dominant in ("fear", "disgust"):
        return "AVERAGE"
    if scores and dominant in ("sad", "angry"):
        if (scores.get("sad", 0) + scores.get("angry", 0) + scores.get("disgust", 0)) >= 85:
            return "NEGATIVE"
    return "AVERAGE"


def _count_buckets(captures):
    pos = avg = neg = 0
    for c in [x for x in captures if x.rating_bucket]:
        if c.rating_bucket == "POSITIVE":  pos += 1
        elif c.rating_bucket == "AVERAGE": avg += 1
        else:                              neg += 1
    return pos, avg, neg


def _emotion_avg(captures) -> schemas.EmotionBreakdown:
    completed = [c for c in captures if c.dominant_emotion]
    n = len(completed) or 1
    keys = ("happy", "neutral", "angry", "sad", "surprise", "fear", "disgust")
    totals = {k: sum(getattr(c, f"{k}_score") or 0.0 for c in completed) for k in keys}
    return schemas.EmotionBreakdown(**{k: round(totals[k] / n, 2) for k in keys})


def _build_feed(captures, db) -> list[schemas.FeedEntry]:
    entries = []
    for c in captures:
        session  = db.query(models.Session).filter(models.Session.id == c.session_id).first()
        workshop = db.query(models.Workshop).filter(models.Workshop.id == c.workshop_id).first()
        duration = None
        if c.captured_at and c.started_at:
            duration = round((c.captured_at - c.started_at).total_seconds(), 1)
        entries.append(schemas.FeedEntry(
            capture_id=c.id,
            session_id=c.session_id,
            batch_name=session.batch_name  if session  else "—",
            workshop_title=workshop.title  if workshop else "—",
            started_at=c.started_at,
            captured_at=c.captured_at,
            dominant_emotion=c.dominant_emotion,
            rating_bucket=c.rating_bucket,
            duration_seconds=duration,
            face_count=c.face_count or 1,
            star_rating=c.star_rating,
            status="COMPLETE" if c.dominant_emotion else "IN_PROGRESS",
        ))
    return entries


# ── Workshops ──────────────────────────────────────────────────────────────────

@router.post("/workshops", response_model=schemas.WorkshopOut)
def create_workshop(body: schemas.WorkshopCreate, user: shared_models.User = Depends(get_current_user), db: DBSession = Depends(get_db)):
    if user.role not in ("trainer", "admin"):
        raise HTTPException(403, "Only trainers can create workshops")
    w = models.Workshop(**body.model_dump(), created_by=user.id)
    db.add(w); db.commit(); db.refresh(w)
    return w


@router.get("/workshops", response_model=list[schemas.WorkshopOut])
def list_workshops(user: shared_models.User = Depends(get_current_user), db: DBSession = Depends(get_db)):
    q = db.query(models.Workshop).order_by(models.Workshop.created_at.desc())
    if user.role == "trainer":
        q = q.filter(models.Workshop.created_by == user.id)
    return q.all()


@router.get("/workshops/{workshop_id}", response_model=schemas.WorkshopOut)
def get_workshop(workshop_id: str, _: shared_models.User = Depends(get_current_user), db: DBSession = Depends(get_db)):
    w = db.query(models.Workshop).filter(models.Workshop.id == workshop_id).first()
    if not w:
        raise HTTPException(404, "Workshop not found")
    return w


@router.delete("/workshops/{workshop_id}", status_code=204)
def delete_workshop(workshop_id: str, _: shared_models.User = Depends(require_admin), db: DBSession = Depends(get_db)):
    w = db.query(models.Workshop).filter(models.Workshop.id == workshop_id).first()
    if not w:
        raise HTTPException(404, "Workshop not found")
    db.delete(w); db.commit()


# ── Sessions ───────────────────────────────────────────────────────────────────

@router.post("/sessions", response_model=schemas.SessionOut)
def create_session(body: schemas.SessionCreate, _: shared_models.User = Depends(get_current_user), db: DBSession = Depends(get_db)):
    if not db.query(models.Workshop).filter(models.Workshop.id == body.workshop_id).first():
        raise HTTPException(404, "Workshop not found")
    s = models.Session(**body.model_dump())
    db.add(s); db.commit(); db.refresh(s)
    return s


@router.get("/workshops/{workshop_id}/sessions", response_model=list[schemas.SessionOut])
def list_sessions(workshop_id: str, _: shared_models.User = Depends(get_current_user), db: DBSession = Depends(get_db)):
    return db.query(models.Session).filter(models.Session.workshop_id == workshop_id).order_by(models.Session.started_at.desc()).all()


@router.get("/sessions/{session_id}", response_model=schemas.SessionOut)
def get_session(session_id: str, _: shared_models.User = Depends(get_current_user), db: DBSession = Depends(get_db)):
    s = db.query(models.Session).filter(models.Session.id == session_id).first()
    if not s:
        raise HTTPException(404, "Session not found")
    return s


@router.delete("/sessions/{session_id}", status_code=204)
def delete_session(session_id: str, _: shared_models.User = Depends(require_admin), db: DBSession = Depends(get_db)):
    s = db.query(models.Session).filter(models.Session.id == session_id).first()
    if not s:
        raise HTTPException(404, "Session not found")
    db.delete(s); db.commit()


@router.patch("/sessions/{session_id}/end", response_model=schemas.SessionOut)
def end_session(session_id: str, db: DBSession = Depends(get_db)):
    s = db.query(models.Session).filter(models.Session.id == session_id).first()
    if not s:
        raise HTTPException(404, "Session not found")
    s.ended_at = datetime.utcnow()
    db.commit(); db.refresh(s)
    return s


# ── Kiosk capture flow ─────────────────────────────────────────────────────────

@router.post("/api/start", response_model=schemas.StartOut)
def start_capture(session_id: str = Form(...), db: DBSession = Depends(get_db)):
    session = db.query(models.Session).filter(models.Session.id == session_id).first()
    if not session:
        raise HTTPException(404, "Session not found")
    capture = models.Capture(workshop_id=session.workshop_id, session_id=session_id, started_at=datetime.utcnow())
    db.add(capture); db.commit(); db.refresh(capture)
    return schemas.StartOut(capture_id=capture.id)


@router.post("/api/gesture_rate", response_model=schemas.CaptureResult)
def gesture_rate(capture_id: str = Form(...), star_count: int = Form(...), db: DBSession = Depends(get_db)):
    row = db.query(models.Capture).filter(models.Capture.id == capture_id).first()
    if not row:
        raise HTTPException(404, "Capture record not found")
    stars  = max(1, min(5, star_count))
    bucket = "POSITIVE" if stars >= 4 else ("AVERAGE" if stars == 3 else "NEGATIVE")
    row.star_rating = stars; row.rating_bucket = bucket
    row.dominant_emotion = "gesture_rating"; row.captured_at = datetime.utcnow()
    db.commit()
    return schemas.CaptureResult(capture_id=capture_id, dominant_emotion="gesture_rating",
                                  rating_bucket=bucket, emotions=schemas.EmotionBreakdown(),
                                  face_count=0, star_rating=stars)


@router.post("/api/demo", response_model=schemas.CaptureResult)
async def demo_emotion(image: UploadFile):
    if fer_model is None:
        raise HTTPException(503, "FER model not available on this server")
    suffix = os.path.splitext(image.filename or ".jpg")[1] or ".jpg"
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        tmp.write(await image.read()); tmp_path = tmp.name
    try:
        result = fer_model.predict_emotion(tmp_path)
    except Exception as exc:
        raise HTTPException(422, f"Emotion analysis failed: {exc}")
    finally:
        os.remove(tmp_path)
    dominant = result["dominant_emotion"]
    if dominant is None:
        return schemas.CaptureResult(capture_id="demo", dominant_emotion="face_not_detected",
                                      rating_bucket=None, emotions=schemas.EmotionBreakdown())
    emotions_f = result["emotions"]
    return schemas.CaptureResult(capture_id="demo", dominant_emotion=dominant,
                                  rating_bucket=_emotion_to_rating(dominant, emotions_f),
                                  emotions=schemas.EmotionBreakdown(**{k: emotions_f.get(k, 0.0) for k in _EB_KEYS}))


@router.post("/api/capture", response_model=schemas.CaptureResult)
async def capture(image: UploadFile, capture_id: str = Form(...), db: DBSession = Depends(get_db)):
    if fer_model is None:
        raise HTTPException(503, "FER model not available on this server")
    row = db.query(models.Capture).filter(models.Capture.id == capture_id).first()
    if not row:
        raise HTTPException(404, "Capture record not found")
    suffix = os.path.splitext(image.filename or ".jpg")[1] or ".jpg"
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        tmp.write(await image.read()); tmp_path = tmp.name
    try:
        result = fer_model.predict_emotion(tmp_path)
    except Exception as exc:
        raise HTTPException(422, f"Emotion analysis failed: {exc}")
    finally:
        os.remove(tmp_path)
    dominant   = result["dominant_emotion"]
    emotions_f = result["emotions"]
    face_count = result.get("face_count", 1)
    if dominant is None:
        row.dominant_emotion = "face_not_detected"; row.rating_bucket = None
        row.face_confidence  = 0.0; row.face_count = 0; row.captured_at = datetime.utcnow()
        db.commit()
        return schemas.CaptureResult(capture_id=capture_id, dominant_emotion="face_not_detected",
                                      rating_bucket=None, emotions=schemas.EmotionBreakdown(), face_count=0)
    rating = _emotion_to_rating(dominant, emotions_f)
    row.dominant_emotion = dominant; row.rating_bucket = rating
    row.face_confidence  = result["face_confidence"]; row.face_count = face_count
    row.captured_at      = datetime.utcnow()
    for k in _EB_KEYS:
        setattr(row, f"{k}_score", emotions_f.get(k, 0.0))
    db.commit()
    return schemas.CaptureResult(capture_id=capture_id, dominant_emotion=dominant, rating_bucket=rating,
                                  emotions=schemas.EmotionBreakdown(**{k: emotions_f.get(k, 0.0) for k in _EB_KEYS}),
                                  face_count=face_count)


# ── Feed ───────────────────────────────────────────────────────────────────────

@router.get("/sessions/{session_id}/feed", response_model=list[schemas.FeedEntry])
def session_feed(session_id: str, limit: int = 200, db: DBSession = Depends(get_db)):
    captures = db.query(models.Capture).filter(models.Capture.session_id == session_id).order_by(models.Capture.started_at.desc()).limit(limit).all()
    return _build_feed(captures, db)


@router.get("/workshops/{workshop_id}/feed", response_model=list[schemas.FeedEntry])
def workshop_feed(workshop_id: str, limit: int = 50, db: DBSession = Depends(get_db)):
    captures = db.query(models.Capture).filter(models.Capture.workshop_id == workshop_id).order_by(models.Capture.started_at.desc()).limit(limit).all()
    return _build_feed(captures, db)


@router.get("/feed/recent", response_model=list[schemas.FeedEntry])
def global_feed(limit: int = 100, db: DBSession = Depends(get_db)):
    captures = db.query(models.Capture).order_by(models.Capture.started_at.desc()).limit(limit).all()
    return _build_feed(captures, db)


# ── Analytics ──────────────────────────────────────────────────────────────────

@router.get("/workshops/{workshop_id}/analytics", response_model=schemas.WorkshopAnalytics)
def workshop_analytics(workshop_id: str, db: DBSession = Depends(get_db)):
    w = db.query(models.Workshop).filter(models.Workshop.id == workshop_id).first()
    if not w:
        raise HTTPException(404, "Workshop not found")
    all_captures = db.query(models.Capture).filter(models.Capture.workshop_id == workshop_id).all()
    completed    = [c for c in all_captures if c.rating_bucket]
    pos, avg, neg = _count_buckets(completed)
    sessions = db.query(models.Session).filter(models.Session.workshop_id == workshop_id).all()
    session_stats = []
    for s in sessions:
        sc = [c for c in completed if c.session_id == s.id]
        sp, sa, sn = _count_buckets(sc)
        session_stats.append(schemas.SessionAnalytics(
            session_id=s.id, batch_name=s.batch_name, total=len(sc),
            positive=sp, average=sa, negative=sn, emotions=_emotion_avg(sc),
        ))
    return schemas.WorkshopAnalytics(
        workshop_id=workshop_id, title=w.title, total_captures=len(completed),
        positive=pos, average=avg, negative=neg,
        emotions=_emotion_avg(completed), sessions=session_stats,
    )
