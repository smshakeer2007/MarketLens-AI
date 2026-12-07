"""
Phase 8 AI Layer Pydantic Schemas:
  - Facts Bundle (GET /stocks/{ticker}/facts)
  - Grounded Stock Chat (POST /stocks/{ticker}/chat)
  - Deterministic Bull vs Bear Panel (GET /stocks/{ticker}/bull-bear)
  - News Sentiment Trend Over Time (GET /stocks/{ticker}/sentiment-trend)
  - Central Indicator & Ratio Glossary (GET /glossary)

Exact 1:1 canonical field names shared with frontend/src/types/aiLayer.ts.
"""
from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field


# ── 1. Facts Bundle ───────────────────────────────────────────────────────────

class FactItem(BaseModel):
    key: str
    value: Any = None
    unit: str = ""
    as_of: str = ""
    reason: Optional[str] = None  # Explicit reason whenever value is None


class NewsHeadlineItem(BaseModel):
    title: str
    publisher: str = ""
    date: str = ""
    score: float = 0.0
    sentiment: str = "Neutral"
    scope: Literal["company", "market"] = "market"


class FactsBundleResponse(BaseModel):
    ticker: str
    as_of: str
    is_provisional: bool = False
    facts: Dict[str, FactItem] = Field(default_factory=dict)
    news_headlines: List[NewsHeadlineItem] = Field(default_factory=list)
    missing_keys: List[str] = Field(default_factory=list)
    disclaimer: str


# ── 2. Ask About This Stock (Chat) ────────────────────────────────────────────

class ChatTurn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(..., max_length=2000)


class ChatRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=500, description="User question (max 500 characters)")
    history: List[ChatTurn] = Field(
        default_factory=list,
        max_length=12,
        description="Up to last 6 turns (12 messages); not stored on server",
    )


class ChatResponse(BaseModel):
    ticker: str
    answer: str
    mode: Literal["gemini", "fallback"]
    cited_fact_keys: List[str] = Field(default_factory=list)
    unverified_numbers: List[str] = Field(default_factory=list)
    verification_warning: str = ""
    recommendation_filtered: bool = False
    fallback_reason: str = ""
    as_of: str
    disclaimer: str


# ── 3. Deterministic Bull vs Bear Panel ───────────────────────────────────────

class BullBearBullet(BaseModel):
    id: str
    side: Literal["bullish", "bearish", "neutral"]
    category: str
    metric: str
    value_display: str
    rule: str
    fact_keys: List[str] = Field(default_factory=list)
    text: str


class BullBearResponse(BaseModel):
    ticker: str
    as_of: str
    is_provisional: bool = False
    bullish: List[BullBearBullet] = Field(default_factory=list)
    bearish: List[BullBearBullet] = Field(default_factory=list)
    neutral_or_unavailable: List[BullBearBullet] = Field(default_factory=list)
    paraphrased: bool = False
    paraphrase_mode: Optional[Literal["gemini", "deterministic"]] = "deterministic"
    unverified_numbers: List[str] = Field(default_factory=list)
    verification_warning: str = ""
    disclaimer: str


# ── 4. News Sentiment Trend Over Time ─────────────────────────────────────────

class NewsSentimentPoint(BaseModel):
    date: str
    headline_count: int
    positive_count: int
    neutral_count: int
    negative_count: int
    avg_compound: float
    company_specific_count: int
    market_wide_count: int
    company_avg_compound: Optional[float] = None
    market_avg_compound: Optional[float] = None


class NewsSentimentTrendResponse(BaseModel):
    ticker: str
    days_collected: int
    history: List[NewsSentimentPoint] = Field(default_factory=list)
    classification_heuristic_note: str
    empty_state_note: str
    disclaimer: str


# ── 5. Central Glossary ───────────────────────────────────────────────────────

class GlossaryEntry(BaseModel):
    key: str
    short_name: str
    category: Literal["core_indicator", "advanced_indicator", "signal_score", "fundamental_ratio", "fundamental_score"]
    explanation: str
    how_to_read: str
    caveat: str
