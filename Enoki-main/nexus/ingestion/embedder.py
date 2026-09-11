"""Embedding generation: compute and store vector embeddings for papers and researchers."""

from __future__ import annotations

import logging

from openai import OpenAI
from tenacity import retry, stop_after_attempt, wait_exponential
from sqlalchemy.orm import Session
from tqdm import tqdm

from nexus.config import OPENAI_API_KEY, EMBEDDING_MODEL
from nexus.db.models import Paper, Researcher

logger = logging.getLogger(__name__)

client = OpenAI(api_key=OPENAI_API_KEY)


@retry(stop=stop_after_attempt(3), wait=wait_exponential(min=2, max=30))
def _get_embeddings(texts: list[str]) -> list[list[float]]:
    """Call the OpenAI embeddings API for a batch of texts."""
    resp = client.embeddings.create(model=EMBEDDING_MODEL, input=texts)
    return [item.embedding for item in resp.data]


def embed_papers(session: Session, batch_size: int = 100):
    """Compute embeddings for papers that have text but no embedding yet."""
    papers = (
        session.query(Paper)
        .filter(Paper.embedding.is_(None))
        .filter((Paper.abstract.isnot(None)) | (Paper.llm_summary.isnot(None)))
        .all()
    )
    if not papers:
        logger.info("No papers need embedding.")
        return

    logger.info("Embedding %d papers...", len(papers))

    for i in tqdm(range(0, len(papers), batch_size), desc="Paper embeddings"):
        batch = papers[i : i + batch_size]
        texts = [
            (p.abstract or p.llm_summary or p.title)[:8000] for p in batch
        ]
        try:
            embeddings = _get_embeddings(texts)
            for paper, emb in zip(batch, embeddings):
                paper.embedding = emb
            session.commit()
        except Exception as e:
            logger.error("Embedding batch failed at offset %d: %s", i, e)
            session.rollback()

    logger.info("Paper embedding complete.")


def embed_researchers(session: Session, batch_size: int = 50):
    """Compute embeddings for researcher summaries."""
    researchers = (
        session.query(Researcher)
        .filter(
            Researcher.summary_embedding.is_(None),
            Researcher.research_summary.isnot(None),
        )
        .all()
    )
    if not researchers:
        logger.info("No researchers need embedding.")
        return

    logger.info("Embedding %d researcher summaries...", len(researchers))

    for i in tqdm(range(0, len(researchers), batch_size), desc="Researcher embeddings"):
        batch = researchers[i : i + batch_size]
        texts = []
        for r in batch:
            kw = ", ".join(r.research_keywords or [])
            text = f"{r.research_summary}\n\nKeywords: {kw}"
            texts.append(text[:8000])
        try:
            embeddings = _get_embeddings(texts)
            for researcher, emb in zip(batch, embeddings):
                researcher.summary_embedding = emb
            session.commit()
        except Exception as e:
            logger.error("Embedding batch failed at offset %d: %s", i, e)
            session.rollback()

    logger.info("Researcher embedding complete.")
