from fastapi import APIRouter, Depends
from backend.app.api.v1.endpoints import stocks, compare, backtest, watchlist, phase2, screener, alerts, portfolio, advanced, ai_layer, exports
from backend.app.core.security import require_access_key

api_router = APIRouter()
api_router.include_router(stocks.router, prefix="/stocks", tags=["Stocks & Technical Indicators"])
api_router.include_router(compare.router, prefix="/compare", tags=["Compare & Risk Analytics"])
api_router.include_router(backtest.router, prefix="/backtest", tags=["Strategy Backtester"])
api_router.include_router(watchlist.router, prefix="/watchlist", tags=["Portfolio Watchlist"])
api_router.include_router(phase2.router, prefix="", tags=["Phase 2"])
api_router.include_router(screener.router, prefix="/screener", tags=["Phase 3 — Screener"])
api_router.include_router(
    alerts.router,
    prefix="/alerts",
    tags=["Phase 4 — Alerts"],
    dependencies=[Depends(require_access_key)],
)
api_router.include_router(
    portfolio.router,
    prefix="/portfolio",
    tags=["Phase 5 — Portfolio Tracker"],
    dependencies=[Depends(require_access_key)],
)
api_router.include_router(
    advanced.router,
    prefix="",
    tags=["Phase 6 — Advanced Analysis"],
)
api_router.include_router(
    ai_layer.router,
    prefix="",
    tags=["Phase 8 — AI Layer & Glossary"],
)
api_router.include_router(
    exports.router,
    prefix="/exports",
    tags=["Phase 9 — CSV & Excel Exports"],
)
