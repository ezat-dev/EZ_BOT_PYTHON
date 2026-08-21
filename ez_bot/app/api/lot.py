from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from sqlalchemy import text
from app.db.database import get_db, engine

router = APIRouter()

@router.get("/lot/{lot_no}/temperature")
def get_temperature(lot_no: str):
    try:
        with engine.connect() as conn:
            result = conn.execute(text(f"""
                SELECT 
                    DATE_FORMAT(measured_dt, '%H:%i') as time,
                    temp_val,
                    sensor_nm
                FROM lot_temperature
                WHERE lot_no = :lot_no
                ORDER BY measured_dt
            """), {"lot_no": lot_no})
            rows = result.fetchall()
            return [{"time": row[0], "temp": float(row[1]), "sensor": row[2]} for row in rows]
    except Exception as e:
        return []

@router.get("/lot/{lot_no}/info")
def get_lot_info(lot_no: str):
    try:
        with engine.connect() as conn:
            result = conn.execute(text("""
                SELECT lot_no, product_no, product_nm, 
                       start_dt, end_dt, status
                FROM lot_master
                WHERE lot_no = :lot_no
            """), {"lot_no": lot_no})
            row = result.fetchone()
            if row:
                return {
                    "lot_no": row[0],
                    "product_no": row[1],
                    "product_nm": row[2],
                    "start_dt": str(row[3]),
                    "end_dt": str(row[4]),
                    "status": row[5]
                }
            return {}
    except Exception as e:
        return {}
    
@router.get("/lot/{lot_no}/alarm")
def get_alarm(lot_no: str):
    try:
        with engine.connect() as conn:
            result = conn.execute(text("""
                SELECT 
                    alarm_cd,
                    alarm_nm,
                    DATE_FORMAT(alarm_dt, '%Y-%m-%d %H:%i') as alarm_dt,
                    status
                FROM lot_alarm
                WHERE lot_no = :lot_no
                ORDER BY alarm_dt
            """), {"lot_no": lot_no})
            rows = result.fetchall()
            return [{"alarm_cd": row[0], "alarm_nm": row[1], "alarm_dt": row[2], "status": row[3]} for row in rows]
    except Exception as e:
        return []