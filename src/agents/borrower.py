"""
Borrower Agent - Models leveraged users in lending protocols.

Key behaviors modeled:
- Leverage appetite based on market conditions
- Collateral management and top-up decisions
- Liquidation avoidance strategies
"""

from typing import Dict, Any
import numpy as np
from .base_agent import BaseEconomicAgent, RiskProfile


class BorrowerAgent(BaseEconomicAgent):
    """
    Represents a leveraged borrower in a DeFi lending protocol.

    Critical for detecting:
    - Liquidation cascade risks
    - Collateral crisis scenarios
    - Leverage concentration risks
    """

    def __init__(
        self,
        unique_id: int,
        model,
        risk_profile: RiskProfile = RiskProfile.RISK_NEUTRAL,
        target_leverage: float = 2.0,
        **kwargs
    ):
        super().__init__(unique_id, model, risk_profile, **kwargs)
        self.target_leverage = min(target_leverage, self.max_leverage)
        self.liquidation_buffer = 0.1  # Buffer above liquidation threshold

    def _rational_decision(self, market_info: Dict[str, Any], panic_level: float) -> str:
        """
        Borrower-specific rational decision making.

        Decision tree:
        1. If health factor critical -> add collateral or repay
        2. If leverage below target and conditions good -> borrow more
        3. If conditions deteriorating -> reduce exposure
        """
        health = self.portfolio.health_factor
        liquidation_threshold = self.model.protocol.liquidation_threshold

        # CRITICAL: Near liquidation - must act
        if health < liquidation_threshold * (1 + self.liquidation_buffer):
            if self.portfolio.cash > 0:
                return 'add_collateral'
            else:
                return 'repay'  # Forced deleveraging

        # Calculate current leverage
        if self.portfolio.collateral > 0:
            current_leverage = (self.portfolio.collateral + self.portfolio.debt) / self.portfolio.collateral
        else:
            current_leverage = 1.0

        # Market conditions assessment
        price_momentum = market_info.get('price_change_24h', 0)
        volatility = market_info.get('volatility', 0.1)

        # Adjust target leverage based on conditions
        adjusted_target = self.target_leverage
        if volatility > 0.3:
            adjusted_target *= 0.7  # Reduce leverage in high vol
        if price_momentum < -0.1:
            adjusted_target *= 0.8  # Reduce on downtrend

        # Take action based on leverage gap
        leverage_gap = adjusted_target - current_leverage

        if leverage_gap > 0.3 and panic_level < 0.3:
            # Want more leverage and conditions allow
            return 'borrow'
        elif leverage_gap < -0.3 or panic_level > 0.4:
            # Over-leveraged or getting nervous
            return 'repay'

        return 'hold'

    def calculate_optimal_borrow_amount(self, market_info: Dict[str, Any]) -> float:
        """
        Calculate how much to borrow to reach target leverage.
        Considers gas costs for realistic simulation.
        """
        if self.portfolio.collateral <= 0:
            return 0.0

        current_leverage = (self.portfolio.collateral + self.portfolio.debt) / self.portfolio.collateral
        desired_debt = self.portfolio.collateral * (self.target_leverage - 1)
        borrow_amount = desired_debt - self.portfolio.debt

        # Gas cost consideration - don't borrow if gas eats the benefit
        gas_cost = market_info.get('gas_price', 50) * 200000 / 1e9  # Rough ETH cost
        min_profitable_borrow = gas_cost * 100  # Need 100x gas cost to be worth it

        if borrow_amount < min_profitable_borrow:
            return 0.0

        return max(0, borrow_amount)

    def execute_action(self, action: str, market_info: Dict[str, Any]) -> float:
        """Execute borrower-specific actions."""
        protocol = self.model.protocol
        reward = 0.0

        if action == 'borrow':
            amount = self.calculate_optimal_borrow_amount(market_info)
            if amount > 0:
                success, actual = protocol.borrow(self.unique_id, amount)
                if success:
                    self.portfolio.debt += actual
                    self.portfolio.cash += actual
                    reward = actual * 0.01  # Leverage benefit
                else:
                    reward = -10  # Failed borrow attempt cost

        elif action == 'repay':
            repay_amount = min(self.portfolio.cash, self.portfolio.debt * 0.5)
            if repay_amount > 0:
                success = protocol.repay(self.unique_id, repay_amount)
                if success:
                    self.portfolio.debt -= repay_amount
                    self.portfolio.cash -= repay_amount
                    reward = 5  # Reduced risk

        elif action == 'add_collateral':
            add_amount = self.portfolio.cash * 0.5
            if add_amount > 0:
                success = protocol.add_collateral(self.unique_id, add_amount)
                if success:
                    self.portfolio.cash -= add_amount
                    self.portfolio.collateral += add_amount
                    reward = 10  # Avoided liquidation

        else:
            reward = super().execute_action(action, market_info)

        self.memory.update(market_info['current_price'], action, reward)
        return reward
