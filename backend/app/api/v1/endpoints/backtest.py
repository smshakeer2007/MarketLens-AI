from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
import logging

from backend.app.db.database import get_db
from backend.app.schemas.portfolio import BacktestRequest, BacktestResponse
from backend.app.schemas.backtest_v2 import (
    BasketBacktestRequest,
    BasketBacktestResponse,
    MonteCarloRequest,
    MonteCarloResponse,
    SweepRequest,
    SweepResponse,
    WalkForwardRequest,
    WalkForwardResponse,
)
from backend.app.services.backtester_service import backtester_service

router = APIRouter()
logger = logging.getLogger(__name__)


@router.post("", response_model=BacktestResponse)
async def run_backtest(req: BacktestRequest):
    """
    Runs historical backtesting of the transparent Signal Score or SMA Cross strategy
    with configurable fill rules (default next_open), optional stop-loss / take-profit /
    trailing stop exits, position sizing, cost models, underwater drawdown, monthly table,
    and full trade statistics.
    """
    try:
        return await backtester_service.run_backtest(
            ticker=req.ticker,
            strategy=req.strategy,
            range_val=req.range,
            initial_capital=req.initial_capital,
            buy_threshold=req.buy_threshold,
            sell_threshold=req.sell_threshold,
            commission_pct=req.commission_pct,
            cost_model=req.cost_model,
            fill_rule=req.fill_rule,
            stop_loss_type=req.stop_loss_type,
            stop_loss_value=req.stop_loss_value,
            take_profit_type=req.take_profit_type,
            take_profit_value=req.take_profit_value,
            trailing_stop_type=req.trailing_stop_type,
            trailing_stop_value=req.trailing_stop_value,
            sizing_mode=req.sizing_mode,
            fixed_fraction_pct=req.fixed_fraction_pct,
            risk_per_trade_pct=req.risk_per_trade_pct,
            atr_risk_multiple=req.atr_risk_multiple,
            whole_shares=req.whole_shares,
        )
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except Exception as e:
        logger.error(f"Error executing backtest: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Backtest execution failed: {str(e)}")


@router.post("/walk-forward", response_model=WalkForwardResponse)
async def run_walk_forward(req: WalkForwardRequest):
    """Chronological in-sample / out-of-sample split or rolling walk-forward validation."""
    try:
        return await backtester_service.run_walk_forward(req)
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except Exception as e:
        logger.error(f"Error executing walk-forward: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Walk-forward execution failed: {str(e)}")


@router.post("/sweep", response_model=SweepResponse)
async def run_parameter_sweep(req: SweepRequest):
    """Bounded parameter sweep heatmap (hard cap: 150 combinations) with caching & overfitting diagnostics."""
    try:
        return await backtester_service.run_sweep(req)
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except Exception as e:
        logger.error(f"Error executing sweep: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Parameter sweep failed: {str(e)}")


@router.post("/monte-carlo", response_model=MonteCarloResponse)
async def run_monte_carlo(req: MonteCarloRequest):
    """Trade-return bootstrap Monte Carlo simulation (default 1000 runs, min-trades guard)."""
    try:
        return await backtester_service.run_monte_carlo(req)
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except Exception as e:
        logger.error(f"Error executing Monte Carlo: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Monte Carlo simulation failed: {str(e)}")


@router.post("/basket", response_model=BasketBacktestResponse)
async def run_basket_backtest(
    req: BasketBacktestRequest,
    db: AsyncSession = Depends(get_db),
):
    """Equal-weight multi-ticker basket backtest (hard cap: 50 tickers, batched download, failure isolation)."""
    from backend.app.core.config import settings
    if req.tickers and len(req.tickers) > settings.MAX_BASKET_TICKERS:
        raise HTTPException(
            status_code=400,
            detail=f"Custom basket exceeds maximum of {settings.MAX_BASKET_TICKERS} tickers.",
        )
    # Prevent duplicate concurrent basket jobs
    active_jobs = [
        j for j in getattr(backtester_service, "_basket_jobs", {}).values()
        if getattr(j, "status", None) == "running"
    ]
    if active_jobs:
        raise HTTPException(
            status_code=409,
            detail="A basket backtest job is already running. Wait for it to finish before starting another.",
        )
    try:
        return await backtester_service.run_basket_backtest(req, db=db)
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except Exception as e:
        logger.error(f"Error executing basket backtest: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Basket backtest failed: {str(e)}")


@router.get("/basket/status/{job_id}", response_model=BasketBacktestResponse)
async def get_basket_status(job_id: str):
    """Poll progress or final result of an asynchronous basket backtest job."""
    job = backtester_service.get_basket_job_status(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail=f"Basket job '{job_id}' not found.")
    return job
