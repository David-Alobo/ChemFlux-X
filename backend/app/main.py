from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse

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


@app.get("/", include_in_schema=False)
def root():
    """The API has no page of its own; send browsers to the interactive docs."""
    return RedirectResponse("/docs")


@app.get("/api/health")
def health():
    return {"status": "ok"}
