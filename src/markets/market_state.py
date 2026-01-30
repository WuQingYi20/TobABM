"""
Market State - Simulates external market conditions.

Models:
- Price dynamics (GBM, jumps, flash crashes)
- Gas price fluctuations
- Liquidity conditions
"""

from typing import Dict, Any, List, Optional
from dataclasses import dataclass, field
import numpy as np


@dataclass
class MarketConfig:
    """Configuration for market simulation."""
    initial_price: float = 100.0
    volatility: float = 0.3          # Annual volatility
    drift: float = 0.0               # Expected return
    jump_probability: float = 0.01   # Daily probability of jump
    jump_size_mean: float = -0.2     # Average jump is -20%
    jump_size_std: float = 0.1       # Std of jump size
    base_gas_price: float = 50.0     # Gwei
    gas_volatility: float = 0.5


class MarketState:
    """
    Simulates market conditions for DeFi ABM.

    Provides:
    - Asset prices with realistic dynamics
    - Gas prices with congestion modeling
    - Liquidity conditions
    """

    def __init__(self, config: Optional[MarketConfig] = None):
        self.config = config or MarketConfig()

        # Current state
        self.current_price = self.config.initial_price
        self.current_gas_price = self.config.base_gas_price
        self.current_block = 0
        self.current_timestamp = 0

        # History for agent memory
        self.price_history: List[float] = [self.current_price]
        self.gas_history: List[float] = [self.current_gas_price]

        # Derived metrics
        self._price_24h_ago = self.current_price
        self._volatility_estimate = self.config.volatility

        # Pending transactions (for MEV simulation)
        self.mempool: List[Dict] = []
        self.total_value_locked = 1000000.0
        self.pending_withdrawals = 0.0

    @property
    def price_change_24h(self) -> float:
        """Calculate 24h price change."""
        if self._price_24h_ago <= 0:
            return 0.0
        return (self.current_price - self._price_24h_ago) / self._price_24h_ago

    @property
    def utilization_rate(self) -> float:
        """Estimate market utilization (liquidity usage)."""
        if self.total_value_locked <= 0:
            return 0.0
        return min(1.0, self.pending_withdrawals / self.total_value_locked)

    @property
    def volatility(self) -> float:
        """Current volatility estimate."""
        return self._volatility_estimate

    def get_price(self, delay: int = 0) -> float:
        """
        Get price with optional delay (information asymmetry).

        delay: number of blocks of delay
        """
        if delay <= 0 or len(self.price_history) <= delay:
            return self.current_price
        return self.price_history[-delay-1]

    def step(self, dt: float = 1/365):
        """
        Advance market by one time step.

        dt: time step as fraction of year (1/365 = 1 day)
        """
        # Update 24h reference (simplified)
        if len(self.price_history) > 24:
            self._price_24h_ago = self.price_history[-24]

        # Price evolution: Geometric Brownian Motion with jumps
        new_price = self._evolve_price(dt)
        self.current_price = new_price
        self.price_history.append(new_price)

        # Gas price evolution
        new_gas = self._evolve_gas_price()
        self.current_gas_price = new_gas
        self.gas_history.append(new_gas)

        # Update volatility estimate (EWMA)
        if len(self.price_history) > 2:
            returns = np.log(self.price_history[-1] / self.price_history[-2])
            self._volatility_estimate = 0.9 * self._volatility_estimate + 0.1 * abs(returns) * np.sqrt(365)

        self.current_block += 1
        self.current_timestamp += 12  # ~12 seconds per block

    def _evolve_price(self, dt: float) -> float:
        """
        Evolve price using GBM with Merton jumps.

        This models both normal volatility and sudden crashes
        (critical for liquidation cascade testing).
        """
        # Normal GBM component
        drift_component = (self.config.drift - 0.5 * self.config.volatility**2) * dt
        diffusion_component = self.config.volatility * np.sqrt(dt) * np.random.normal()

        # Jump component (Poisson process)
        jump_component = 0.0
        if np.random.random() < self.config.jump_probability * dt * 365:
            jump_size = np.random.normal(self.config.jump_size_mean, self.config.jump_size_std)
            jump_component = jump_size

        # Combine
        log_return = drift_component + diffusion_component + jump_component
        new_price = self.current_price * np.exp(log_return)

        return max(0.01, new_price)  # Floor at 0.01

    def _evolve_gas_price(self) -> float:
        """
        Evolve gas price with mean reversion and spikes.

        Models congestion during high-activity periods.
        """
        # Mean reversion
        mean_reversion_speed = 0.1
        reversion = mean_reversion_speed * (self.config.base_gas_price - self.current_gas_price)

        # Random noise
        noise = self.config.gas_volatility * self.config.base_gas_price * np.random.normal()

        # Activity spike (correlated with price volatility)
        spike = 0.0
        if abs(self.price_change_24h) > 0.1:  # High volatility
            spike = self.config.base_gas_price * abs(self.price_change_24h) * 2

        new_gas = self.current_gas_price + reversion + noise + spike

        return max(1.0, new_gas)  # Floor at 1 gwei

    def simulate_flash_crash(self, magnitude: float = 0.3):
        """
        Simulate a sudden price crash.

        magnitude: fraction drop (0.3 = 30% drop)
        """
        self.current_price *= (1 - magnitude)
        self.price_history.append(self.current_price)

        # Gas spikes during crashes
        self.current_gas_price *= 3
        self.gas_history.append(self.current_gas_price)

    def simulate_congestion(self, duration: int = 10):
        """
        Simulate network congestion period.

        duration: number of blocks of elevated gas
        """
        for _ in range(duration):
            self.current_gas_price = self.config.base_gas_price * np.random.uniform(2, 5)
            self.gas_history.append(self.current_gas_price)
            self.current_block += 1

    def add_to_mempool(self, transaction: Dict):
        """Add a transaction to the mempool for MEV simulation."""
        self.mempool.append(transaction)

    def clear_mempool(self):
        """Clear executed transactions from mempool."""
        self.mempool = []

    def get_market_info(self) -> Dict[str, Any]:
        """Get current market state for agents."""
        return {
            'current_price': self.current_price,
            'price_change_24h': self.price_change_24h,
            'volatility': self.volatility,
            'gas_price': self.current_gas_price,
            'total_tvl': self.total_value_locked,
            'pending_withdrawals': self.pending_withdrawals,
            'withdrawal_queue_size': self.pending_withdrawals,
            'utilization_rate': self.utilization_rate,
            'block_number': self.current_block,
        }

    def get_statistics(self) -> Dict[str, Any]:
        """Get market statistics for analysis."""
        prices = np.array(self.price_history)
        returns = np.diff(np.log(prices)) if len(prices) > 1 else np.array([0])

        return {
            'current_price': self.current_price,
            'initial_price': self.config.initial_price,
            'total_return': (self.current_price - self.config.initial_price) / self.config.initial_price,
            'max_price': np.max(prices),
            'min_price': np.min(prices),
            'realized_volatility': np.std(returns) * np.sqrt(365) if len(returns) > 1 else 0,
            'max_drawdown': self._calculate_max_drawdown(prices),
            'current_gas': self.current_gas_price,
            'avg_gas': np.mean(self.gas_history),
            'max_gas': np.max(self.gas_history),
        }

    def _calculate_max_drawdown(self, prices: np.ndarray) -> float:
        """Calculate maximum drawdown from price series."""
        if len(prices) < 2:
            return 0.0

        peak = prices[0]
        max_dd = 0.0

        for price in prices:
            if price > peak:
                peak = price
            dd = (peak - price) / peak
            if dd > max_dd:
                max_dd = dd

        return max_dd
