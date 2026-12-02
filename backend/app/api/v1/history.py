"""Public observed job history, also retained after a listing expires."""
from fastapi import APIRouter, HTTPException
from app.db.database import get_job_by_id
from app.services.job_history import get_job_history

router = APIRouter(prefix='/api/v1', tags=['Listing history'])


@router.get('/jobs/{job_id}/history')
async def history(job_id: str):
    result = get_job_history(job_id)
    if result['firstSeen'] is None and get_job_by_id(job_id) is None:
        raise HTTPException(status_code=404, detail='Job not found.')
    return result
