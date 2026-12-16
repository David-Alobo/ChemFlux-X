from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.routers import questions

app = FastAPI(
    title="ChemFlux-X API",
    version="0.1.0",
    description="Question bank, spectra and RDKit grading for structure-elucidation exercises.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(questions.router)


@app.get("/api/health")
def health():
    return {"status": "ok"}
