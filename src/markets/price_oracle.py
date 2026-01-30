"""
Price Oracle - Simulates oracle price feeds.

Models:
- Oracle update delays (crucial for liquidation timing)
- Oracle manipulation attacks
- Multi-oracle aggregation
"""

from typing import Dict, Any, List, Optional
import numpy as np


class PriceOracle:
    """
    Simulates blockchain price oracles (Chainlink, Uniswap TWAP, etc.).

    Critical for modeling:
    - Oracle manipulation attacks (Mango Markets)
    - Stale price exploits
    - Flash loan oracle attacks
    """

    def __init__(
        self,
        initial_price: float = 100.0,
        update_frequency: int = 10,      # Blocks between updates
        max_deviation: float = 0.05,     # Max single update change
        heartbeat: int = 3600,           # Max seconds before stale
        min_oracles: int = 3,            # Minimum oracle responses
    ):
        self.reported_price = initial_price
        self.true_price = initial_price
        self.update_frequency = update_frequency
        self.max_deviation = max_deviation
        self.heartbeat = heartbeat
        self.min_oracles = min_oracles

        # State
        self.last_update_block = 0
        self.last_update_time = 0
        self.current_block = 0
        self.current_time = 0

        # Oracle sources (for aggregation)
        self.oracle_sources: Dict[str, Dict] = {
            'chainlink': {'price': initial_price, 'weight': 0.5},
            'uniswap_twap': {'price': initial_price, 'weight': 0.3},
            'band': {'price': initial_price, 'weight': 0.2},
        }

        # History for TWAP calculation
        self.price_history: List[Dict] = []

    @property
    def is_stale(self) -> bool:
        """Check if oracle price is stale."""
        time_since_update = self.current_time - self.last_update_time
        return time_since_update > self.heartbeat

    @property
    def blocks_since_update(self) -> int:
        """Blocks since last price update."""
        return self.current_block - self.last_update_block

    def get_price(self) -> float:
        """
        Get current oracle price.

        Note: Returns reported price, which may lag true price.
        This lag is critical for liquidation timing.
        """
        if self.is_stale:
            # In real systems, stale oracles might return last known price
            # or revert entirely
            return self.reported_price

        return self.reported_price

    def set_true_price(self, price: float):
        """
        Set the true market price.

        Oracle will eventually converge to this, with constraints.
        """
        self.true_price = price

    def update(self, block: int, timestamp: int):
        """
        Update oracle (called each block).

        Models the delay between true price and oracle price.
        """
        self.current_block = block
        self.current_time = timestamp

        # Only update at specified frequency
        if self.blocks_since_update < self.update_frequency:
            return

        # Calculate new price with max deviation constraint
        price_change = self.true_price - self.reported_price
        max_change = self.reported_price * self.max_deviation

        if abs(price_change) > max_change:
            # Constrained update
            price_change = max_change if price_change > 0 else -max_change

        self.reported_price += price_change
        self.last_update_block = block
        self.last_update_time = timestamp

        # Update history for TWAP
        self.price_history.append({
            'block': block,
            'time': timestamp,
            'price': self.reported_price,
        })

        # Keep bounded history
        if len(self.price_history) > 1000:
            self.price_history = self.price_history[-1000:]

    def get_twap(self, window_seconds: int = 3600) -> float:
        """
        Calculate Time-Weighted Average Price.

        TWAP is harder to manipulate than spot prices.
        """
        if not self.price_history:
            return self.reported_price

        cutoff_time = self.current_time - window_seconds
        relevant_prices = [p for p in self.price_history if p['time'] >= cutoff_time]

        if not relevant_prices:
            return self.reported_price

        # Simple average (proper TWAP would weight by time intervals)
        return np.mean([p['price'] for p in relevant_prices])

    def simulate_manipulation(
        self,
        manipulation_price: float,
        duration_blocks: int = 1
    ) -> Dict[str, Any]:
        """
        Simulate oracle manipulation attack.

        Models attacks like:
        - Mango Markets (manipulated perp price)
        - Flash loan spot price manipulation

        Returns analysis of attack viability.
        """
        original_price = self.reported_price
        price_deviation = abs(manipulation_price - original_price) / original_price

        results = {
            'original_price': original_price,
            'manipulation_price': manipulation_price,
            'price_deviation': price_deviation,
            'attack_blocked': False,
            'reason': '',
        }

        # Check if manipulation exceeds max deviation
        if price_deviation > self.max_deviation:
            results['attack_blocked'] = True
            results['reason'] = f'Price deviation {price_deviation:.2%} exceeds max {self.max_deviation:.2%}'
            # Partial manipulation may still occur
            results['actual_manipulation'] = original_price * (1 + np.sign(manipulation_price - original_price) * self.max_deviation)
        else:
            results['actual_manipulation'] = manipulation_price

        # Check TWAP resistance
        twap = self.get_twap()
        twap_deviation = abs(manipulation_price - twap) / twap
        results['twap_deviation'] = twap_deviation

        if twap_deviation > 0.1:  # 10% deviation from TWAP
            results['twap_protection_triggered'] = True

        return results

    def get_aggregated_price(self) -> float:
        """
        Get price aggregated from multiple sources.

        Multi-oracle setups are more resistant to manipulation.
        """
        total_weight = 0
        weighted_price = 0

        for source_name, source_data in self.oracle_sources.items():
            weighted_price += source_data['price'] * source_data['weight']
            total_weight += source_data['weight']

        if total_weight <= 0:
            return self.reported_price

        return weighted_price / total_weight

    def update_oracle_source(self, source: str, price: float):
        """Update a specific oracle source."""
        if source in self.oracle_sources:
            self.oracle_sources[source]['price'] = price

    def get_statistics(self) -> Dict[str, Any]:
        """Get oracle statistics."""
        return {
            'reported_price': self.reported_price,
            'true_price': self.true_price,
            'price_lag': abs(self.true_price - self.reported_price),
            'is_stale': self.is_stale,
            'blocks_since_update': self.blocks_since_update,
            'twap_1h': self.get_twap(3600),
            'twap_24h': self.get_twap(86400),
            'aggregated_price': self.get_aggregated_price(),
        }
