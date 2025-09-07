from fastapi import APIRouter
from pydantic import BaseModel

router = APIRouter()

class UsageData(BaseModel):
    usageTime: float  # usage time in seconds

# Define a rate: for example, if 30 sec = Rs.5, then rate = 5/30 rupees per second.
RATE_PER_SECOND = 5 / 5

@router.post("/usage")
def record_usage(data: UsageData):
    profit = data.usageTime * RATE_PER_SECOND
    # In a real app, you'd store this data in a database.
    return {"message": "Usage recorded.", "usageTime": data.usageTime, "profit": profit}
